
from localization import text as _tr
from bot.utils.user_ui_texts import get_ui_text
import logging
from typing import Any, Dict, Optional

from bot.services.exchange_rate import (
    get_payment_rate_snapshot,
    provider_amount_from_base_minor,
    provider_units_to_base_minor,
)
from bot.services.money import format_money_minor, payment_type_currency
from core.payment_provider_specs import CARDLINK_PROFILES, INTERNATIONAL_PROVIDERS

from database.requests import (
    apply_promo_for_order,
    cancel_promo_reservation_for_order,
    clear_user_active_promo_code,
    create_auto_coupon_for_user,
    get_promo_code_availability,
    get_promo_code_by_source,
    get_user_active_promo_code,
    reserve_promo_for_order,
    save_order_pricing_snapshot,
    set_user_active_promo_code,
)

logger = logging.getLogger(__name__)

RUB_PAYMENT_TYPES = {"cards", "yookassa_qr", "wata", "platega", *CARDLINK_PROFILES, "balance"}

PAYMENT_MINIMUMS = {
    "crypto": 1,
    "cryptobot": 1,
    "stars": 1,
    "cards": 10000,
    "yookassa_qr": 100,
    "wata": 1000,
    "platega": 1000,
    **dict.fromkeys(CARDLINK_PROFILES, 1000),
    "balance": 0,
}

PAYMENT_MINIMUM_LABELS = {
    "crypto": "$0,01 USDT",
    "stars": "1 ⭐",
    "cards": "100 ₽",
    "yookassa_qr": "1 ₽",
    "wata": "10 ₽",
    "platega": "10 ₽",
    **dict.fromkeys(CARDLINK_PROFILES, "10 ₽"),
    "balance": "0 ₽",
}

_PROMO_FULL_PRICE_FALLBACK_REASONS = frozenset({
    "already_reserved",
    "already_used",
    "exhausted",
    "expired",
    "inactive",
    "not_found",
})


def _amount_unit(payment_type: str) -> str:
    return "stars" if payment_type_currency(payment_type) == 'XTR' else "cents"


def _base_amount(tariff: Dict[str, Any], payment_type: str) -> int:
    if payment_type not in {"stars", "crypto", "cryptobot", *INTERNATIONAL_PROVIDERS} | RUB_PAYMENT_TYPES and not _is_custom_payment_type(payment_type):
        raise ValueError(_tr('promotions.base_amount.1', p0=f'{payment_type}'))
    return max(0, int(tariff.get('price_minor') or 0))


def format_amount(amount: int, payment_type: str) -> str:
    return format_money_minor(amount, payment_type_currency(payment_type))


def _discount_amount(original_amount: int, discount_percent: int) -> int:
    return max(0, min(original_amount, original_amount * int(discount_percent) // 100))


def discounted_amount_minor(original_amount: int, discount_percent: int) -> int:
    """Return a provider-neutral payable preview in base minor units."""
    nominal = max(0, int(original_amount))
    return nominal - _discount_amount(nominal, discount_percent)


def get_active_promo_discount_percent(user_id: int) -> int:
    """Return the currently usable promo discount for a pre-intent tariff list."""
    promo = get_user_active_promo_code(int(user_id))
    if not promo:
        return 0
    availability = get_promo_code_availability(
        promo["code"],
        user_id=int(user_id),
        block_user_reservations=True,
    )
    if not availability.get("ok"):
        return 0
    return max(0, min(100, int(promo.get("discount_percent") or 0)))


def _unavailable_code(payment_type: str, original_amount: int, final_amount: int) -> Optional[str]:
    if original_amount <= 0:
        return "price_unset"
    minimum = _payment_minimum(payment_type)
    if final_amount > 0 and final_amount < minimum:
        return "below_minimum"
    return None


def _is_custom_payment_type(payment_type: str | None) -> bool:
    try:
        from bot.utils.payment_provider_registry import is_custom_payment_type

        return is_custom_payment_type(payment_type)
    except Exception:
        return False


def _payment_minimum(payment_type: str) -> int:
    if payment_type == 'cards' and payment_type_currency(payment_type) == 'USD':
        return 100
    try:
        from bot.utils.payment_provider_registry import get_payment_provider_by_type

        provider = get_payment_provider_by_type(payment_type)
    except Exception:
        provider = None
    if provider is not None:
        return int(provider.minimum_amount_minor or 0)
    return PAYMENT_MINIMUMS.get(payment_type, 0)


def _payment_minimum_label(payment_type: str, minimum: int) -> str:
    if payment_type in {"cryptobot", "cards", *INTERNATIONAL_PROVIDERS} or _is_custom_payment_type(payment_type):
        return format_amount(minimum, payment_type)
    return PAYMENT_MINIMUM_LABELS.get(payment_type, str(minimum))


def build_quote(
    *,
    user_id: int,
    tariff: Dict[str, Any],
    payment_type: str,
    order_id: Optional[str] = None,
    explicit_code: Optional[str] = None,
    purpose: str = 'key_purchase',
    nominal_amount_minor: int | None = None,
    nominal_amount_cents: int | None = None,
    rate_snapshot: Dict[str, Any] | None = None,
    _use_active_promo: bool = True,
    _phase: str = 'quote',
    _key_id: int | None = None,
) -> Dict[str, Any]:
    """Returns the price calculation taking into account the active promotional code or coupon."""
    raw_nominal = nominal_amount_minor if nominal_amount_minor is not None else nominal_amount_cents
    nominal_minor = (
        _base_amount(tariff, payment_type)
        if raw_nominal is None
        else max(0, int(raw_nominal))
    )
    snapshot = dict(rate_snapshot or get_payment_rate_snapshot())
    amount_unit = _amount_unit(payment_type)
    from bot.services.payment_pricing import calculate_base_price

    base_quote = calculate_base_price(
        user_id=user_id, tariff=dict(tariff or {}), nominal_minor=nominal_minor,
        snapshot=snapshot, purpose=purpose, order_id=order_id,
        explicit_code=explicit_code, use_active_promo=_use_active_promo, phase=_phase, key_id=_key_id,
    )
    promo = base_quote['promo']
    promo_error = base_quote['promo_error']
    promo_skipped_reason = base_quote['promo_skipped_reason']
    discount_percent = base_quote['discount_percent']
    discount_minor = base_quote['discount_amount_minor']
    payable_minor = base_quote['payable_amount_minor']
    original_amount, charge_currency = provider_amount_from_base_minor(
        nominal_minor,
        payment_type,
        snapshot,
    )
    final_amount, _ = provider_amount_from_base_minor(
        payable_minor,
        payment_type,
        snapshot,
    )
    discount_amount = max(0, original_amount - final_amount)

    quote = {
        "ok": base_quote['ok'],
        "pricing_policies": list(base_quote['pricing_policies']),
        "promo": promo,
        "promo_error": promo_error,
        "promo_skipped_reason": promo_skipped_reason,
        "payment_type": payment_type,
        "amount_unit": amount_unit,
        "original_amount": original_amount,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "final_amount": final_amount,
        "base_currency": snapshot.get('base_currency', 'RUB'),
        "nominal_amount_minor": nominal_minor,
        "payable_amount_minor": payable_minor,
        "discount_amount_minor": discount_minor,
        "nominal_amount_cents": nominal_minor,
        "payable_amount_cents": payable_minor,
        "discount_rub_cents": discount_minor,
        "charge_currency": charge_currency,
        "rate_snapshot": snapshot,
        "purpose": purpose,
        "is_free": final_amount == 0 and promo is not None,
        "unavailable_reason": base_quote['unavailable_reason'],
        "unavailable_code": promo_error,
        "minimum_amount_label": _payment_minimum_label(
            payment_type,
            _payment_minimum(payment_type),
        ),
    }

    if base_quote.get('first_purchase_benefit'):
        quote['first_purchase_benefit'] = True
    if base_quote.get('module_rewards'):
        quote['module_rewards'] = base_quote['module_rewards']
    if base_quote.get('module_events'):
        quote['module_events'] = base_quote['module_events']

    if promo_error is None and base_quote['ok']:
        from bot.utils.policy_registry import apply_pricing_policies

        quote = apply_pricing_policies(
            quote,
            {
                "user_id": user_id,
                "tariff": dict(tariff or {}),
                "payment_type": payment_type,
                "order_id": order_id,
                "explicit_code": explicit_code,
                "purpose": purpose,
                "base_currency": snapshot.get('base_currency', 'RUB'),
                "nominal_amount_minor": nominal_minor,
                "payable_amount_minor": payable_minor,
                "nominal_amount_cents": nominal_minor,
                "payable_amount_cents": payable_minor,
                "rate_snapshot": dict(snapshot),
            },
        )

        amount_policy_applied = any(
            'final_amount' in policy or 'discount_amount' in policy
            for policy in (quote.get('pricing_policies') or [])[len(base_quote['pricing_policies']):]
        )
        if quote.get('ok') is not False and amount_policy_applied:
            payable_minor = provider_units_to_base_minor(
                int(quote.get('final_amount') or 0),
                payment_type,
                snapshot,
            )
            quote['payable_amount_minor'] = payable_minor
            quote['payable_amount_cents'] = payable_minor
            quote['discount_amount_minor'] = max(0, nominal_minor - payable_minor)
            quote['discount_rub_cents'] = quote['discount_amount_minor']

    if quote.get("ok") is False:
        if promo_error is None:
            extension_reason = quote.get("unavailable_reason")
            if extension_reason:
                quote["extension_unavailable_reason"] = extension_reason
            quote["unavailable_reason"] = "policy_rejected"
            quote["unavailable_code"] = "policy_rejected"
        return quote

    unavailable_reason = _unavailable_code(
        payment_type,
        int(quote["original_amount"]),
        int(quote["final_amount"]),
    )
    quote["ok"] = unavailable_reason is None
    quote["is_free"] = (
        int(quote["final_amount"]) == 0
        and (quote.get("promo") is not None or bool(quote.get("pricing_policies")))
    )
    quote["unavailable_reason"] = unavailable_reason
    quote["unavailable_code"] = unavailable_reason
    return quote


def prepare_order_pricing(
    *,
    order_id: str,
    user_id: int,
    tariff: Dict[str, Any],
    payment_type: str,
    action: str,
    purpose: str | None = None,
    nominal_amount_minor: int | None = None,
    nominal_amount_cents: int | None = None,
    rate_snapshot: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    Calculates the price, reserves the promo and then saves the payment snapshot.
    """
    quote = build_quote(
        user_id=user_id,
        tariff=tariff,
        payment_type=payment_type,
        order_id=order_id,
        purpose=purpose or action,
        nominal_amount_minor=nominal_amount_minor,
        nominal_amount_cents=nominal_amount_cents,
        rate_snapshot=rate_snapshot,
    )

    tariff_id = int(tariff.get('id') or 0)
    if tariff_id:
        from database.requests import (
            find_order_by_order_id,
            is_tariff_payment_target_allowed,
            is_custom_payment_order_target,
        )

        order = find_order_by_order_id(order_id) or {}
        if not is_custom_payment_order_target(order_id, int(user_id), tariff_id) and not is_tariff_payment_target_allowed(
            user_id=int(user_id),
            tariff_id=tariff_id,
            vpn_key_id=order.get('vpn_key_id'),
        ):
            quote['ok'] = False
            quote['is_free'] = False
            quote['unavailable_reason'] = 'tariff_unavailable'
            quote['unavailable_code'] = 'tariff_unavailable'

    if not quote["ok"]:
        cancel_promo_reservation_for_order(order_id)
        return quote

    if quote["promo"]:
        reservation = reserve_promo_for_order(
            order_id=order_id,
            user_id=user_id,
            promo=quote["promo"],
            payment_type=payment_type,
            action=action,
            original_amount=quote["original_amount"],
            discount_amount=quote["discount_amount"],
            final_amount=quote["final_amount"],
            amount_unit=quote["amount_unit"],
        )
        if not reservation.get("ok"):
            reason = str(reservation.get("reason") or "unavailable")
            if reason not in _PROMO_FULL_PRICE_FALLBACK_REASONS:
                cancel_promo_reservation_for_order(order_id)
                quote["ok"] = False
                quote["unavailable_reason"] = reason
                quote["unavailable_code"] = reason
                return quote
            quote = build_quote(
                user_id=user_id,
                tariff=tariff,
                payment_type=payment_type,
                order_id=order_id,
                purpose=purpose or action,
                nominal_amount_minor=nominal_amount_minor,
                nominal_amount_cents=nominal_amount_cents,
                rate_snapshot=quote["rate_snapshot"],
                _use_active_promo=False,
            )
            quote["promo_skipped_reason"] = reason
            cancel_promo_reservation_for_order(order_id)
            if not quote["ok"]:
                return quote
    else:
        cancel_promo_reservation_for_order(order_id)

    from database.requests import reserve_first_purchase_benefit, release_unbound_first_purchase_benefit
    if quote.get('first_purchase_benefit'):
        if not reserve_first_purchase_benefit(user_id, order_id):
            cancel_promo_reservation_for_order(order_id)
            quote.update(ok=False, is_free=False, unavailable_reason='first_purchase_reserved',
                         unavailable_code='first_purchase_reserved')
            return quote
    else:
        release_unbound_first_purchase_benefit(order_id)

    try:
        snapshot_saved = save_order_pricing_snapshot(
            order_id=order_id,
            payment_type=payment_type,
            nominal_amount_minor=quote["nominal_amount_minor"],
            payable_amount_minor=quote["payable_amount_minor"],
            promo=quote["promo"],
        )
    except Exception:
        logger.exception("Failed to save pricing snapshot for order %s", order_id)
        snapshot_saved = False
    if not snapshot_saved:
        cancel_promo_reservation_for_order(order_id)
        quote["ok"] = False
        quote["is_free"] = False
        quote["unavailable_reason"] = "pricing_persistence_failed"
        quote["unavailable_code"] = "pricing_persistence_failed"

    return quote


def activate_promo_code_for_user(user_id: int, code: str, *, allow_coupons: bool = True) -> Dict[str, Any]:
    """Checks the code and saves it to the user as active for the next payment."""
    from database.requests import activate_user_promo_code

    return activate_user_promo_code(user_id, code, allow_coupons=allow_coupons)


def describe_quote_lines(quote: Dict[str, Any]) -> str:
    """Generates a short HTML block about the applied discount."""
    promo = quote.get("promo")
    pricing_policies = quote.get("pricing_policies") or []
    if not promo and not pricing_policies:
        return ""
    from bot.utils.text import escape_html
    from bot.utils.user_ui_texts import render_ui_text

    original = format_amount(quote["original_amount"], quote["payment_type"])
    final = format_amount(quote["final_amount"], quote["payment_type"])
    lines = []
    if promo:
        discount = quote["discount_percent"]
        lines.append(
            "\n" + render_ui_text(
                "payment.quote.promo_line",
                promo_code=str(promo["code"]),
                discount=discount,
            )
        )
    for policy in pricing_policies:
        label = policy.get("label") or policy.get("name")
        if label:
            lines.append(f"\n<b>{escape_html(str(label))}</b>")
    lines.append(
        "\n" + render_ui_text(
            "payment.quote.price_line",
            old_price=original,
            new_price=final,
        )
    )
    return "".join(lines)


def apply_order_promotion_after_payment(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Records the successful use of a promotional code/coupon after payment."""
    if not order or not order.get("promo_code_id"):
        return None

    redemption = apply_promo_for_order(order["order_id"])
    if redemption:
        clear_user_active_promo_code(
            order["user_id"],
            promo_code_id=redemption["promo_code_id"],
        )
    return redemption


def _order_final_amount(order: Dict[str, Any]) -> int:
    return max(0, int(order.get('payable_amount_minor') or 0))


def maybe_issue_auto_coupon_after_payment(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Issue a one-time coupon after any successful positive payment."""
    return _issue_auto_coupon_after_payment(order)


async def maybe_issue_auto_coupon_after_payment_async(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Issues a coupon and applies promo reward policies through domain services."""
    coupon = _issue_auto_coupon_after_payment(order)
    policy_rewards = await _apply_promo_reward_policies_after_payment(order)
    if policy_rewards:
        return {
            "type": "promo_rewards",
            "coupon": coupon,
            "rewards": policy_rewards,
        }
    return coupon


def _issue_auto_coupon_after_payment(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Creates only a coupon, without changing the core state with rewards."""
    if not order:
        return None
    if order.get("payment_type") in {"promo_free", "trial", "demo"}:
        return None
    if _order_final_amount(order) <= 0:
        return None
    order_id = str(order.get("order_id") or "").strip()
    source = f"auto_payment:{order_id}" if order_id else "auto"
    coupon = get_promo_code_by_source(
        source,
        issued_to_user_id=int(order["user_id"]),
    )
    if coupon:
        return coupon
    try:
        coupon = create_auto_coupon_for_user(order["user_id"], source=source)
    except Exception as e:
        logger.warning("Не удалось автоматически выдать купон по заказу %s: %s", order.get("order_id"), e)
        coupon = get_promo_code_by_source(
            source,
            issued_to_user_id=int(order["user_id"]),
        )

    return coupon


async def _apply_promo_reward_policies_after_payment(order: Dict[str, Any]) -> list[Dict[str, Any]]:
    """Applies declarative post-payment promo rewards via core API."""
    try:
        from bot.utils.billing_values import resolve_duration_days
        from bot.utils.policy_registry import apply_promo_reward_policies

        rewards = apply_promo_reward_policies(
            {
                "order": dict(order or {}),
                "user_id": order.get("user_id"),
                "payment_type": order.get("payment_type"),
                "tariff_id": order.get("tariff_id"),
                "period_days": resolve_duration_days(order),
                "amount_cents": _order_final_amount(order),
            }
        )
    except Exception as e:
        logger.warning("Не удалось применить promo reward policies по заказу %s: %s", order.get("order_id"), e)
        return []

    applied: list[Dict[str, Any]] = []
    for reward_index, reward in enumerate(rewards):
        if reward.get("type") != "days":
            continue
        reward_days = int(reward.get("reward_days") or 0)
        if reward_days <= 0:
            continue
        reward_entry = dict(reward)
        try:
            from bot.services.rewards import grant_days_to_first_active_key

            result = await grant_days_to_first_active_key(
                int(order["user_id"]),
                reward_days,
                source='promo_reward',
                reason=str(reward.get('label') or reward.get('name') or get_ui_text('reward.reason.promotion')),
                reference_type='payment_promo_reward',
                reference_id=f"{str(order.get('order_id') or '')}:{reward_index}",
                metadata={
                    'reward_name': reward.get('name'),
                    'payment_type': order.get('payment_type'),
                    'tariff_id': order.get('tariff_id'),
                },
            )
            reward_entry["applied"] = bool(result.get("ok"))
            reward_entry["result"] = result
        except Exception as e:
            reward_entry["applied"] = False
            reward_entry["reason"] = str(e)
            logger.warning(
                "Не удалось применить promo reward '%s' по заказу %s: %s",
                reward.get("name"),
                order.get("order_id"),
                e,
            )
        if reward_entry["applied"]:
            applied.append(reward_entry)

    return applied


def build_auto_coupon_display_fields(
    coupon: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Returns the bounded display fields of one automatically issued coupon."""
    if not coupon:
        return {}
    if coupon.get("type") == "promo_rewards":
        coupon = coupon.get("coupon")
        if not isinstance(coupon, dict):
            return {}

    code = str(coupon.get("code") or "")
    if not code:
        return {}

    def normalized_int(value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    raw_discount = coupon.get("snapshot_discount_percent")
    if raw_discount is None:
        raw_discount = coupon.get("discount_percent")
    discount_percent = max(0, min(100, normalized_int(raw_discount)))

    raw_lifetime = coupon.get("snapshot_lifetime_days")
    if raw_lifetime is None:
        raw_lifetime = coupon.get("lifetime_days")
    lifetime_days = normalized_int(raw_lifetime)

    return {
        "code": code,
        "discount_percent": discount_percent,
        "lifetime_days": lifetime_days if lifetime_days > 0 else "",
    }


def format_auto_coupon_fragment(coupon: Optional[Dict[str, Any]]) -> str:
    """Renders an automatic-coupon fragment without layout separators."""
    if not coupon:
        return ""
    if coupon.get("type") == "promo_rewards":
        parts = []
        if coupon.get("coupon"):
            parts.append(format_auto_coupon_fragment(coupon["coupon"]))
        for reward in coupon.get("rewards") or []:
            reward_days = int(reward.get("reward_days") or 0)
            if reward_days <= 0:
                continue
            label = reward.get("label") or reward.get("name")
            if not label:
                continue
            from bot.utils.text import escape_html
            from bot.utils.user_ui_texts import render_ui_text

            parts.append(
                f"{escape_html(str(label))}: "
                f"<b>{escape_html(render_ui_text('format.days_short', days=reward_days))}</b>"
            )
        return "\n\n".join(part for part in parts if part)
    from bot.utils.user_ui_texts import render_ui_text

    fields = build_auto_coupon_display_fields(coupon)
    if not fields:
        return ""
    return render_ui_text(
        "promo.auto_coupon",
        promo_code=fields["code"],
        discount_percent=fields["discount_percent"],
    )


def format_auto_coupon_text(coupon: Optional[Dict[str, Any]]) -> str:
    """Renders a coupon fragment ready to append to an existing message."""
    fragment = format_auto_coupon_fragment(coupon)
    return f"\n\n{fragment}" if fragment else ""
