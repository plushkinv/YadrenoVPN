"""Shared domain service for configuring a newly created VPN key."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Mapping

from bot.services.panel_sync_coordinator import regular_panel_operation
from bot.services.user_locks import user_locks

logger = logging.getLogger(__name__)


def _has_complete_binding(key: Mapping[str, Any]) -> bool:
    """Return whether a database row has the complete subscription identity."""
    return bool(
        key.get("server_id")
        and str(key.get("panel_email") or "").strip()
        and str(key.get("sub_id") or "").strip()
    )


class NewKeySetupStatus(str, Enum):
    """Stable outcomes consumed by interactive and background adapters."""

    READY = "ready"
    AWAITING_SERVER = "awaiting_server"
    PROVISIONING = "provisioning"
    UNAVAILABLE = "unavailable"
    RETRYABLE_FAILURE = "retryable_failure"


@dataclass(frozen=True)
class NewKeySetupResult:
    """One validated step of the new-key configuration state machine."""

    status: NewKeySetupStatus
    order_id: str
    key_id: int | None = None
    internal_user_id: int | None = None
    telegram_id: int | None = None
    username: str | None = None
    server_id: int | None = None
    server_name: str | None = None
    servers: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    key_data: Mapping[str, Any] | None = None
    page_key: str | None = None
    error_code: str | None = None
    error: str | None = None
    already_configured: bool = False
    managed: bool = False
    explicit_selection: bool = False
    deferred: bool = False
    notice: str | None = None

    @property
    def retryable(self) -> bool:
        return self.status is NewKeySetupStatus.RETRYABLE_FAILURE


@dataclass(frozen=True)
class _SetupContext:
    order: Mapping[str, Any]
    key: Mapping[str, Any]
    user: Mapping[str, Any]
    servers: tuple[Mapping[str, Any], ...]
    issuance: dict | None = None


def _owned_key(key_id: int, user: Mapping[str, Any]):
    from database.requests import get_key_details_for_user, get_vpn_key_by_id
    if user.get('telegram_id') is not None:
        return get_key_details_for_user(key_id, int(user['telegram_id']))
    key = get_vpn_key_by_id(key_id)
    return key if key and int(key['user_id']) == int(user['id']) else None


def _failure(
    order_id: str,
    *,
    status: NewKeySetupStatus,
    page_key: str,
    error_code: str,
    error: str | None = None,
    server_id: int | None = None,
    context: _SetupContext | None = None,
) -> NewKeySetupResult:
    return NewKeySetupResult(
        status=status,
        order_id=str(order_id),
        key_id=int(context.key["id"]) if context else None,
        internal_user_id=int(context.order["user_id"]) if context else None,
        telegram_id=(int(context.user['telegram_id'])
                     if context and context.user.get('telegram_id') is not None else None),
        username=(
            str(context.user.get("username") or "") or None
            if context
            else None
        ),
        servers=context.servers if context else (),
        server_id=server_id,
        managed=bool(context and context.issuance),
        page_key=page_key,
        error_code=error_code,
        error=error,
    )


def _load_setup_context(
    order_id: str,
    *,
    expected_telegram_id: int | None,
) -> _SetupContext | NewKeySetupResult:
    from bot.utils.groups import get_servers_for_key
    from database.requests import (
        find_order_by_order_id,
        get_payment_order_terms,
        get_active_servers,
        get_key_details_for_user,
        get_user_by_id,
    )

    normalized_order_id = str(order_id or "").strip()
    order = find_order_by_order_id(normalized_order_id)
    if not order or str(order.get("status") or "") != "paid":
        return _failure(
            normalized_order_id,
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="payment_order_unavailable",
            error_code="order_unavailable",
        )

    user = get_user_by_id(int(order.get("user_id") or 0))
    telegram_id = int((user or {}).get("telegram_id") or 0)
    if not user:
        return _failure(
            normalized_order_id,
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="key_operation_failed",
            error_code="owner_unavailable",
        )
    if expected_telegram_id is not None and telegram_id != int(expected_telegram_id):
        return _failure(
            normalized_order_id,
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="payment_order_unavailable",
            error_code="owner_mismatch",
        )

    key_id = int(order.get("vpn_key_id") or 0)
    key = _owned_key(key_id, user) if key_id else None
    if not key:
        return _failure(
            normalized_order_id,
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="key_operation_failed",
            error_code="key_unavailable",
        )

    tariff_id = int(order.get("tariff_id") or key.get("tariff_id") or 0)
    raw_servers = get_servers_for_key(tariff_id) if tariff_id else get_active_servers()
    from database.requests import get_key_entitlement
    if get_key_entitlement(key_id):
        from bot.services.order_terms import key_servers
        raw_servers = key_servers(key)
    servers = tuple(dict(server) for server in raw_servers)
    from database.requests import get_key_issuance
    issuance = get_key_issuance(key_id, normalized_order_id)
    if issuance and issuance['state'] == 'ready' and not _has_complete_binding(key):
        # A detached, previously issued key uses the normal reconfiguration flow.
        issuance = None
    return _SetupContext(
        order=dict(order),
        key=dict(key),
        user=dict(user),
        servers=servers,
        issuance=issuance,
    )


def _result_from_context(
    context: _SetupContext,
    status: NewKeySetupStatus,
    **kwargs: Any,
) -> NewKeySetupResult:
    return NewKeySetupResult(
        status=status,
        order_id=str(context.order["order_id"]),
        key_id=int(context.key["id"]),
        internal_user_id=int(context.order["user_id"]),
        telegram_id=(int(context.user['telegram_id']) if context.user.get('telegram_id') is not None else None),
        username=str(context.user.get("username") or "") or None,
        servers=context.servers,
        managed=bool(context.issuance),
        **kwargs,
    )


async def resolve_new_key_setup(
    order_id: str,
    *,
    expected_telegram_id: int | None = None,
    server_id: int | None = None,
) -> NewKeySetupResult:
    """Resolve the next deterministic step without mutating the key or panel."""
    explicit_selection = server_id is not None
    context = _load_setup_context(
        order_id,
        expected_telegram_id=expected_telegram_id,
    )
    if isinstance(context, NewKeySetupResult):
        return context

    if _has_complete_binding(context.key):
        return _result_from_context(
            context,
            NewKeySetupStatus.READY,
            server_id=int(context.key["server_id"]),
            key_data=dict(context.key),
            already_configured=True,
        )

    if context.issuance:
        from database.requests import is_key_active
        if context.user.get('is_banned') or not is_key_active(context.key):
            return _failure(order_id, status=NewKeySetupStatus.UNAVAILABLE,
                            page_key='key_operation_unavailable', error_code='inactive', context=context)

    if server_id is None:
        from database.requests import get_payment_order_terms
        terms = get_payment_order_terms(order_id)
        server_id = terms['tariff'].get('provision_server_id') if terms else None
    if not context.servers:
        return _failure(
            str(context.order["order_id"]),
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="new_key_no_servers",
            error_code="no_servers",
            server_id=server_id,
            context=context,
        )

    selected_server: Mapping[str, Any] | None = None
    if server_id is None:
        if len(context.servers) > 1:
            return _result_from_context(
                context,
                NewKeySetupStatus.AWAITING_SERVER,
                page_key="new_key_server_select",
            )
        selected_server = context.servers[0]
    else:
        selected_server = next(
            (
                server
                for server in context.servers
                if int(server.get("id") or 0) == int(server_id)
            ),
            None,
        )
        if selected_server is None:
            return _failure(
                str(context.order["order_id"]),
                status=NewKeySetupStatus.UNAVAILABLE,
                page_key="key_operation_unavailable",
                error_code="server_unavailable",
                server_id=server_id,
                context=context,
            )

    normalized_server_id = int(selected_server["id"])
    return _result_from_context(
        context,
        NewKeySetupStatus.PROVISIONING,
        server_id=normalized_server_id,
        explicit_selection=explicit_selection,
        server_name=str(selected_server.get("name") or "") or None,
    )


async def provision_new_key(
    setup: NewKeySetupResult,
    *,
    expected_telegram_id: int | None = None,
    manual: bool = False,
    worker: bool = False,
) -> NewKeySetupResult:
    """Provision one resolved draft exactly once within the process."""
    if setup.managed:
        from bot.services.key_issuance import advance_issuance
        return await advance_issuance(setup, manual=manual or setup.explicit_selection, worker=worker,
                                      expected_telegram_id=expected_telegram_id)
    if setup.status is not NewKeySetupStatus.PROVISIONING:
        return setup
    if setup.internal_user_id is None:
        return replace(
            setup,
            status=NewKeySetupStatus.UNAVAILABLE,
            page_key="key_operation_failed",
            error_code="owner_unavailable",
        )

    async with user_locks[int(setup.internal_user_id)]:
        current = await resolve_new_key_setup(
            setup.order_id,
            expected_telegram_id=expected_telegram_id,
            server_id=setup.server_id,
        )
        if current.status is not NewKeySetupStatus.PROVISIONING:
            return current
        try:
            from database.requests import get_payment_order_terms, get_vpn_key_by_id
            if get_payment_order_terms(current.order_id):
                from core.context import AccountContext, get_account_context
                from core.key_operations import mutate_key
                account = get_account_context()
                if account is None or account.account_id != current.internal_user_id:
                    account = AccountContext(current.internal_user_id, current.telegram_id, 'system')
                await mutate_key(account, 'configure', {'key_id': current.key_id, 'server_id': current.server_id},
                                 'setup:' + current.order_id, _policy_checked=True, _locked=True)
                return replace(current, status=NewKeySetupStatus.READY, key_data=get_vpn_key_by_id(current.key_id))
            # Legacy orders do not create an account operation of their own.
            # Respect a pending server choice before touching the panel.
            from database.requests import assert_key_mutation_ready
            assert_key_mutation_ready(current.key_id)
            return await _provision_resolved_new_key(current)
        except Exception as error:
            logger.exception(
                "New key provisioning failed order=%s key=%s server=%s",
                current.order_id,
                current.key_id,
                current.server_id,
            )
            return replace(
                current,
                status=NewKeySetupStatus.RETRYABLE_FAILURE,
                page_key="key_operation_failed",
                error_code="provisioning_failed",
                error=str(error),
            )


@regular_panel_operation
async def _provision_resolved_new_key(
    setup: NewKeySetupResult,
    *,
    existing_key: bool = False,
    candidate_email: str | None = None,
) -> NewKeySetupResult:
    from bot.services.vpn_api import (
        calculate_panel_total_for_key,
        get_client,
        get_key_expiry_time_ms,
        provision_client_on_server,
        resolve_key_panel_limits,
    )
    from bot.utils.billing_values import resolve_duration_days
    from bot.utils.panel_email import generate_unique_panel_email
    from database.requests import (
        find_order_by_order_id,
        get_payment_order_terms,
        get_key_details_for_user,
        get_tariff_by_id,
        get_user_by_id,
        update_payment_key_id,
        update_vpn_key_binding,
    )

    order = find_order_by_order_id(setup.order_id)
    if not order or not setup.key_id or not setup.internal_user_id or not setup.server_id:
        raise RuntimeError("New-key setup context disappeared")
    user = get_user_by_id(int(order['user_id']))
    key = _owned_key(setup.key_id, user) if user else None
    if not key:
        raise RuntimeError("New-key draft disappeared")
    if _has_complete_binding(key):
        return replace(
            setup,
            status=NewKeySetupStatus.READY,
            key_data=dict(key),
            already_configured=True,
        )

    from bot.services.order_terms import order_tariff
    from database.requests import get_key_entitlement
    entitlement = get_key_entitlement(setup.key_id) if candidate_email else None
    access_order = entitlement['order_id'] if entitlement else setup.order_id
    if access_order != setup.order_id:
        existing_key = True
    tariff_id = key.get('tariff_id') if existing_key else order.get('tariff_id')
    tariff = order_tariff(access_order, int(tariff_id or key.get('tariff_id') or 0))
    if not user or not tariff:
        raise RuntimeError("New-key owner or tariff is unavailable")

    stable_identity = f"payment-key:{setup.order_id}:{setup.key_id}"
    panel_email = candidate_email or generate_unique_panel_email(
        user,
        stable_identity=stable_identity,
    )
    days = resolve_duration_days(order)
    limit_gb = max(0, int(tariff.get("traffic_limit_gb") or 0))
    persisted_limit_bytes = (
        max(0, int(key.get("traffic_limit") or 0))
        if "traffic_limit" in key
        else None
    )
    if existing_key:
        # A detached key can already have usage and a newer tariff than its purchase.
        persisted_limit_bytes = calculate_panel_total_for_key(key)
    exact_expiry_time_ms = (
        get_key_expiry_time_ms(dict(key))
        if "expires_at" in key
        else None
    )
    panel_limits = resolve_key_panel_limits(key)
    requested_sub_id = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"yadrenovpn-subscription:{stable_identity}",
    ).hex
    provisioned = await provision_client_on_server(
        server_id=setup.server_id,
        email=panel_email,
        total_gb=limit_gb,
        total_gb_bytes=persisted_limit_bytes,
        expire_days=days,
        expiry_time_ms=exact_expiry_time_ms,
        limit_ip=panel_limits.limit_ip,
        limit_hwid=panel_limits.limit_hwid,
        enable=not bool(user.get('is_banned')),
        tg_id=str(setup.telegram_id) if setup.telegram_id is not None else '',
        sub_id=requested_sub_id,
        **({'expected_sub_id': requested_sub_id} if candidate_email or get_payment_order_terms(setup.order_id) else {}),
    )
    ready_count = len(provisioned.attached_inbound_ids)
    effective_sub_id = str(provisioned.sub_id or "").strip()
    if ready_count == 0 or not effective_sub_id:
        if candidate_email:
            # Keep the same identity for reconciliation. An inconclusive read
            # does not prove that the remote client belongs to this order.
            raise RuntimeError("Panel did not confirm the subscription")
        try:
            await (await get_client(setup.server_id)).delete_client(panel_email)
        except Exception:
            logger.exception(
                "Failed to clean unusable subscription candidate order=%s email=%s",
                setup.order_id,
                panel_email,
            )
        raise RuntimeError("Panel did not provision any subscription inbound")
    if not update_vpn_key_binding(
        key_id=setup.key_id,
        server_id=setup.server_id,
        panel_email=panel_email,
        sub_id=effective_sub_id,
    ):
        if candidate_email:
            raise RuntimeError("Failed to persist subscription key configuration")
        try:
            await (await get_client(setup.server_id)).delete_client(panel_email)
        except Exception:
            logger.exception(
                "Failed to clean unbound subscription candidate order=%s email=%s",
                setup.order_id,
                panel_email,
            )
        raise RuntimeError("Failed to persist subscription key configuration")

    try:
        from bot.services.subscription_composition import (
            schedule_key_subscription_reconciles,
        )

        schedule_key_subscription_reconciles(key_id=int(setup.key_id))
    except Exception as error:
        logger.warning(
            "Could not immediately schedule subscription composition after "
            "key configuration key=%s type=%s",
            setup.key_id,
            type(error).__name__,
        )

    if provisioned.complete:
        sync_stats = {
            "created": ready_count,
            "deleted": 0,
            "enabled": 0,
            "disabled": 0,
            "updated": 0,
            "skipped": ready_count,
            "reset": 0,
            "errors": 0,
            "ok": 1,
        }
    else:
        from bot.services.vpn_api import sync_key_to_panel_state

        sync_kwargs = (
            {"panel_snapshot": provisioned.snapshot}
            if provisioned.snapshot is not None
            else {}
        )
        try:
            sync_stats = await sync_key_to_panel_state(setup.key_id, **sync_kwargs)
        except Exception as error:
            logger.warning(
                "Initial subscription reconciliation failed order=%s key=%s: %s",
                setup.order_id,
                setup.key_id,
                error,
                exc_info=True,
            )
            sync_stats = {
                "created": ready_count,
                "deleted": 0,
                "enabled": 0,
                "disabled": 0,
                "updated": 0,
                "skipped": ready_count,
                "reset": 0,
                "errors": 1,
                "ok": 0,
            }
    event_context = {
        "panel_email": panel_email,
        "sub_id": effective_sub_id,
        "sync_stats": sync_stats,
    }

    if sync_stats.get('ok') and not sync_stats.get('errors'):
        from database.requests import complete_key_entitlement_sync
        complete_key_entitlement_sync(setup.key_id, access_order)

    update_payment_key_id(setup.order_id, setup.key_id)
    from bot.services.key_lifecycle import emit_key_lifecycle_event_safe

    await emit_key_lifecycle_event_safe(
        "key_configured",
        {
            "key_id": setup.key_id,
            "user_id": int(order["user_id"]),
            "tariff_id": int((key if existing_key else order).get("tariff_id") or 0),
            "order_id": setup.order_id,
            "server_id": setup.server_id,
            "created_in_this_flow": False,
            **event_context,
        },
    )
    from bot.services.extension_completion import (
        run_extension_completion_after_key_configured,
    )

    await run_extension_completion_after_key_configured(
        setup.order_id,
        key_id=setup.key_id,
    )

    ready_key = _owned_key(setup.key_id, user)
    if not ready_key:
        raise RuntimeError("Configured key cannot be loaded")
    return replace(
        setup,
        status=NewKeySetupStatus.READY,
        key_data=dict(ready_key),
        already_configured=False,
        page_key=None,
        error_code=None,
        error=None,
    )


__all__ = [
    "NewKeySetupResult",
    "NewKeySetupStatus",
    "provision_new_key",
    "resolve_new_key_setup",
]
