"""Read-only, grouped facts for the operator's statistics Mini App."""
from __future__ import annotations

from contextlib import contextmanager

from .connection import get_db
from .payment_semantics import paid_key_purchase_predicate

__all__ = ['statistics_origin', 'statistics_sales', 'statistics_users', 'statistics_marketing']

_PAID = paid_key_purchase_predicate('p')
_STAMP = "datetime(COALESCE(NULLIF(p.paid_at, ''), p.fulfilled_at, p.created_at))"
_CURRENCY = "COALESCE(NULLIF(UPPER(p.base_currency), ''), 'RUB')"
_TOPUP = """p.purpose = 'balance_topup' AND p.status = 'paid'
    AND COALESCE(p.payment_type, '') NOT IN ('trial', 'promo_free', 'demo')
    AND COALESCE(p.is_promo_free, 0) = 0"""


def statistics_origin() -> str | None:
    """Find the first recorded event only when building the all-time axis."""
    with get_db() as conn:
        return conn.execute(f"""
            SELECT MIN(stamp) FROM (
                SELECT MIN(datetime(created_at)) AS stamp FROM users WHERE merged_into_user_id IS NULL
                UNION ALL SELECT MIN({_STAMP}) FROM payments p WHERE p.status = 'paid'
                UNION ALL SELECT MIN(datetime(activated_at)) FROM trial_activations WHERE legacy_global_block = 0
                UNION ALL SELECT MIN(datetime(created_at)) FROM payment_referral_effects
                UNION ALL SELECT MIN(datetime(created_at)) FROM promo_link_visits
                UNION ALL SELECT MIN(datetime(created_at)) FROM promo_codes WHERE type = 'coupon'
                UNION ALL SELECT MIN(datetime(applied_at)) FROM promo_redemptions WHERE status = 'applied'
            )
        """).fetchone()[0]


@contextmanager
def _snapshot(slot):
    with get_db() as conn:
        conn.execute('BEGIN')
        conn.create_function('stat_slot', 1, slot, deterministic=True)
        try:
            yield conn
        finally:
            conn.create_function('stat_slot', 1, None)


def statistics_sales(start, stop, slot, *, monthly=False):
    """Keep distinct ticket amounts for per-order rounding only in the monthly report."""
    # Do not infer the original term from editable live tariff settings or a key's expiry.
    amount = 'COALESCE(p.payable_amount_minor, 0) + COALESCE(p.balance_deduct_minor, 0)'
    with _snapshot(slot) as conn:
        rows = conn.execute(f"""
            WITH sales AS (
                SELECT stat_slot({_STAMP}) AS bucket, {_CURRENCY} AS currency,
                    COALESCE(CASE WHEN json_valid(o.tariff_json) THEN json_extract(o.tariff_json, '$.id') END,
                             p.tariff_id) AS plan,
                    COALESCE(CASE WHEN json_valid(o.tariff_json) THEN json_extract(o.tariff_json, '$.name') END,
                             t.name, '') AS label,
                    COALESCE(p.period_days, CASE WHEN json_valid(o.tariff_json)
                             THEN json_extract(o.tariff_json, '$.duration_days') END) AS days,
                    p.purpose, p.balance_deduct_minor AS debit, {amount} AS ticket
                FROM payments p
                LEFT JOIN payment_order_terms o ON o.order_id = p.order_id
                LEFT JOIN tariffs t ON t.id = p.tariff_id
                WHERE {_PAID} AND {_STAMP} >= ? AND {_STAMP} < ?
            )
            SELECT bucket, currency, plan, label, days, COUNT(*) AS orders,
                SUM(ticket) AS sales, SUM(debit) AS balance,
                SUM(CASE WHEN purpose = 'key_renewal' THEN 1 ELSE 0 END) AS renewals
            FROM sales GROUP BY bucket, currency, plan, label, days {', ticket' if monthly else ''}
        """, (start, stop)).fetchall()
        topups = [] if monthly else conn.execute(f"""
            SELECT stat_slot({_STAMP}) AS bucket, {_CURRENCY} AS currency,
                   SUM(p.payable_amount_minor) AS topups, COUNT(*) AS topup_orders
            FROM payments p WHERE {_TOPUP} AND {_STAMP} >= ? AND {_STAMP} < ?
            GROUP BY bucket, currency
        """, (start, stop)).fetchall()
        return rows, topups


def _series(conn, bounds, source, stamp, condition, metrics):
    return conn.execute(f"""
        SELECT stat_slot({stamp}) AS bucket, {metrics}
        FROM {source} WHERE {condition} AND {stamp} >= ? AND {stamp} < ?
        GROUP BY bucket ORDER BY bucket
    """, bounds).fetchall()


def statistics_users(start, stop, slot):
    """Distinct buyers within a bucket and within the whole period are separate counts."""
    bounds = (start, stop)
    with _snapshot(slot) as conn:
        registrations = _series(conn, bounds, 'users', 'datetime(created_at)', 'merged_into_user_id IS NULL',
                                'COUNT(*) AS registrations')
        trials = _series(conn, bounds, 'trial_activations', 'datetime(activated_at)', 'legacy_global_block = 0',
                         'COUNT(*) AS trials')
        buyers = _series(conn, bounds, 'payments p', _STAMP, _PAID, 'COUNT(DISTINCT p.user_id) AS buyers')
        first = conn.execute(f"""
            WITH active AS (
                SELECT p.user_id, MIN({_STAMP}) AS first_in_period
                FROM payments p WHERE {_PAID} AND {_STAMP} >= :start AND {_STAMP} < :stop
                GROUP BY p.user_id
            )
            SELECT stat_slot(a.first_in_period) AS bucket, COUNT(*) AS unique_buyers,
                   SUM(NOT EXISTS (
                       SELECT 1 FROM payments p WHERE p.user_id = a.user_id AND {_PAID} AND {_STAMP} < :start
                   )) AS first_buyers,
                   SUM(CASE WHEN u.merged_into_user_id IS NULL AND datetime(u.created_at) >= :start
                             AND datetime(u.created_at) < :stop THEN 1 ELSE 0 END) AS converted
            FROM active a JOIN users u ON u.id = a.user_id GROUP BY bucket
        """, {'start': start, 'stop': stop}).fetchall()
        return registrations, trials, buyers, first


_SOURCE = """CASE WHEN c.source = 'auto' OR c.source LIKE 'auto_payment:%' THEN 'purchase'
                 WHEN c.source LIKE 'auto_lapsed:%' THEN 'lapsed' ELSE 'manual' END"""


def statistics_marketing(start, stop, slot):
    """Keep referral levels, link cohorts, redemption dates and coupon issuance independent."""
    bounds = (start, stop)
    with _snapshot(slot) as conn:
        referrals = _series(conn, bounds, 'users', 'datetime(created_at)',
                            'merged_into_user_id IS NULL AND referred_by IS NOT NULL',
                            'COUNT(*) AS referrals')
        # A buyer only contributes to their first purchase bucket within this period.
        buyers = conn.execute(f"""
            SELECT stat_slot(first_paid) AS bucket, COUNT(*) AS referral_buyers FROM (
                SELECT MIN({_STAMP}) AS first_paid FROM payments p JOIN users u ON u.id = p.user_id
                WHERE {_PAID} AND u.referred_by IS NOT NULL AND {_STAMP} >= ? AND {_STAMP} < ?
                GROUP BY p.user_id)
            GROUP BY bucket
        """, bounds).fetchall()
        rewards = conn.execute("""
            SELECT level, reward_currency AS currency, COUNT(*) AS orders,
                   SUM(reward_minor) AS amount, SUM(reward_days) AS days
            FROM payment_referral_effects WHERE datetime(created_at) >= ? AND datetime(created_at) < ?
            GROUP BY level, reward_currency ORDER BY level, reward_currency
        """, bounds).fetchall()
        visits = conn.execute("""
            SELECT stat_slot(datetime(v.created_at)) AS bucket, v.code, COUNT(*) AS visits,
                   COUNT(p.order_id) AS conversions
            FROM promo_link_visits v JOIN promo_codes c ON c.id = v.promo_code_id
            LEFT JOIN payments p ON p.order_id = v.converted_order_id AND p.status = 'paid'
            WHERE c.type = 'promo' AND datetime(v.created_at) >= ? AND datetime(v.created_at) < ?
            GROUP BY bucket, v.code
        """, bounds).fetchall()
        uses = conn.execute(f"""
            SELECT stat_slot(datetime(r.applied_at)) AS bucket, c.type,
                   CASE WHEN c.type = 'promo' THEN r.code ELSE {_SOURCE} END AS label,
                   COUNT(*) AS uses, SUM(CASE WHEN r.discount_percent = 100 THEN 1 ELSE 0 END) AS free
            FROM promo_redemptions r JOIN promo_codes c ON c.id = r.promo_code_id
            JOIN payments p ON p.order_id = r.order_id AND p.status = 'paid'
            WHERE r.status = 'applied' AND datetime(r.applied_at) >= ? AND datetime(r.applied_at) < ?
            GROUP BY bucket, c.type, label
        """, bounds).fetchall()
        issued = conn.execute(f"""
            WITH coupons AS (
                SELECT {_SOURCE} AS channel,
                       datetime(CASE WHEN c.source LIKE 'auto_lapsed:%' THEN d.sent_at ELSE c.created_at END) AS stamp
                FROM promo_codes c LEFT JOIN lapsed_coupon_deliveries d ON d.coupon_id = c.id AND d.status = 'sent'
                WHERE c.type = 'coupon'
            )
            SELECT stat_slot(stamp) AS bucket, channel, COUNT(*) AS issued
            FROM coupons WHERE stamp >= ? AND stamp < ? GROUP BY bucket, channel
        """, bounds).fetchall()
        return referrals, buyers, rewards, visits, uses, issued
