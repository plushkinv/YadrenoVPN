"""Internal provider adapters for the common payment-intent lifecycle."""
from __future__ import annotations

from localization import text as _tr

from dataclasses import dataclass, field
import asyncio
from weakref import WeakValueDictionary
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any, Mapping
from core.context import AccountSource, get_account_context
from core.payment_provider_specs import CARDLINK_PROFILES, INTERNATIONAL_PROVIDERS, PaymentChannel, channel_allows

from database.requests import (
    find_order_by_order_id,
    get_payment_provider_order,
    get_payment_check_status,
    record_payment_provider_check,
    get_setting,
    is_gateway_configured,
    is_cardlink_configured,
    is_cards_configured,
    is_crypto_configured,
    is_cryptobot_configured,
    is_demo_payment_enabled,
    is_platega_configured,
    is_stars_enabled,
    is_wata_configured,
    is_yookassa_qr_configured,
    save_payment_provider_order,
    schedule_payment_auto_check,
    update_payment_provider_order_status,
)

from bot.services.payment_intents import PaymentIntent, PaymentQuote, load_payment_intent


@dataclass(frozen=True)
class PaymentProviderAdapter:
    provider_id: str
    payment_type: str
    title: str
    label: str
    presentation: str
    supported_purposes: frozenset[str]
    channel: PaymentChannel
    custom: bool = False


@dataclass(frozen=True)
class ProviderInvoice:
    order_id: str
    provider_id: str
    payment_type: str
    presentation: str
    status: str = 'pending'
    payment_url: str | None = None
    provider_payment_id: str | None = None
    qr_image_data: bytes | None = None
    metadata: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )


_ALL_PURPOSES = frozenset({'key_purchase', 'key_renewal', 'balance_topup'})
_invoice_locks = WeakValueDictionary()
# Only built-ins whose status can be read without initiating a payment.
CANCEL_CHECK_TYPES = frozenset({
    'wata', 'yookassa_qr', 'platega', *CARDLINK_PROFILES,
    'stripe', 'paypal', 'paytabs', 'myfatoorah', 'nowpayments',
})


def invoice_lock(order_id: str) -> asyncio.Lock:
    return _invoice_locks.setdefault(order_id, asyncio.Lock())


_BUILTIN_ADAPTERS: Mapping[str, PaymentProviderAdapter] = MappingProxyType({
    **{pid: PaymentProviderAdapter(pid, pid, title, f'{icon} {title}', 'link', _ALL_PURPOSES, 'all')
       for pid, (title, icon, _) in INTERNATIONAL_PROVIDERS.items()},
    'crypto': PaymentProviderAdapter('crypto', 'crypto', 'USDT', '🪙 USDT', 'link', _ALL_PURPOSES, 'all'),
    'cryptobot': PaymentProviderAdapter(
        'cryptobot',
        'cryptobot',
        'Crypto Pay',
        '💎 CryptoBot',
        'link',
        _ALL_PURPOSES,
        'all',
    ),
    'stars': PaymentProviderAdapter('stars', 'stars', 'Telegram Stars', '⭐ Telegram Stars', 'telegram_invoice', _ALL_PURPOSES, 'telegram'),
    'cards': PaymentProviderAdapter('cards', 'cards', 'TG Payments', '💳 TG Payments', 'telegram_invoice', _ALL_PURPOSES, 'telegram'),
    'yookassa_qr': PaymentProviderAdapter('yookassa_qr', 'yookassa_qr', _tr('payment_provider_adapters.module.1'), _tr('notifications.module.2'), 'link', _ALL_PURPOSES, 'all'),
    'wata': PaymentProviderAdapter('wata', 'wata', 'WATA', '🌊 WATA', 'link', _ALL_PURPOSES, 'all'),
    'platega': PaymentProviderAdapter('platega', 'platega', 'Platega', '💸 Platega', 'link', _ALL_PURPOSES, 'all'),
    'cardlink': PaymentProviderAdapter('cardlink', 'cardlink', 'Cardlink', '🔗 Cardlink', 'link', _ALL_PURPOSES, 'telegram'),
    'cardlink_web': PaymentProviderAdapter('cardlink_web', 'cardlink_web', 'cardlink-web', '🔗 cardlink-web', 'link', _ALL_PURPOSES, 'site'),
    'demo': PaymentProviderAdapter(
        'demo',
        'demo',
        _tr('payment_provider_adapters.module.2'),
        _tr('payment_provider_adapters.module.3'),
        'placeholder',
        frozenset({'key_purchase', 'key_renewal'}),
        'all',
    ),
})


def provider_channels() -> dict[str, str]:
    """Installed channel declarations keyed by the full, stable payment type."""
    from bot.utils.payment_provider_registry import list_payment_providers
    return {p.payment_type: p.channel for p in (*_BUILTIN_ADAPTERS.values(), *list_payment_providers())}


def payment_source(source: AccountSource | None) -> AccountSource:
    if source is not None:
        return source
    account = get_account_context()
    return account.source if account else 'system'


def saved_payment_source(order_id: str) -> AccountSource | None:
    from database.requests import get_payment_order_terms
    terms = get_payment_order_terms(order_id) if order_id else None
    return terms['source'] if terms else None


def available_builtin_providers(purpose: str, source: AccountSource, telegram_id: int | None, *,
                                purchase_catalog: bool = False, order_source: AccountSource | None = None):
    from bot.utils.payment_provider_registry import list_payment_providers
    from database.requests import is_cards_enabled

    checks = {
        'crypto': is_crypto_configured,
        'cryptobot': is_cryptobot_configured,
        'stars': is_stars_enabled,
        'cards': is_cards_enabled if purchase_catalog else is_cards_configured,
        'yookassa_qr': is_yookassa_qr_configured,
        'wata': is_wata_configured,
        'platega': is_platega_configured,
        'cardlink': is_cardlink_configured,
        'cardlink_web': lambda: is_cardlink_configured('cardlink_web'),
        'demo': is_demo_payment_enabled,
    }
    custom_ids = {item.provider_id for item in list_payment_providers()}
    for pid, adapter in _BUILTIN_ADAPTERS.items():
        if pid in custom_ids or purpose not in adapter.supported_purposes:
            continue
        if not channel_allows(adapter.channel, source, telegram_id, order_source=order_source):
            continue
        configured = is_gateway_configured(pid) if pid in INTERNATIONAL_PROVIDERS else checks[pid]()
        if configured:
            yield adapter


def has_available_payment_method(
    purpose: str,
    *,
    telegram_id: int | None,
    user_id: int | None = None,
    key_id: int | None = None,
    source: AccountSource = 'telegram',
    purchase_catalog: bool = False,
) -> bool:
    """Test the channel before the intent exists, preserving the purchase-entry rules."""
    normalized_purpose = str(purpose or '').strip()
    if any(available_builtin_providers(normalized_purpose, source, telegram_id, purchase_catalog=purchase_catalog)):
        return True

    if not purchase_catalog and normalized_purpose != 'balance_topup' and user_id:
        from database.requests import (
            get_referral_reward_type,
            get_user_balance,
            is_referral_enabled,
        )

        if (
            is_referral_enabled()
            and get_referral_reward_type() == 'balance'
            and get_user_balance(int(user_id)) > 0
        ):
            return True

    return has_available_custom_payment_method(
        normalized_purpose,
        telegram_id=telegram_id,
        user_id=user_id,
        key_id=key_id,
        source=source,
    )


def has_available_custom_payment_method(
    purpose: str,
    *,
    telegram_id: int | None,
    user_id: int | None = None,
    key_id: int | None = None,
    source: AccountSource = 'telegram',
) -> bool:
    """Check registered extension providers for a purpose before an intent exists."""
    normalized_purpose = str(purpose or '').strip()
    from bot.utils.payment_provider_registry import (
        is_payment_provider_enabled,
        list_payment_providers,
    )

    context = {
        'user_id': user_id,
        'telegram_id': int(telegram_id) if telegram_id is not None else None,
        'purpose': normalized_purpose,
    }
    if normalized_purpose != 'balance_topup':
        context['key_id'] = key_id
    return any(
        normalized_purpose in provider.supported_purposes
        and channel_allows(provider.channel, source, telegram_id)
        and is_payment_provider_enabled(provider.provider_id, context)
        for provider in list_payment_providers()
    )


def list_payment_provider_adapters(
    intent: PaymentIntent,
    *,
    telegram_id: int | None,
    source: AccountSource = 'telegram',
) -> list[PaymentProviderAdapter]:
    """List configured providers supporting both this purpose and this channel."""
    order_source = saved_payment_source(intent.order_id)
    result = list(available_builtin_providers(intent.purpose, source, telegram_id, order_source=order_source))

    from bot.utils.payment_provider_registry import (
        is_payment_provider_enabled,
        list_payment_providers,
    )

    context = {
        'user_id': intent.user_id,
        'telegram_id': telegram_id,
        'purpose': intent.purpose,
        'base_currency': intent.base_currency,
        'nominal_amount_minor': intent.nominal_amount_minor,
        'nominal_amount_cents': intent.nominal_amount_cents,
    }
    for provider in list_payment_providers():
        if intent.purpose not in provider.supported_purposes or not channel_allows(
                provider.channel, source, telegram_id, order_source=order_source):
            continue
        if not is_payment_provider_enabled(provider.provider_id, context):
            continue
        result.append(_custom_adapter(provider))
    from bot.services.money import payment_type_currency
    from database.requests import get_currency_rate

    available: list[PaymentProviderAdapter] = []
    for adapter in result:
        charge_currency = payment_type_currency(
            adapter.payment_type,
            base_currency=intent.base_currency,
        )
        if charge_currency == intent.base_currency or get_currency_rate(
            charge_currency,
            base_currency=intent.base_currency,
        ) is not None:
            available.append(adapter)
    return available


def get_payment_provider_adapter(provider_id: str) -> PaymentProviderAdapter | None:
    """Resolves a built-in or extension adapter without exposing fulfillment."""
    normalized = str(provider_id or '').strip().casefold()
    custom_type = normalized.startswith('ext_')
    normalized = normalized.removeprefix('ext_')
    builtin = None if custom_type else _BUILTIN_ADAPTERS.get(normalized)
    if builtin:
        return builtin
    try:
        from bot.utils.payment_provider_registry import get_payment_provider

        provider = get_payment_provider(normalized)
    except ValueError:
        provider = None
    if not provider:
        return None
    return _custom_adapter(provider)


def _custom_adapter(provider) -> PaymentProviderAdapter:
    return PaymentProviderAdapter(
        provider_id=provider.provider_id,
        payment_type=provider.payment_type,
        title=provider.title,
        label=provider.label,
        presentation='link',
        supported_purposes=provider.supported_purposes,
        channel=provider.channel,
        custom=True,
    )


async def create_provider_invoice(
    intent: PaymentIntent,
    quote: PaymentQuote,
    *,
    telegram_id: int | None,
    bot_username: str,
    source: AccountSource | None = None,
) -> ProviderInvoice:
    """Creates one provider order after purpose and quote validation."""
    async with invoice_lock(intent.order_id):
        current = load_payment_intent(intent.order_id)
        if not current or current.status == 'canceled':
            raise ValueError('Payment intent is no longer open')
        return await _create_provider_invoice_locked(current, quote, telegram_id=telegram_id, bot_username=bot_username, source=source)


async def _create_provider_invoice_locked(intent, quote, *, telegram_id, bot_username, source):
    from runtime.readiness import require_active

    require_active()
    adapter = get_payment_provider_adapter(quote.payment_type)
    if adapter is None:
        raise ValueError('Payment provider is not registered')
    if intent.purpose not in adapter.supported_purposes:
        raise ValueError('Payment provider does not support this purpose')
    if adapter.presentation == 'placeholder':
        raise ValueError('Placeholder provider does not create invoices')

    existing = get_payment_provider_order(intent.order_id)
    if existing is None and not channel_allows(adapter.channel, payment_source(source), telegram_id,
                                                order_source=saved_payment_source(intent.order_id)):
        from core.results import CoreError
        raise CoreError('payment_method_unavailable')

    if adapter.provider_id == 'cryptobot':
        from bot.services.cryptobot import cryptobot_lifecycle_lock

        async with cryptobot_lifecycle_lock():
            existing = get_payment_provider_order(intent.order_id)
            if existing is not None:
                return _existing_cryptobot_invoice(
                    adapter,
                    intent,
                    quote,
                    existing,
                )
            if not is_cryptobot_configured():
                raise ValueError('Crypto Pay is disabled or not configured')
            return await _create_provider_invoice_bound(
                adapter,
                intent,
                quote,
                telegram_id=telegram_id,
                bot_username=bot_username,
            )
    if existing is not None:
        if not adapter.custom and adapter.provider_id in INTERNATIONAL_PROVIDERS and not existing.get('provider_payment_id'):
            if (existing.get('provider_id') != adapter.provider_id or existing.get('payment_type') != quote.payment_type
                    or existing.get('charge_amount') != _decimal_text(quote.charge_amount)
                    or existing.get('charge_currency') != quote.charge_currency or existing.get('purpose') != intent.purpose):
                raise ValueError('Persisted invoice snapshot is inconsistent')
            return await _create_provider_invoice_bound(adapter, intent, quote,
                telegram_id=telegram_id, bot_username=bot_username)
        return _existing_provider_invoice(adapter, intent, quote, existing)
    return await _create_provider_invoice_bound(
        adapter,
        intent,
        quote,
        telegram_id=telegram_id,
        bot_username=bot_username,
    )


def _existing_provider_invoice(adapter, intent, quote, provider_order):
    if str(provider_order.get('provider_id') or '') != adapter.provider_id:
        raise ValueError('Payment intent is already bound to another provider')
    status = _normalize_status(provider_order.get('status'))
    if not adapter.custom and adapter.provider_id in INTERNATIONAL_PROVIDERS and not provider_order.get('provider_payment_id'):
        raise ValueError('Provider creation outcome is unknown; creation cannot be repeated safely')
    if (status == 'canceled' or provider_order.get('charge_amount') != _decimal_text(quote.charge_amount)
            or provider_order.get('charge_currency') != quote.charge_currency
            or provider_order.get('payment_type') != quote.payment_type
            or provider_order.get('purpose') != intent.purpose):
        raise ValueError('Persisted invoice snapshot is inconsistent')
    return ProviderInvoice(order_id=intent.order_id, provider_id=adapter.provider_id, payment_type=adapter.payment_type,
        presentation=adapter.presentation, status=status, payment_url=provider_order.get('payment_url'),
        provider_payment_id=provider_order.get('provider_payment_id'),
        metadata=MappingProxyType(dict(provider_order.get('metadata') or {})))


def _existing_cryptobot_invoice(
    adapter: PaymentProviderAdapter,
    intent: PaymentIntent,
    quote: PaymentQuote,
    provider_order: Mapping[str, Any],
) -> ProviderInvoice:
    """Return an already persisted invoice instead of creating a duplicate."""
    if str(provider_order.get('provider_id') or '') != adapter.provider_id:
        raise ValueError('Payment intent is already bound to another provider')
    status = _normalize_status(provider_order.get('status'))
    if status == 'canceled':
        raise ValueError('Crypto Pay invoice is already canceled')
    external_id = str(provider_order.get('provider_payment_id') or '').strip()
    payment_url = str(provider_order.get('payment_url') or '').strip()
    charge_amount = str(provider_order.get('charge_amount') or '').strip()
    charge_currency = str(provider_order.get('charge_currency') or '').upper()
    if (
        not external_id
        or not payment_url
        or charge_amount != _decimal_text(quote.charge_amount)
        or charge_currency != str(quote.charge_currency or '').upper()
    ):
        raise ValueError('Crypto Pay persisted invoice snapshot is inconsistent')
    return ProviderInvoice(
        order_id=intent.order_id,
        provider_id=adapter.provider_id,
        payment_type=adapter.payment_type,
        presentation=adapter.presentation,
        status=status,
        payment_url=payment_url,
        provider_payment_id=external_id,
        metadata=MappingProxyType(dict(provider_order.get('metadata') or {})),
    )


async def _create_provider_invoice_bound(
    adapter: PaymentProviderAdapter,
    intent: PaymentIntent,
    quote: PaymentQuote,
    *,
    telegram_id: int,
    bot_username: str,
) -> ProviderInvoice:
    """Create and persist an invoice after adapter validation and locking."""

    if adapter.custom:
        result = await _create_custom_invoice(
            adapter,
            intent,
            quote,
            telegram_id=telegram_id,
            bot_username=bot_username,
        )
    elif adapter.presentation == 'telegram_invoice':
        result = {
            'provider_payment_id': intent.order_id,
            'payment_url': None,
            'status': 'pending',
            'metadata': ({'yookassa_receipt': get_setting('cards_yookassa_receipt', '1') == '1'}
                         if adapter.provider_id == 'cards' else {}),
        }
    else:
        result = await _create_builtin_link_invoice(
            adapter,
            intent,
            quote,
            telegram_id=telegram_id,
            bot_username=bot_username,
        )

    external_id = str(result.get('provider_payment_id') or '') or None
    payment_url = str(result.get('payment_url') or '') or None
    metadata = dict(result.get('metadata') or {})
    if result.get('qr_image_data'):
        metadata['has_runtime_qr'] = True
    provider_status = _normalize_status(result.get('status'))
    if not save_payment_provider_order(
        order_id=intent.order_id,
        provider_id=adapter.provider_id,
        payment_type=adapter.payment_type,
        provider_payment_id=external_id,
        payment_url=payment_url,
        status=provider_status,
        metadata=metadata,
        purpose=intent.purpose,
        charge_amount=_decimal_text(quote.charge_amount),
        charge_currency=quote.charge_currency,
    ):
        raise RuntimeError('Provider order could not be saved')
    if provider_status == 'succeeded':
        update_payment_provider_order_status(intent.order_id, 'succeeded')

    if adapter.presentation == 'link' and adapter.provider_id != 'crypto':
        delay = 120
        if adapter.custom:
            from bot.utils.payment_provider_registry import get_payment_provider

            custom_provider = get_payment_provider(adapter.provider_id)
            if custom_provider and custom_provider.auto_check_interval_seconds:
                delay = max(120, min(1800, int(custom_provider.auto_check_interval_seconds)))
            elif custom_provider:
                delay = 0
        if delay:
            schedule_payment_auto_check(intent.order_id, adapter.provider_id, first_delay_seconds=delay)

    return ProviderInvoice(
        order_id=intent.order_id,
        provider_id=adapter.provider_id,
        payment_type=adapter.payment_type,
        presentation=adapter.presentation,
        status=provider_status,
        payment_url=payment_url,
        provider_payment_id=external_id,
        qr_image_data=result.get('qr_image_data'),
        metadata=MappingProxyType(metadata),
    )


def can_check_provider_invoice(order_id: str) -> bool:
    """Expose the existing check action only for a live, queryable invoice."""
    provider = get_payment_provider_order(order_id)
    if not provider or provider['provider_id'] in {'crypto', 'stars', 'cards'}:
        return False
    adapter = get_payment_provider_adapter(provider.get('payment_type') or provider['provider_id'])
    try:
        return bool(adapter and get_payment_check_status(order_id, allow_canceled_recheck=True) is None)
    except ValueError:
        return False


async def check_provider_invoice(intent: PaymentIntent, *, allow_canceled_recheck: bool = False) -> str:
    """Checks one persisted provider order through its registered adapter."""
    if intent.payment_type in CANCEL_CHECK_TYPES:
        async with invoice_lock(intent.order_id):
            return await check_locked_invoice(intent, allow_canceled_recheck=allow_canceled_recheck)
    return await check_locked_invoice(intent, allow_canceled_recheck=allow_canceled_recheck)


async def check_locked_invoice(intent: PaymentIntent, *, allow_canceled_recheck: bool = False,
                               before_cancel: bool = False) -> str:
    """Navigation holds the same invoice lock through its final local decision."""
    from bot.services.payment_api import PaymentCheckResolved, payment_check_scope

    def read_status():
        return get_payment_check_status(intent.order_id, allow_canceled_recheck=allow_canceled_recheck)

    with payment_check_scope(read_status, before_cancel=before_cancel):
        try:
            return await _check_provider_invoice(intent, allow_canceled_recheck=allow_canceled_recheck)
        except PaymentCheckResolved as resolved:
            return record_payment_provider_check(intent.order_id, resolved.status)


async def _check_provider_invoice(intent: PaymentIntent, *, allow_canceled_recheck: bool) -> str:
    intent = load_payment_intent(intent.order_id)
    if intent is None:
        raise ValueError('Payment intent not found')
    known = get_payment_check_status(intent.order_id, allow_canceled_recheck=allow_canceled_recheck)
    if known is not None:
        return record_payment_provider_check(intent.order_id, known)
    provider_order = get_payment_provider_order(intent.order_id)
    if not provider_order:
        raise ValueError('Provider order does not exist')
    provider_id = str(provider_order.get('provider_id') or '')
    adapter = get_payment_provider_adapter(provider_order.get('payment_type') or provider_id)
    if not adapter or intent.purpose not in adapter.supported_purposes:
        raise ValueError('Provider is not allowed for this payment purpose')
    external_id = str(provider_order.get('provider_payment_id') or '')
    metadata_update: dict[str, Any] | None = None

    if adapter.provider_id == 'wata':
        from bot.services.wata import check_wata_invoice

        return await check_wata_invoice(intent.order_id)
    if not adapter.custom and adapter.provider_id in INTERNATIONAL_PROVIDERS:
        from bot.services.payment_gateways import check_invoice
        status = await check_invoice(adapter.provider_id, intent, provider_order)
        return record_payment_provider_check(intent.order_id, status)
    if adapter.custom:
        from bot.services.custom_payments import check_custom_payment_order

        order = find_order_by_order_id(intent.order_id) or {}
        order.update({
            'order_id': intent.order_id,
            'payment_type': intent.payment_type,
            'purpose': intent.purpose,
            'purpose_data': dict(intent.purpose_data),
            'base_currency': intent.base_currency,
            'nominal_amount_minor': intent.nominal_amount_minor,
            'payable_amount_minor': intent.payable_amount_minor,
            'nominal_amount_cents': intent.nominal_amount_cents,
            'payable_amount_cents': intent.payable_amount_cents,
            'charge_amount': _decimal_text(intent.charge_amount or Decimal('0')),
            'charge_currency': intent.charge_currency,
            'description': intent.description,
            'rate_snapshot': dict(intent.rate_snapshot),
        })
        result = await check_custom_payment_order(
            provider_id,
            order,
            allow_canceled_recheck=allow_canceled_recheck,
        )
        return _normalize_status(result.get('status'))
    elif adapter.provider_id == 'cryptobot':
        from bot.services.cryptobot import (
            check_cryptobot_invoice,
            cryptobot_lifecycle_lock,
        )

        async with cryptobot_lifecycle_lock():
            known = get_payment_check_status(intent.order_id, allow_canceled_recheck=allow_canceled_recheck)
            if known is not None:
                return record_payment_provider_check(intent.order_id, known)
            if not external_id:
                raise ValueError('Crypto Pay invoice id is missing')
            raw_expected_amount = provider_order.get('charge_amount')
            expected_currency = str(provider_order.get('charge_currency') or '').upper()
            try:
                expected_amount = Decimal(str(raw_expected_amount))
            except (InvalidOperation, TypeError, ValueError) as error:
                raise ValueError(
                    'Crypto Pay immutable charge snapshot is invalid'
                ) from error
            intent_currency = str(intent.charge_currency or '').upper()
            if (
                not expected_amount.is_finite()
                or expected_amount <= 0
                or intent.charge_amount is None
                or expected_amount != intent.charge_amount
                or expected_currency not in {'RUB', 'USD'}
                or expected_currency != intent_currency
                or str(provider_order.get('payment_type') or '') != 'cryptobot'
                or str(provider_order.get('purpose') or '') != intent.purpose
            ):
                raise ValueError('Crypto Pay immutable charge snapshot is missing')
            stored_metadata = dict(provider_order.get('metadata') or {})
            stored_metadata_id = str(stored_metadata.get('invoice_id') or '').strip()
            if stored_metadata_id and stored_metadata_id != external_id:
                raise ValueError('Crypto Pay persisted invoice id is inconsistent')
            checked = await check_cryptobot_invoice(
                invoice_id=external_id,
                order_id=intent.order_id,
                amount=expected_amount,
                fiat=expected_currency,
            )
            status = checked.status
            metadata_update = stored_metadata
            metadata_update.update(dict(checked.metadata))
            return record_payment_provider_check(
                intent.order_id,
                status,
                metadata=metadata_update,
            )
    else:
        status = await _check_builtin_status(adapter, intent, provider_order)
    return record_payment_provider_check(
        intent.order_id,
        status,
        metadata=metadata_update,
    )


async def _create_builtin_link_invoice(
    adapter: PaymentProviderAdapter,
    intent: PaymentIntent,
    quote: PaymentQuote,
    *,
    telegram_id: int,
    bot_username: str,
) -> dict[str, Any]:
    if adapter.provider_id in INTERNATIONAL_PROVIDERS:
        from bot.services.payment_gateways import create_invoice
        return await create_invoice(adapter.provider_id, intent, quote, bot_username=bot_username)
    from bot.services.billing import (
        build_crypto_payment_url,
        create_cardlink_payment,
        create_platega_payment,
        create_wata_payment,
        create_yookassa_qr_payment,
        extract_item_id_from_url,
    )

    amount_rub = quote.charge_amount
    common = {
        'amount_rub': amount_rub,
        'order_id': intent.order_id,
        'description': intent.description,
        'bot_name': bot_username,
    }
    if adapter.provider_id == 'crypto':
        item_id = extract_item_id_from_url(get_setting('crypto_item_url', ''))
        if not item_id:
            raise ValueError('Crypto payment item is not configured')
        return {
            'provider_payment_id': intent.order_id,
            'payment_url': build_crypto_payment_url(
                item_id=item_id,
                invoice_id=intent.order_id,
                price_cents=int(quote.raw.get('final_amount') or 0),
            ),
            'status': 'pending',
            'metadata': {'push_confirmation': True},
        }
    if adapter.provider_id == 'cryptobot':
        from bot.services.cryptobot import create_cryptobot_invoice

        return await create_cryptobot_invoice(
            order_id=intent.order_id,
            amount=quote.charge_amount,
            fiat=quote.charge_currency,
            description=intent.description,
        )
    if adapter.provider_id == 'yookassa_qr':
        raw = await create_yookassa_qr_payment(**common)
        return _link_result(raw, 'yookassa_payment_id')
    if adapter.provider_id == 'wata':
        raw = await create_wata_payment(**common)
        return _link_result(raw, 'wata_link_id')
    if adapter.provider_id == 'platega':
        raw = await create_platega_payment(**common, user_telegram_id=telegram_id)
        return _link_result(raw, 'platega_transaction_id')
    if adapter.provider_id in CARDLINK_PROFILES:
        raw = await create_cardlink_payment(**common, provider_id=adapter.provider_id)
        return _link_result(raw, 'cardlink_bill_id')
    raise ValueError('Unsupported built-in link provider')


async def _create_custom_invoice(
    adapter: PaymentProviderAdapter,
    intent: PaymentIntent,
    quote: PaymentQuote,
    *,
    telegram_id: int,
    bot_username: str,
) -> dict[str, Any]:
    from bot.utils.payment_provider_registry import create_payment

    context = {
        'provider_id': adapter.provider_id,
        'payment_type': adapter.payment_type,
        'order_id': intent.order_id,
        'user_id': intent.user_id,
        'telegram_id': telegram_id,
        'purpose': intent.purpose,
        'purpose_data': dict(intent.purpose_data),
        'base_currency': intent.base_currency,
        'nominal_amount_minor': intent.nominal_amount_minor,
        'payable_amount_minor': intent.payable_amount_minor,
        'nominal_amount_cents': intent.nominal_amount_cents,
        'payable_amount_cents': intent.payable_amount_cents,
        'amount_cents': int(quote.raw.get('final_amount') or 0),
        'charge_amount': _decimal_text(quote.charge_amount),
        'charge_currency': quote.charge_currency,
        'currency': quote.charge_currency,
        'rate_snapshot': dict(quote.rate_snapshot),
        'description': intent.description,
        'quote': dict(quote.raw),
        'bot_username': bot_username,
    }
    from database.requests import get_payment_order_terms
    terms = get_payment_order_terms(intent.order_id)
    if terms and terms['source'] in {'site', 'mini_app'}:
        from bot.services.billing import build_payment_return_url
        context['return_url'] = build_payment_return_url(bot_username, adapter.provider_id, intent.order_id)
    return await create_payment(adapter.provider_id, context)


async def _check_builtin_status(
    adapter: PaymentProviderAdapter,
    intent: PaymentIntent,
    provider_order: dict,
) -> str:
    from bot.services.payment_api import checking_before_cancel
    from bot.services.payment_gateways.common import ExpectedPayment
    from bot.services.billing import (
        check_cardlink_payment_status,
        check_platega_payment_status,
        check_wata_payment_status,
        check_yookassa_payment_status,
    )

    if adapter.provider_id == 'crypto':
        return 'pending'
    if adapter.provider_id in {'stars', 'cards'}:
        return 'pending'
    external_id = str(provider_order.get('provider_payment_id') or '')
    if not external_id:
        raise ValueError('Provider payment id is missing')
    verification: dict[str, Any] = {'order_id': intent.order_id}
    if checking_before_cancel():
        verification['expected'] = ExpectedPayment.from_binding(intent, provider_order)
    if adapter.provider_id in CARDLINK_PROFILES:
        status = await check_cardlink_payment_status(external_id, provider_id=adapter.provider_id, **verification)
        return _normalize_status(status)
    checkers = {
        'yookassa_qr': check_yookassa_payment_status,
        'wata': check_wata_payment_status,
        'platega': check_platega_payment_status,
    }
    checker = checkers.get(adapter.provider_id)
    if checker is None:
        raise ValueError('Provider status checker is missing')
    return _normalize_status(await checker(external_id, **verification))


def _link_result(raw: Mapping[str, Any], external_key: str) -> dict[str, Any]:
    return {
        'provider_payment_id': str(raw[external_key]),
        'payment_url': str(raw.get('qr_url') or ''),
        'qr_image_data': raw.get('qr_image_data'),
        'status': raw.get('status') or 'pending',
        'metadata': {},
    }


def _normalize_status(value: Any) -> str:
    normalized = str(value or 'pending').strip().casefold()
    if normalized in {'succeeded', 'success', 'paid', 'confirmed', 'closed', 'overpaid'}:
        return 'succeeded'
    if normalized in {'canceled', 'cancelled', 'failed', 'fail', 'expired', 'declined'}:
        return 'canceled'
    return 'pending'


def _decimal_text(value: Decimal) -> str:
    rendered = format(value, 'f')
    if '.' in rendered:
        rendered = rendered.rstrip('0').rstrip('.')
    return rendered or '0'


__all__ = [
    'PaymentProviderAdapter',
    'ProviderInvoice',
    'check_provider_invoice',
    'can_check_provider_invoice',
    'create_provider_invoice',
    'get_payment_provider_adapter',
    'has_available_custom_payment_method',
    'has_available_payment_method',
    'list_payment_provider_adapters',
]
