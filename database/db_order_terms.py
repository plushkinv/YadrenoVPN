"""Immutable commercial terms for new orders and the access they grant."""
from __future__ import annotations

import json

from .connection import get_db

__all__ = ['get_payment_order_terms', 'get_order_access_tariff', 'get_key_entitlement', 'complete_key_entitlement_sync']
__all__ += ['save_payment_order_pricing', 'has_other_first_purchase_reservation', 'reserve_first_purchase_benefit']
__all__ += ['release_unbound_first_purchase_benefit']
__all__ += ['get_pending_trial_access']
__all__ += ['is_custom_payment_order_target', 'select_automatic_order_server', 'claim_automatic_invoice_start',
            'copy_custom_payment_intent']


# Both sources supply (binding_id, tariff_id, tariff_json). The relational
# tariff_id has already followed the protected tariff transfer. A catalog
# edit alone must never redirect a purchased group that still exists.
_MOVED_GROUP_TERMS = """
    SELECT b.binding_id,
           CASE WHEN t.system_type = 'admin_custom' AND t.group_id = 1
                     AND json_extract(b.tariff_json, '$.system_type') = 'admin_custom'
                     AND json_type(b.tariff_json, '$.id') = 'integer'
                     AND NOT EXISTS (SELECT 1 FROM tariffs old
                                     WHERE old.id = json_extract(b.tariff_json, '$.id') AND old.id <> t.id)
                THEN json_set(b.tariff_json, '$.group_id', 1, '$.id', t.id)
                ELSE json_set(b.tariff_json, '$.group_id', 1)
           END AS tariff_json
    FROM (
        SELECT bindings.*, CASE WHEN json_valid(tariff_json)
               THEN json_extract(tariff_json, '$.group_id') END AS saved_group
        FROM bindings
    ) AS b
    LEFT JOIN tariff_groups g ON g.id = b.saved_group
    LEFT JOIN tariffs t ON t.id = b.tariff_id
    WHERE typeof(b.saved_group) = 'integer' AND b.saved_group > 1 AND g.id IS NULL
      AND (:deleted_group IS NULL OR b.saved_group = :deleted_group)
"""


def _move_deleted_group_entitlements(conn, deleted_group=None):
    """Repair current key terms after deletion, or all orphaned groups on upgrade."""
    conn.execute(f"""
        UPDATE key_entitlements AS e SET tariff_json = moved.tariff_json
        FROM (
            WITH bindings(binding_id, tariff_id, tariff_json) AS (
                SELECT ke.key_id, k.tariff_id, ke.tariff_json
                FROM key_entitlements ke JOIN vpn_keys k ON k.id = ke.key_id
            )
            {_MOVED_GROUP_TERMS}
        ) AS moved WHERE e.key_id = moved.binding_id
    """, {'deleted_group': deleted_group})


def _order_terms_binding(conn, order_id):
    """Read the order and its current access binding in the same SQLite snapshot."""
    return conn.execute(f"""
        WITH bindings AS (
            SELECT p.order_id AS binding_id, p.user_id, p.tariff_id, p.vpn_key_id, p.status, p.purpose,
                   p.purpose_data_json, p.nominal_amount_minor, p.base_currency, p.description,
                   p.success_target_json, p.cancel_target_json, t.tariff_json
            FROM payments p JOIN payment_order_terms t ON t.order_id = p.order_id
            WHERE p.order_id = :order_id
        ), moved AS ({_MOVED_GROUP_TERMS})
        SELECT b.*, COALESCE(m.tariff_json, b.tariff_json) AS access_tariff_json
        FROM bindings b LEFT JOIN moved m ON m.binding_id = b.binding_id
    """, {'order_id': order_id, 'deleted_group': None}).fetchone()


def get_order_access_tariff(order_id: str) -> dict | None:
    """Return purchased conditions with the current group and protected tariff IDs."""
    with get_db() as conn:
        row = _order_terms_binding(conn, order_id)
        return json.loads(row['access_tariff_json']) if row else None


def _custom_order_tariff(row, user_id, tariff_id):
    """Recognize only this owner's server-issued custom order and its bound tariff."""
    if not row or row['user_id'] != user_id:
        return None
    tariff = json.loads(row['access_tariff_json'])
    if tariff.get('extension_custom_terms') is not True or tariff.get('id') != row['tariff_id']:
        return None
    if tariff_id != row['tariff_id'] and tariff_id != json.loads(row['tariff_json']).get('id'):
        return None
    return tariff


def is_custom_payment_order_target(order_id, user_id, tariff_id):
    with get_db() as conn:
        tariff = _custom_order_tariff(_order_terms_binding(conn, order_id), user_id, tariff_id)
        return bool(tariff and tariff['id'] == tariff_id)


def select_automatic_order_server(order_id, user_id, server_id):
    """Persist automatic provisioning's target before allowing a financial effect."""
    from core.results import CoreError
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = _order_terms_binding(conn, order_id)
        if not row or row['user_id'] != user_id or row['status'] != 'pending' or row['purpose'] != 'key_purchase':
            raise CoreError('order_unavailable')
        tariff = json.loads(row['access_tariff_json'])
        if tariff.get('provision_server_id') not in (None, server_id):
            raise CoreError('idempotency_conflict')
        if not conn.execute('SELECT 1 FROM servers s JOIN server_groups g ON g.server_id=s.id '
                            'WHERE s.id=? AND s.is_active=1 AND g.group_id=?',
                            (server_id, tariff['group_id'])).fetchone():
            raise CoreError('server_unavailable')
        if tariff.get('provision_server_id') is None:
            conn.execute("UPDATE payment_order_terms SET tariff_json=json_set(tariff_json,'$.provision_server_id',?) "
                         'WHERE order_id=?', (server_id, order_id))


def claim_automatic_invoice_start(order_id, user_id):
    """Record a remote create attempt before I/O, including process interruption."""
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute("SELECT request_json FROM account_operations WHERE user_id=? AND order_id=? "
                           "AND kind='payment' ORDER BY created_at,rowid LIMIT 1", (user_id, order_id)).fetchone()
        if not row or json.loads(row['request_json']).get('automatic_invoice_started'):
            return False
        conn.execute("UPDATE account_operations SET request_json=json_set(request_json,'$.automatic_invoice_started',1) "
                     "WHERE user_id=? AND order_id=? AND kind='payment'", (user_id, order_id))
        return True


def copy_custom_payment_intent(order_id, user_id):
    """Method changes retain server-issued individual conditions and currency."""
    from .db_payment_intents import _create_payment_intent_record_with_conn
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = _order_terms_binding(conn, order_id)
        snapshot = _custom_order_tariff(row, user_id, row['tariff_id']) if row else None
        if snapshot is None:
            return None
        payload = json.loads(row['purpose_data_json'])
        payload['tariff_id'] = row['tariff_id']
        _, replacement_id = _create_payment_intent_record_with_conn(
            conn, user_id=user_id, purpose=row['purpose'], purpose_data=payload,
            nominal_amount_minor=row['nominal_amount_minor'], base_currency=row['base_currency'],
            description=row['description'], success_target=json.loads(row['success_target_json']),
            cancel_target=json.loads(row['cancel_target_json']), tariff_id=row['tariff_id'],
            vpn_key_id=row['vpn_key_id'], period_days=snapshot['duration_days'], _tariff_snapshot=snapshot)
        return replacement_id


def get_pending_trial_access(*, after_key_id=0, limit=25):
    """Only new trial entitlements need access recovery, never guessed old history."""
    with get_db() as conn:
        return [dict(row) for row in conn.execute(
            'SELECT ke.key_id,ke.order_id,k.user_id FROM key_entitlements ke '
            'JOIN vpn_keys k ON k.id=ke.key_id JOIN payments p ON p.order_id=ke.order_id '
            "WHERE p.purpose='trial' AND p.status='paid' AND ke.key_id>? "
            "AND (k.server_id IS NOT NULL OR NOT EXISTS (SELECT 1 FROM key_issuance i WHERE i.key_id=k.id)) "
            "AND NOT EXISTS(SELECT 1 FROM payment_effects e WHERE e.order_id=ke.order_id "
            "AND e.effect_name='panel_access' AND e.status='completed') ORDER BY ke.key_id LIMIT ?",
            (after_key_id, min(100, max(1, int(limit))))) ]


def get_payment_order_terms(order_id: str) -> dict | None:
    with get_db() as conn:
        row = conn.execute('SELECT * FROM payment_order_terms WHERE order_id = ?', (order_id,)).fetchone()
        return {**dict(row), 'tariff': json.loads(row['tariff_json']),
                'pricing': json.loads(row['pricing_json']) if row['pricing_json'] else None} if row else None


def save_payment_order_pricing(order_id: str, pricing: dict) -> bool:
    """Freeze pricing before a provider is bound; old orders have no invented snapshot."""
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT pricing_json FROM payment_order_terms WHERE order_id=?', (order_id,)).fetchone()
        if not row:
            return True
        encoded = json.dumps(pricing, sort_keys=True, separators=(',', ':'))
        bound = conn.execute("SELECT 1 FROM payments p WHERE p.order_id=? AND (p.status<>'pending' OR "
                             'EXISTS(SELECT 1 FROM payment_provider_orders o WHERE o.order_id=p.order_id))',
                             (order_id,)).fetchone()
        if bound and row['pricing_json'] != encoded:
            return False
        return conn.execute('UPDATE payment_order_terms SET pricing_json=? WHERE order_id=?',
                            (encoded, order_id)).rowcount > 0


def release_unbound_first_purchase_benefit(order_id: str) -> None:
    with get_db() as conn:
        conn.execute("DELETE FROM account_operations WHERE kind='first_purchase_benefit' AND order_id=? "
                     "AND EXISTS(SELECT 1 FROM payments p WHERE p.order_id=? AND p.status='pending' "
                     'AND NOT EXISTS(SELECT 1 FROM payment_provider_orders o WHERE o.order_id=p.order_id))',
                     (order_id, order_id))


def has_other_first_purchase_reservation(user_id: int, order_id: str | None = None) -> bool:
    with get_db() as conn:
        return conn.execute('SELECT 1 FROM account_operations a JOIN payments p ON p.order_id=a.order_id '
                            "WHERE a.user_id=? AND a.kind='first_purchase_benefit' AND p.status<>'canceled' "
                            'AND a.order_id<>?', (user_id, order_id or '')).fetchone() is not None


def reserve_first_purchase_benefit(user_id: int, order_id: str) -> bool:
    """Reserve only a declared first-purchase benefit, never a price preview."""
    import secrets
    import time
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        order = conn.execute('SELECT user_id,status FROM payments WHERE order_id=?', (order_id,)).fetchone()
        if not order or order['user_id'] != user_id or order['status'] != 'pending':
            return False
        conn.execute("DELETE FROM account_operations WHERE user_id=? AND kind='first_purchase_benefit' "
                     "AND order_id IN(SELECT order_id FROM payments WHERE status='canceled')", (user_id,))
        previous = conn.execute("SELECT order_id FROM account_operations WHERE user_id=? AND kind='first_purchase_benefit'",
                                (user_id,)).fetchone()
        if previous:
            return previous['order_id'] == order_id
        conn.execute('INSERT INTO account_operations(id,user_id,kind,idempotency_key,fingerprint,request_json,order_id,created_at) '
                     "VALUES(?,?,'first_purchase_benefit','first_purchase',?,'{}',?,?)",
                     (secrets.token_urlsafe(24), user_id, order_id, order_id, int(time.time())))
        return True


def get_key_entitlement(key_id: int) -> dict | None:
    with get_db() as conn:
        row = conn.execute('SELECT ke.*, EXISTS(SELECT 1 FROM payment_effects e WHERE e.order_id=ke.order_id '
                            "AND e.effect_name='panel_access' AND e.status='completed') AS panel_applied "
                            'FROM key_entitlements ke WHERE key_id=?', (key_id,)).fetchone()
        return {**dict(row), 'tariff': json.loads(row['tariff_json'])} if row else None


def complete_key_entitlement_sync(key_id: int, order_id: str) -> bool:
    """Record a confirmed panel effect only for the still-current purchased terms."""
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT k.id FROM key_entitlements ke JOIN vpn_keys k ON k.id=ke.key_id '
                            "WHERE ke.key_id=? AND ke.order_id=? AND k.server_id IS NOT NULL AND k.panel_email<>'' AND k.sub_id<>'' "
                            "AND k.renewal_base_limit IS NULL",
                            (key_id, order_id)).fetchone()
        if not row:
            return False
        from .db_payment_intents import _complete_effect_in_connection
        _complete_effect_in_connection(conn, order_id, 'panel_access', {'key_id': key_id})
        return True


def _save_order_terms_with_conn(conn, order_id: str, tariff_id: int | None, currency: str,
                               *, tariff_snapshot=None) -> None:
    from core.context import get_account_context
    from .db_tariffs import _get_tariff_by_id_with_conn
    tariff = _get_tariff_by_id_with_conn(conn, tariff_id) if tariff_id else None
    account = get_account_context()
    snapshot = dict(tariff_snapshot) if tariff_snapshot is not None else dict(tariff) if tariff else {}
    snapshot['base_currency'] = currency
    conn.execute('INSERT INTO payment_order_terms(order_id,version,source,tariff_json) VALUES (?, 1, ?, ?)',
                 (order_id, account.source if account else 'system', json.dumps(snapshot, sort_keys=True)))


def _save_entitlement_with_conn(conn, key_id: int, terms) -> None:
    if terms is None:
        return
    conn.execute('''INSERT INTO key_entitlements(key_id, order_id, tariff_json)
        VALUES (?, ?, ?)
        ON CONFLICT(key_id) DO UPDATE SET order_id = excluded.order_id, tariff_json = excluded.tariff_json''',
        (key_id, terms['binding_id'], terms['access_tariff_json']))
