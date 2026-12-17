"""Administrator workflow for creating a standalone panel client/subscription."""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from localization import text as _tr
from bot.keyboards.admin import (
    client_create_confirm_kb,
    client_create_days_kb,
    client_create_devices_kb,
    client_create_email_kb,
    client_create_inbounds_kb,
    client_create_result_kb,
    client_create_server_kb,
    client_create_traffic_kb,
)
from bot.services.panel_sync_coordinator import regular_panel_operation
from bot.services.vpn_api import (
    VPNAPIError,
    get_client_from_server_data,
    get_client_inbound_descriptors,
    panel_client_exists,
    provision_client_on_server,
    resolve_panel_client_limits,
)
from bot.states.admin_states import AdminStates
from bot.utils.admin import is_admin
from bot.utils.admin_dialog import (
    render_admin_dialog,
    render_admin_dialog_from_input,
)
from bot.utils.inbounds import format_inbound_label
from bot.utils.key_limits import format_duration_days, format_traffic_gb
from bot.utils.panel_email import is_managed_panel_email
from bot.utils.panel_errors import admin_panel_error
from bot.utils.text import escape_html, get_message_text_for_storage
from database.requests import get_active_servers, get_user_by_panel_email

logger = logging.getLogger(__name__)

router = Router()

CLIENT_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]*$")


def normalize_client_email(raw: str) -> Optional[str]:
    """Normalize an administrator-provided panel client identifier."""
    value = (raw or "").strip()
    if not value or len(value) > 64 or not CLIENT_EMAIL_PATTERN.fullmatch(value):
        return None
    if not value.casefold().startswith(("user_", "site_")):
        value = f"user_{value}"
    if len(value) > 64 or not is_managed_panel_email(value):
        return None
    if value.casefold() in {"user_", "site_"}:
        return None
    return value


def _get_active_server(server_id: Any) -> Optional[Dict[str, Any]]:
    try:
        normalized = int(server_id)
    except (TypeError, ValueError):
        return None
    for server in get_active_servers():
        if int(server["id"]) == normalized:
            return server
    return None


def _days_text(days: int) -> str:
    return format_duration_days(days)


def _traffic_text(traffic_gb: int) -> str:
    return format_traffic_gb(traffic_gb)


def _devices_text(devices: int) -> str:
    if int(devices) > 0:
        return _tr("tariffs.render_tariff_view.6", p0=f"{int(devices)}")
    return _tr("client_create.devices_unlimited_value.1")


def _describe_inbound(item: Dict[str, Any]) -> str:
    return format_inbound_label(item)


def _selected_inbounds(data: Dict[str, Any]) -> List[int]:
    available_ids = {
        int(item["id"])
        for item in (data.get("create_client_inbounds") or [])
        if str(item.get("id", "")).lstrip("-").isdigit()
    }
    result: List[int] = []
    for value in data.get("create_client_selected_inbounds") or []:
        try:
            inbound_id = int(value)
        except (TypeError, ValueError):
            continue
        if inbound_id in available_ids and inbound_id not in result:
            result.append(inbound_id)
    return result


def _descriptors_view(descriptors) -> List[Dict[str, Any]]:
    available: List[Dict[str, Any]] = []
    for descriptor in descriptors:
        if not descriptor.available:
            continue
        available.append(
            {
                "id": int(descriptor.id),
                "remark": str(descriptor.remark or ""),
                "tag": str(descriptor.tag or ""),
                "protocol": str(descriptor.protocol or ""),
                "port": descriptor.port,
            }
        )
    return available


async def _render(
    message: Message,
    state: FSMContext,
    text: str,
    reply_markup,
    *,
    from_input: bool = False,
) -> Message:
    render = render_admin_dialog_from_input if from_input else render_admin_dialog
    return await render(message, state, text, reply_markup=reply_markup)


def _email_prompt(server: Dict[str, Any]) -> str:
    return _tr(
        "client_create.email_prompt.1",
        p0=escape_html(str(server.get("name") or server.get("id") or "?")),
    )


def _days_prompt(email: str) -> str:
    return _tr("client_create.days_prompt.1", p0=escape_html(email))


def _traffic_prompt(email: str, days: int) -> str:
    return _tr(
        "client_create.traffic_prompt.1",
        p0=escape_html(email),
        p1=_days_text(days),
    )


def _devices_prompt(email: str, days: int, traffic_gb: int) -> str:
    return _tr(
        "client_create.devices_prompt.1",
        p0=escape_html(email),
        p1=_days_text(days),
        p2=_traffic_text(traffic_gb),
    )


def _inbounds_text(
    server: Dict[str, Any],
    descriptors: List[Dict[str, Any]],
    selected: List[int],
    traffic_gb: int,
) -> str:
    selected_set = set(selected)
    lines = [
        _tr(
            "client_create.inbounds_prompt.1",
            p0=escape_html(str(server.get("name") or server.get("id") or "?")),
            p1=_traffic_text(traffic_gb),
        ),
        "",
    ]
    for item in descriptors:
        mark = "✅" if int(item["id"]) in selected_set else "⬜"
        lines.append(f"{mark} {escape_html(_describe_inbound(item))}")
    lines.extend(
        [
            "",
            _tr(
                "client_create.inbounds_selected.1",
                p0=f"{len(selected)}",
                p1=f"{len(descriptors)}",
            ),
        ]
    )
    return "\n".join(lines)


def _summary_text(
    server: Dict[str, Any],
    data: Dict[str, Any],
    descriptors: List[Dict[str, Any]],
    selected: List[int],
) -> str:
    email = str(data.get("create_client_email") or "")
    days = int(data.get("create_client_days") or 0)
    traffic_gb = int(data.get("create_client_traffic_gb") or 0)
    devices = int(data.get("create_client_devices") or 0)
    selected_set = set(selected)
    lines = [
        _tr("client_create.summary.1"),
        "",
        _tr(
            "client_create.summary.2",
            p0=escape_html(str(server.get("name") or server.get("id") or "?")),
        ),
        _tr("client_create.summary.3", p0=escape_html(email)),
        _tr("client_create.summary.4", p0=_days_text(days)),
        _tr("client_create.summary.5", p0=_traffic_text(traffic_gb)),
        _tr("client_create.summary.7", p0=_devices_text(devices)),
        _tr("client_create.summary.6", p0=f"{len(selected)}"),
    ]
    for item in descriptors:
        if int(item["id"]) in selected_set:
            lines.append(f"• {escape_html(_describe_inbound(item))}")
    lines.extend(["", _tr("client_create.summary.8")])
    return "\n".join(lines)


async def _show_server_selection(
    message: Message,
    state: FSMContext,
    *,
    from_input: bool = False,
) -> None:
    servers = get_active_servers()
    await state.set_state(AdminStates.create_client_server)
    if not servers:
        await _render(
            message,
            state,
            _tr("client_create.no_active_servers.1"),
            client_create_result_kb(),
            from_input=from_input,
        )
        return
    await _render(
        message,
        state,
        _tr("client_create.server_select.1"),
        client_create_server_kb(servers),
        from_input=from_input,
    )


@router.callback_query(F.data == "admin_client_create")
async def start_create_client(callback: CallbackQuery, state: FSMContext):
    """Entry point for creating a standalone panel client."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    await _show_server_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data.startswith("admin_client_server:"))
async def select_create_client_server(callback: CallbackQuery, state: FSMContext):
    """Selects the server whose inbounds will host the new client."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    try:
        server_id = int(callback.data.partition(":")[2])
    except (TypeError, ValueError):
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    server = _get_active_server(server_id)
    if server is None:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    try:
        panel_client = get_client_from_server_data(server)
        descriptors = await get_client_inbound_descriptors(panel_client)
    except VPNAPIError as exc:
        logger.error(
            "Could not load inbounds for server %s: %s",
            server_id,
            exc,
        )
        await callback.answer(admin_panel_error(exc, server), show_alert=True)
        return
    except Exception:
        logger.exception(
            "Unexpected error loading inbounds for server %s",
            server_id,
        )
        await callback.answer(
            _tr("client_create.server_select.3"),
            show_alert=True,
        )
        return
    available = _descriptors_view(descriptors)
    if not available:
        await callback.answer(
            _tr("client_create.server_select.2"),
            show_alert=True,
        )
        return
    await state.update_data(
        create_client_server_id=server_id,
        create_client_inbounds=available,
        create_client_selected_inbounds=[int(item["id"]) for item in available],
        create_client_email=None,
        create_client_days=None,
        create_client_traffic_gb=None,
        create_client_devices=None,
    )
    await state.set_state(AdminStates.create_client_email)
    await _render(
        callback.message,
        state,
        _email_prompt(server),
        client_create_email_kb(),
    )
    await callback.answer()


@router.message(AdminStates.create_client_email, F.text, ~F.text.startswith("/"))
async def process_create_client_email(message: Message, state: FSMContext):
    """Validates the administrator-provided client identifier."""
    if not is_admin(message.from_user.id):
        return
    raw = get_message_text_for_storage(message, "plain").strip()
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    if server is None:
        await _show_server_selection(message, state, from_input=True)
        return
    email = normalize_client_email(raw)
    if email is None:
        await _render(
            message,
            state,
            _tr("client_create.email_invalid.1"),
            client_create_email_kb(),
            from_input=True,
        )
        return
    try:
        panel_client = get_client_from_server_data(server)
        existing = await panel_client_exists(panel_client, email)
    except VPNAPIError as exc:
        logger.error(
            "Could not check client %s on server %s: %s",
            email,
            server.get("id"),
            exc,
        )
        await _render(
            message,
            state,
            admin_panel_error(exc, server),
            client_create_email_kb(),
            from_input=True,
        )
        return
    except Exception:
        logger.exception("Could not check existing client %s", email)
        await _render(
            message,
            state,
            _tr("client_create.server_select.3"),
            client_create_email_kb(),
            from_input=True,
        )
        return
    if existing:
        await _render(
            message,
            state,
            _tr("client_create.email_exists_panel.1", p0=escape_html(email)),
            client_create_email_kb(),
            from_input=True,
        )
        return
    if get_user_by_panel_email(email):
        await _render(
            message,
            state,
            _tr("client_create.email_exists_db.1", p0=escape_html(email)),
            client_create_email_kb(),
            from_input=True,
        )
        return
    await state.update_data(create_client_email=email)
    await state.set_state(AdminStates.create_client_days)
    await _render(
        message,
        state,
        _days_prompt(email),
        client_create_days_kb(),
        from_input=True,
    )


async def _advance_to_traffic(
    target: Message,
    state: FSMContext,
    days: int,
    *,
    from_input: bool = False,
) -> None:
    data = await state.get_data()
    email = str(data.get("create_client_email") or "")
    await state.update_data(create_client_days=int(days))
    await state.set_state(AdminStates.create_client_traffic)
    await _render(
        target,
        state,
        _traffic_prompt(email, int(days)),
        client_create_traffic_kb(),
        from_input=from_input,
    )


@router.message(AdminStates.create_client_days, F.text, ~F.text.startswith("/"))
async def process_create_client_days(message: Message, state: FSMContext):
    """Parses the validity period in days (0 means unlimited)."""
    if not is_admin(message.from_user.id):
        return
    raw = get_message_text_for_storage(message, "plain").strip()
    if not raw.isdigit() or not 0 <= int(raw) <= 99999:
        await _render(
            message,
            state,
            _tr("client_create.days_invalid.1"),
            client_create_days_kb(),
            from_input=True,
        )
        return
    await _advance_to_traffic(message, state, int(raw), from_input=True)


@router.callback_query(F.data == "admin_client_days_unlimited")
async def set_create_client_days_unlimited(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Sets an unlimited validity period."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_days.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    await _advance_to_traffic(callback.message, state, 0)
    await callback.answer()


async def _advance_to_devices(
    target: Message,
    state: FSMContext,
    traffic_gb: int,
    *,
    from_input: bool = False,
) -> None:
    data = await state.get_data()
    email = str(data.get("create_client_email") or "")
    days = int(data.get("create_client_days") or 0)
    await state.update_data(create_client_traffic_gb=int(traffic_gb))
    await state.set_state(AdminStates.create_client_devices)
    await _render(
        target,
        state,
        _devices_prompt(email, days, int(traffic_gb)),
        client_create_devices_kb(),
        from_input=from_input,
    )


async def _advance_to_inbounds(
    target: Message,
    state: FSMContext,
    devices: int,
    *,
    from_input: bool = False,
) -> None:
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    available = data.get("create_client_inbounds") or []
    if server is None or not available:
        await _show_server_selection(target, state, from_input=from_input)
        return
    previous = set(_selected_inbounds(data))
    selected = [
        int(item["id"]) for item in available if int(item["id"]) in previous
    ]
    if not selected:
        selected = [int(item["id"]) for item in available]
    traffic_gb = int(data.get("create_client_traffic_gb") or 0)
    await state.update_data(
        create_client_devices=int(devices),
        create_client_selected_inbounds=selected,
    )
    await state.set_state(AdminStates.create_client_inbounds)
    await _render(
        target,
        state,
        _inbounds_text(server, available, selected, traffic_gb),
        client_create_inbounds_kb(available, selected),
        from_input=from_input,
    )


@router.message(AdminStates.create_client_traffic, F.text, ~F.text.startswith("/"))
async def process_create_client_traffic(message: Message, state: FSMContext):
    """Parses the traffic limit in GB (0 means unlimited)."""
    if not is_admin(message.from_user.id):
        return
    raw = get_message_text_for_storage(message, "plain").strip()
    if not raw.isdigit() or not 0 <= int(raw) <= 99999:
        await _render(
            message,
            state,
            _tr("client_create.traffic_invalid.1"),
            client_create_traffic_kb(),
            from_input=True,
        )
        return
    await _advance_to_devices(message, state, int(raw), from_input=True)


@router.callback_query(F.data == "admin_client_traffic_unlimited")
async def set_create_client_traffic_unlimited(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Sets an unlimited traffic limit."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_traffic.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    await _advance_to_devices(callback.message, state, 0)
    await callback.answer()


@router.message(AdminStates.create_client_devices, F.text, ~F.text.startswith("/"))
async def process_create_client_devices(message: Message, state: FSMContext):
    """Parses the device limit (0 means unlimited)."""
    if not is_admin(message.from_user.id):
        return
    raw = get_message_text_for_storage(message, "plain").strip()
    if not raw.isdigit() or not 0 <= int(raw) <= 999:
        await _render(
            message,
            state,
            _tr("client_create.devices_invalid.1"),
            client_create_devices_kb(),
            from_input=True,
        )
        return
    await _advance_to_inbounds(message, state, int(raw), from_input=True)


@router.callback_query(F.data == "admin_client_devices_unlimited")
async def set_create_client_devices_unlimited(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Sets an unlimited device limit."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_devices.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    await _advance_to_inbounds(callback.message, state, 0)
    await callback.answer()


async def _render_inbounds_selection(
    message: Message,
    state: FSMContext,
) -> None:
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    available = data.get("create_client_inbounds") or []
    selected = _selected_inbounds(data)
    if server is None or not available:
        await _show_server_selection(message, state)
        return
    traffic_gb = int(data.get("create_client_traffic_gb") or 0)
    await _render(
        message,
        state,
        _inbounds_text(server, available, selected, traffic_gb),
        client_create_inbounds_kb(available, selected),
    )


@router.callback_query(F.data.startswith("admin_client_inbound:"))
async def toggle_create_client_inbound(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Toggles one inbound in the selection."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_inbounds.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    try:
        inbound_id = int(callback.data.partition(":")[2])
    except (TypeError, ValueError):
        await callback.answer(_tr("client_create.inbounds_stale.1"), show_alert=True)
        return
    data = await state.get_data()
    available_ids = {
        int(item["id"]) for item in (data.get("create_client_inbounds") or [])
    }
    if inbound_id not in available_ids:
        await callback.answer(_tr("client_create.inbounds_stale.1"), show_alert=True)
        return
    selected = set(_selected_inbounds(data))
    if inbound_id in selected:
        selected.remove(inbound_id)
    else:
        selected.add(inbound_id)
    await state.update_data(
        create_client_selected_inbounds=sorted(selected),
    )
    await _render_inbounds_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "admin_client_inbounds_all")
async def select_all_create_client_inbounds(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Selects every available inbound."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_inbounds.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    data = await state.get_data()
    available = data.get("create_client_inbounds") or []
    if not available:
        await callback.answer(_tr("client_create.inbounds_stale.1"), show_alert=True)
        return
    await state.update_data(
        create_client_selected_inbounds=[
            int(item["id"]) for item in available
        ],
    )
    await _render_inbounds_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "admin_client_inbounds_none")
async def clear_create_client_inbounds(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Clears the inbound selection."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_inbounds.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    await state.update_data(create_client_selected_inbounds=[])
    await _render_inbounds_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "admin_client_inbounds_done")
async def finish_create_client_inbounds(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Moves from inbound selection to the confirmation summary."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if await state.get_state() != AdminStates.create_client_inbounds.state:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    available = data.get("create_client_inbounds") or []
    selected = _selected_inbounds(data)
    if server is None or not available:
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    if not selected:
        await callback.answer(_tr("client_create.inbounds_empty.1"), show_alert=True)
        return
    await state.set_state(AdminStates.create_client_confirm)
    await _render(
        callback.message,
        state,
        _summary_text(server, data, available, selected),
        client_create_confirm_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_client_back:"))
async def create_client_back(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Handles back navigation between creation steps."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    step = callback.data.partition(":")[2]
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    if step == "server" or server is None:
        await _show_server_selection(callback.message, state)
    elif step == "email":
        await state.set_state(AdminStates.create_client_email)
        await _render(
            callback.message,
            state,
            _email_prompt(server),
            client_create_email_kb(),
        )
    elif step == "days":
        email = data.get("create_client_email")
        if not email:
            await state.set_state(AdminStates.create_client_email)
            await _render(
                callback.message,
                state,
                _email_prompt(server),
                client_create_email_kb(),
            )
        else:
            await state.set_state(AdminStates.create_client_days)
            await _render(
                callback.message,
                state,
                _days_prompt(str(email)),
                client_create_days_kb(),
            )
    elif step == "traffic":
        email = data.get("create_client_email")
        days = data.get("create_client_days")
        if not email or days is None:
            await state.set_state(AdminStates.create_client_email)
            await _render(
                callback.message,
                state,
                _email_prompt(server),
                client_create_email_kb(),
            )
        else:
            await state.set_state(AdminStates.create_client_traffic)
            await _render(
                callback.message,
                state,
                _traffic_prompt(str(email), int(days)),
                client_create_traffic_kb(),
            )
    elif step == "devices":
        email = data.get("create_client_email")
        days = data.get("create_client_days")
        traffic_gb = data.get("create_client_traffic_gb")
        if not email or days is None or traffic_gb is None:
            await state.set_state(AdminStates.create_client_email)
            await _render(
                callback.message,
                state,
                _email_prompt(server),
                client_create_email_kb(),
            )
        else:
            await state.set_state(AdminStates.create_client_devices)
            await _render(
                callback.message,
                state,
                _devices_prompt(str(email), int(days), int(traffic_gb)),
                client_create_devices_kb(),
            )
    elif step == "inbounds":
        available = data.get("create_client_inbounds") or []
        if not available:
            await _show_server_selection(callback.message, state)
        else:
            await state.set_state(AdminStates.create_client_inbounds)
            await _render_inbounds_selection(callback.message, state)
    else:
        await _show_server_selection(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == "admin_client_create_cancel")
async def cancel_create_client(callback: CallbackQuery, state: FSMContext):
    """Cancels the standalone client creation."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    await state.clear()
    from bot.handlers.admin.users_list import show_users_menu

    await show_users_menu(callback, state)


@router.callback_query(F.data == "admin_client_confirm")
@regular_panel_operation
async def confirm_create_client(callback: CallbackQuery, state: FSMContext):
    """Serialize standalone panel client creation per administrator."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    from bot.services.user_locks import user_locks

    async with user_locks[callback.from_user.id]:
        await _confirm_create_client_locked(callback, state)


async def _confirm_create_client_locked(
    callback: CallbackQuery,
    state: FSMContext,
):
    """Creates the standalone panel client and subscription."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    data = await state.get_data()
    server = _get_active_server(data.get("create_client_server_id"))
    email = data.get("create_client_email")
    days = data.get("create_client_days")
    traffic_gb = data.get("create_client_traffic_gb")
    devices = data.get("create_client_devices")
    available = data.get("create_client_inbounds") or []
    selected = _selected_inbounds(data)
    if (
        server is None
        or not email
        or days is None
        or traffic_gb is None
        or devices is None
        or not available
        or not selected
    ):
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    try:
        days = int(days)
        traffic_gb = int(traffic_gb)
        devices = int(devices)
    except (TypeError, ValueError):
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    if (
        not 0 <= days <= 99999
        or not 0 <= traffic_gb <= 99999
        or not 0 <= devices <= 999
    ):
        await callback.answer(_tr("client_create.stale.1"), show_alert=True)
        return
    panel_client = None
    try:
        panel_client = get_client_from_server_data(server)
        existing = await panel_client_exists(panel_client, str(email))
    except VPNAPIError as exc:
        logger.error(
            "Could not check client %s on server %s: %s",
            email,
            server.get("id"),
            exc,
        )
        await callback.answer(admin_panel_error(exc, server), show_alert=True)
        return
    except Exception:
        logger.exception("Could not check existing client %s", email)
        await callback.answer(_tr("client_create.server_select.3"), show_alert=True)
        return
    if existing:
        await callback.answer(
            _tr(
                "client_create.email_exists_panel.1",
                p0=escape_html(str(email)),
            ),
            show_alert=True,
        )
        return

    sub_id = uuid.uuid4().hex
    traffic_bytes = traffic_gb * 1024 ** 3
    panel_limits = resolve_panel_client_limits(devices)
    provisioned = None
    try:
        provisioned = await provision_client_on_server(
            server_id=int(server["id"]),
            email=str(email),
            total_gb=traffic_gb,
            total_gb_bytes=traffic_bytes,
            expire_days=days,
            limit_ip=panel_limits.limit_ip,
            limit_hwid=panel_limits.limit_hwid,
            enable=True,
            tg_id="",
            sub_id=sub_id,
            inbound_ids=selected,
            client=panel_client,
        )
    except VPNAPIError as exc:
        if panel_client is not None:
            try:
                await panel_client.delete_client(str(email))
            except Exception:
                logger.exception(
                    "Could not delete unfinished client %s",
                    email,
                )
        logger.error(
            "Could not create client %s on server %s: %s",
            email,
            server.get("id"),
            exc,
        )
        await callback.answer(admin_panel_error(exc, server), show_alert=True)
        return
    except Exception:
        if panel_client is not None:
            try:
                await panel_client.delete_client(str(email))
            except Exception:
                logger.exception(
                    "Could not delete unfinished client %s",
                    email,
                )
        logger.exception(
            "Unexpected error creating client %s on server %s",
            email,
            server.get("id"),
        )
        await callback.answer(
            _tr("client_create.confirm.error.2"),
            show_alert=True,
        )
        return

    if (
        not provisioned
        or not provisioned.attached_inbound_ids
        or provisioned.failed_inbound_ids
        or not provisioned.complete
        or not provisioned.sub_id
    ):
        failed = dict(provisioned.failed_inbound_ids) if provisioned else {}
        try:
            await panel_client.delete_client(str(email))
        except Exception:
            logger.exception(
                "Could not delete partially created client %s",
                email,
            )
        logger.error(
            "Client %s was partially created on server %s: failed=%s",
            email,
            server.get("id"),
            failed,
        )
        await callback.answer(
            _tr("client_create.confirm.error.1"),
            show_alert=True,
        )
        return

    sub_url: Optional[str] = None
    try:
        sub_url = await panel_client.get_subscription_link(
            str(provisioned.sub_id)
        )
    except Exception:
        logger.exception(
            "Could not get subscription link for %s",
            email,
        )

    selected_set = set(selected)
    lines = [
        _tr("client_create.success.1"),
        "",
        _tr(
            "client_create.summary.2",
            p0=escape_html(str(server.get("name") or server.get("id") or "?")),
        ),
        _tr(
            "client_create.summary.3",
            p0=escape_html(str(provisioned.email or email)),
        ),
        _tr("client_create.summary.4", p0=_days_text(days)),
        _tr("client_create.summary.5", p0=_traffic_text(traffic_gb)),
        _tr("client_create.summary.7", p0=_devices_text(devices)),
        _tr(
            "client_create.summary.6",
            p0=f"{len(provisioned.attached_inbound_ids)}",
        ),
    ]
    for item in available:
        if int(item["id"]) in selected_set:
            lines.append(f"• {escape_html(_describe_inbound(item))}")
    lines.append("")
    if sub_url:
        lines.append(
            _tr("client_create.success.2", p0=escape_html(sub_url))
        )
    lines.append(
        _tr(
            "client_create.success.3",
            p0=escape_html(str(provisioned.sub_id)),
        )
    )
    await state.clear()
    await state.set_state(AdminStates.users_menu)
    await _render(
        callback.message,
        state,
        "\n".join(lines),
        client_create_result_kb(),
    )
    await callback.answer()
