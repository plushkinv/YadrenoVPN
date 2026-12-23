"""
Dialogue with the Yadreno Admin agent and the /yaa context command.
"""
from __future__ import annotations

from localization import text as _tr

import asyncio
import json
from collections.abc import Awaitable, Callable
import uuid
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from aiogram import BaseMiddleware, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.admin import (
    broadcast_editor_kb,
    yadreno_admin_agent_kb,
    yadreno_admin_cancel_key_kb,
    yadreno_admin_chat_kb,
    yadreno_admin_no_key_kb,
    yadreno_admin_request_error_kb,
)
from bot.keyboards.admin_yadreno import YadrenoResume, yadreno_admin_final_kb, yadreno_admin_input_kb
from bot.handlers.admin.yadreno_admin_input import (
    PENDING_YAA_INPUT_KEY,
    PendingYaaInput,
    accept_yaa_input,
    close_yaa_input,
    get_pending_yaa_input,
    render_yaa_input_error,
)
from bot.utils.yadreno_admin_audio import audio_upload_meta, message_audio_kind
from bot.services.temporary_files import UPLOAD_MAX_BYTES, UPLOAD_MAX_FILES
from bot.services.page_context import PageContext, get_page_context
from bot.services.yadreno_admin_page_binding import (
    YaaPageBinding,
    clear_yaa_page_binding,
    get_yaa_page_binding,
    make_yaa_page_binding,
    remember_yaa_page_binding,
)
from bot.services.yadreno_admin import (
    UPLOAD_TMP_DIR,
    YADRENO_ADMIN_BROADCAST_TOPIC_ID,
    YADRENO_ADMIN_CHAT_TOPIC_ID,
    YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID,
    YADRENO_ADMIN_YAA_TOPIC_ID,
    YadrenoAdminError,
    YadrenoAdminFinal,
    YadrenoAdminLatest,
    YadrenoAdminProgressEvent,
    YadrenoAdminRequestStopped,
    YadrenoAdminUpload,
    cancel_active_dialog,
    detect_public_server_ip,
    fetch_latest_dialog_event,
    get_active_request_id,
    get_last_request_id,
    is_local_request_active,
    normalize_yadreno_admin_api_key,
    run_dialog,
    run_dialog_with_uploads,
    resume_active_dialog,
    start_new_chat,
    yadreno_admin_message_storage_format,
)
from bot.handlers.admin.yadreno_text_batches import TextBatches, chat_key, prompt_too_large
from bot.states.admin_states import AdminStates
from bot.utils.admin import is_admin
from bot.utils.admin_videos import AGENT_MODES, CUSTOMIZATION_GUIDES, video_guides
from bot.utils.page_renderer import (
    get_page_data,
    render_page,
)
from bot.utils.text import (
    escape_html,
    get_message_text_for_storage,
    safe_edit_or_send,
)
from bot.utils.yadreno_admin_errors import (
    format_yadreno_admin_error,
    yadreno_admin_error_alert,
)
from bot.utils.yadreno_admin_delivery import deliver_final_images, edit_or_send_yadreno_admin_final, send_yadreno_admin_final
from database.requests import (
    create_bot_database_backup,
    get_display_timezone,
    get_setting,
    get_yadreno_admin_api_key,
    is_yadreno_admin_core_changes_enabled,
    get_user_ui_texts_fingerprint,
    set_yadreno_admin_server_ip,
    set_yadreno_admin_api_key,
)
from bot.utils.telegram_links import build_telegram_link

router = Router()

YADRENO_ADMIN_FSM_TOPIC_KEY = "yadreno_topic_id"
YADRENO_ADMIN_ALLOWED_TOPIC_IDS = frozenset({
    YADRENO_ADMIN_CHAT_TOPIC_ID,
    YADRENO_ADMIN_BROADCAST_TOPIC_ID,
    YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID,
    YADRENO_ADMIN_YAA_TOPIC_ID,
})
YADRENO_ADMIN_UPLOAD_MAX_MB = 10
YADRENO_ADMIN_UPLOAD_MAX_BYTES = UPLOAD_MAX_BYTES
YADRENO_ADMIN_UPLOAD_MAX_FILES = UPLOAD_MAX_FILES
YADRENO_ADMIN_ALBUM_DEBOUNCE_SEC = 1.0


@dataclass
class _YadrenoAlbumBuffer:
    """Short-lived Telegram media group buffer for one Yadreno Admin turn."""

    user_id: int
    topic_id: int
    api_key: str
    media_group_id: str
    first_message: Message
    messages: list[Message] = field(default_factory=list)
    flush_task: asyncio.Task | None = None
    pending_input: PendingYaaInput | None = None
    state: FSMContext | None = None


_yadreno_album_buffers: dict[tuple[int, int, str], _YadrenoAlbumBuffer] = {}
_yadreno_album_locks: dict[tuple[int, int, str], asyncio.Lock] = {}


def _yadreno_request_error_keyboard(
    admin_id: int,
    topic_id: int,
    error: YadrenoAdminError | None = None,
):
    """Return controls matching the persisted state after a failed turn."""
    return yadreno_admin_request_error_kb(
        topic_id,
        active_request=(
            (error is not None and error.cancel_button_text is not None)
            or get_active_request_id(admin_id, topic_id=topic_id) is not None
        ),
        cancel_button_text=error.cancel_button_text if error is not None else None,
        configuration_error=(
            error is not None and error.kind == "configuration"
        ),
        show_api_key_action=(
            error is None
            or error.kind not in {
                "maintenance",
                "service_unavailable",
                "transport",
                "protocol",
            }
        ),
    )


async def _show_yadreno_callback_error(
    callback: CallbackQuery,
    error: YadrenoAdminError,
    topic_id: int,
) -> None:
    """Render actionable configuration failures instead of hiding them in alerts."""
    if error.kind == "configuration":
        await safe_edit_or_send(
            callback.message,
            format_yadreno_admin_error(error),
            reply_markup=_yadreno_request_error_keyboard(
                callback.from_user.id,
                topic_id,
                error,
            ),
        )
        await callback.answer()
        return
    await callback.answer(yadreno_admin_error_alert(error), show_alert=True)


def _missing_key_text(topic_id: int = YADRENO_ADMIN_CHAT_TOPIC_ID) -> str:
    """The text of the api_key setup screen."""
    yadreno_admin_link = build_telegram_link('YadrenoAdmin_Bot')
    guides = CUSTOMIZATION_GUIDES if topic_id == YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID else (AGENT_MODES,)
    return _tr(
        'yadreno_admin.missing_key_text.1', p0=yadreno_admin_link, p1=yadreno_admin_link,
        videos=video_guides(*guides),
    )


def _chat_intro_text() -> str:
    """Agent chat screen text."""
    return _tr('yadreno_admin.chat_intro_text.1', videos=video_guides(AGENT_MODES))


def _customization_intro_text() -> str:
    """Build the intro text for the separate YadrenoVPN customization chat."""
    if is_yadreno_admin_core_changes_enabled():
        core_policy_text = (
            _tr('yadreno_admin.customization_intro_text.1')
        )
    else:
        core_policy_text = (
            _tr('yadreno_admin.customization_intro_text.2')
        )
    return _tr(
        'yadreno_admin.customization_intro_text.3',
        p0=core_policy_text,
        videos=video_guides(*CUSTOMIZATION_GUIDES),
    )


def _progress_text(title: str, content: str) -> str:
    """Formats the hub progress event for a Telegram HTML message."""
    body = escape_html(content.strip()) if content else _tr('yadreno_admin.progress_text.1')
    return f"{title}\n\n{body}"


def _format_final_response(content: str) -> str:
    """Formats the final agent response for Telegram."""
    return content or _tr('yadreno_admin.format_final_response.1')


async def _deliver_message_images(message, final):
    if getattr(final, "image_request", None) is not None:
        await deliver_final_images(message.bot, message.chat.id, final, thread_id=message.message_thread_id)


async def _deliver_after_page_refresh(message: Message, final: YadrenoAdminFinal, topic_id: int):
    if final.show_resume:
        await send_yadreno_admin_final(
            message.bot, chat_id=message.chat.id, thread_id=message.message_thread_id,
            fallback_html=_format_final_response(final.content), rich_markdown=final.rich_markdown,
            reply_markup=yadreno_admin_final_kb(topic_id, final),
        )
    await _deliver_message_images(message, final)


async def _deliver_final_response(
    message: Message,
    final: YadrenoAdminFinal,
    topic_id: int,
    *,
    suffix: str = "",
    rich_suffix: str | None = None,
) -> Message:
    """Deliver one hub final through the negotiated Rich/HTML adapter."""
    fallback_html = _format_final_response(final.content) + suffix
    rich_markdown = (
        final.rich_markdown + (suffix if rich_suffix is None else rich_suffix)
        if final.rich_markdown
        else None
    )
    delivered = await edit_or_send_yadreno_admin_final(
        message,
        fallback_html=fallback_html,
        rich_markdown=rich_markdown,
        reply_markup=yadreno_admin_final_kb(topic_id, final),
    )
    await _deliver_message_images(message, final)
    return delivered


def _format_latest_event(latest: YadrenoAdminLatest) -> str | None:
    """Formats a snapshot for the manual recovery button."""
    if latest.final is not None:
        return _format_final_response(latest.final.content)
    if latest.progress is not None:
        title = (
            _tr('yadreno_admin.format_latest_event.1')
            if latest.progress.event == "task_update"
            else "🤖 <b>Yadreno Admin</b>"
        )
        return _progress_text(title, latest.progress.content)
    return None


def _callback_topic_id(data: str | None, prefix: str) -> int:
    """Gets topic_id from callback data, saving legacy fallback."""
    raw = data or ""
    if raw == prefix:
        return YADRENO_ADMIN_CHAT_TOPIC_ID
    _, _, suffix = raw.partition(":")
    try:
        return int(suffix)
    except (TypeError, ValueError):
        return YADRENO_ADMIN_CHAT_TOPIC_ID


def _existing_message_html(message: Message) -> str:
    """Return the current message body while preserving Telegram HTML."""
    formatted = (
        getattr(message, "html_text", None)
        or getattr(message, "html_caption", None)
    )
    if formatted:
        return formatted
    plain = getattr(message, "text", None) or getattr(message, "caption", None)
    return escape_html(plain) if plain else _tr('yadreno_admin.existing_message_html.1')


async def _show_idle_agent_controls(message: Message, topic_id: int) -> None:
    """Replace a stale cancel button after the request has already completed."""
    await safe_edit_or_send(
        message,
        _existing_message_html(message),
        reply_markup=yadreno_admin_final_kb(topic_id, None),
    )


def _normalize_yadreno_topic_id(raw_topic_id: Any) -> int:
    """Returns the resolved topic_id of the agent chat."""
    try:
        topic_id = int(raw_topic_id)
    except (TypeError, ValueError):
        return YADRENO_ADMIN_CHAT_TOPIC_ID
    if topic_id in YADRENO_ADMIN_ALLOWED_TOPIC_IDS:
        return topic_id
    return YADRENO_ADMIN_CHAT_TOPIC_ID


async def _activate_yadreno_chat_lane(
    state: FSMContext,
    topic_id: int = YADRENO_ADMIN_CHAT_TOPIC_ID,
) -> int:
    """Transfers the administrator to the agent chat and remembers the active lane."""
    normalized_topic_id = _normalize_yadreno_topic_id(topic_id)
    await state.set_state(AdminStates.yadreno_chat)
    await state.update_data(**{YADRENO_ADMIN_FSM_TOPIC_KEY: normalized_topic_id})
    return normalized_topic_id


async def _current_yadreno_chat_topic_id(state: FSMContext) -> int:
    """Reads the agent's active chat lane from FSM."""
    data = await state.get_data()
    return _normalize_yadreno_topic_id(data.get(YADRENO_ADMIN_FSM_TOPIC_KEY))


class _YadrenoProgressRenderer:
    """Edits intermediate Yadreno Admin events in the current chat."""

    def __init__(self, anchor: Message, topic_id: int = YADRENO_ADMIN_CHAT_TOPIC_ID):
        self._anchor = anchor
        self._topic_id = topic_id
        self._cancel_button_text: str | None = None
        self._live_status_message: Message | None = anchor
        self._status_messages: dict[str, Message] = {}
        self._task_message: Message | None = None
        self._last_live_status_text = _progress_text(
            "🤖 <b>Yadreno Admin</b>",
            _tr('yadreno_admin.init.1'),
        )

    def turn_options(self, actor):
        """Bind non-private chats and Telegram topics to their original delivery destination."""
        options = {"progress_callback": self.handle}
        chat_id = getattr(getattr(self._anchor, "chat", None), "id", None)
        thread_id = getattr(self._anchor, "message_thread_id", None)
        if type(chat_id) is int and (chat_id != actor or thread_id is not None):
            options["image_destination"] = (chat_id, thread_id)
        return options

    @property
    def final_target(self) -> Message:
        """The message to be replaced with the final response."""
        return self._live_status_message or self._anchor

    async def handle(self, event: YadrenoAdminProgressEvent) -> None:
        """Shows status/task_update and continues polling."""
        if event.cancel_button_text is not None:
            self._cancel_button_text = event.cancel_button_text
        if event.event == "status":
            await self._show_status(event)
            return
        if event.event == "task_update":
            await self._show_task_update(event)

    async def _show_status(self, event: YadrenoAdminProgressEvent) -> None:
        slot = event.slot or "status"
        text = _progress_text("🤖 <b>Yadreno Admin</b>", event.content)
        is_live_status = slot in {"status", "heartbeat"}

        if is_live_status:
            self._last_live_status_text = text
            target = self._live_status_message or self._anchor
            updated = await safe_edit_or_send(
                target,
                text,
                reply_markup=yadreno_admin_agent_kb(
                    self._topic_id, cancel_button_text=self._cancel_button_text,
                ),
            )
            self._live_status_message = updated
            self._status_messages[slot] = updated
            if self._task_message is None:
                self._anchor = updated
            return

        target = self._status_messages.get(slot)
        force_new = target is None
        if target is None:
            target = self._live_status_message or self._anchor

        updated = await safe_edit_or_send(
            target,
            text,
            reply_markup=yadreno_admin_agent_kb(
                self._topic_id, cancel_button_text=self._cancel_button_text,
            ),
            force_new=force_new,
        )
        self._status_messages[slot] = updated

    async def _show_task_update(self, event: YadrenoAdminProgressEvent) -> None:
        text = _progress_text(_tr('yadreno_admin.format_latest_event.1'), event.content)
        if self._task_message is not None:
            self._task_message = await safe_edit_or_send(
                self._task_message,
                text,
                reply_markup=yadreno_admin_agent_kb(
                    self._topic_id, cancel_button_text=self._cancel_button_text,
                ),
            )
            return

        target = self._live_status_message or self._anchor
        self._task_message = await safe_edit_or_send(
            target,
            text,
            reply_markup=yadreno_admin_agent_kb(
                self._topic_id, cancel_button_text=self._cancel_button_text,
            ),
        )
        self._anchor = self._task_message
        self._live_status_message = await safe_edit_or_send(
            self._task_message,
            self._last_live_status_text,
            reply_markup=yadreno_admin_agent_kb(
                self._topic_id, cancel_button_text=self._cancel_button_text,
            ),
            force_new=True,
        )
        self._status_messages["status"] = self._live_status_message
        self._status_messages["heartbeat"] = self._live_status_message

    async def delete_progress_messages(self) -> None:
        """Removes all renderer progress messages without crashing the script."""
        messages = [
            self._anchor,
            self._task_message,
            self._live_status_message,
            *self._status_messages.values(),
        ]
        seen: set[int] = set()
        for msg in messages:
            if msg is None:
                continue
            message_id = getattr(msg, "message_id", None)
            key = int(message_id) if message_id is not None else id(msg)
            if key in seen:
                continue
            seen.add(key)
            try:
                await msg.delete()
            except Exception:
                pass


async def _show_yadreno_entry(target: Message | CallbackQuery, state: FSMContext) -> None:
    """Shows the key setup screen or opens chat mode."""
    api_key = get_yadreno_admin_api_key()
    message = target.message if isinstance(target, CallbackQuery) else target
    if not api_key:
        await state.clear()
        await safe_edit_or_send(
            message,
            _missing_key_text(),
            reply_markup=yadreno_admin_no_key_kb(),
        )
        return

    await _activate_yadreno_chat_lane(state, YADRENO_ADMIN_CHAT_TOPIC_ID)
    await safe_edit_or_send(
        message,
        _chat_intro_text(),
        reply_markup=yadreno_admin_chat_kb(YADRENO_ADMIN_CHAT_TOPIC_ID),
    )


async def _show_yadreno_customization_entry(
    target: Message | CallbackQuery,
    state: FSMContext,
) -> None:
    """Open the separate YadrenoVPN customization lane."""
    api_key = get_yadreno_admin_api_key()
    message = target.message if isinstance(target, CallbackQuery) else target
    if not api_key:
        await state.clear()
        await safe_edit_or_send(
            message,
            _missing_key_text(YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID),
            reply_markup=yadreno_admin_no_key_kb(),
        )
        return

    await _activate_yadreno_chat_lane(state, YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID)
    await safe_edit_or_send(
        message,
        _customization_intro_text(),
        reply_markup=yadreno_admin_chat_kb(YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID),
    )


@router.callback_query(F.data == "admin_yadreno")
async def show_yadreno_admin(callback: CallbackQuery, state: FSMContext):
    """Opens the Yadreno Admin section."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return
    await callback.answer()
    await _show_yadreno_entry(callback, state)


@router.callback_query(F.data == "admin_yadreno_customization")
async def show_yadreno_customization(callback: CallbackQuery, state: FSMContext):
    """Open the separate YadrenoVPN customization section."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return
    await callback.answer()
    await _show_yadreno_customization_entry(callback, state)


@router.callback_query(F.data.startswith("admin_yadreno_new_chat"))
async def start_yadreno_new_chat(callback: CallbackQuery, state: FSMContext):
    """Opens a new chat if the agent is not currently busy."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await callback.answer()
        await _show_yadreno_entry(callback, state)
        return

    topic_id = _callback_topic_id(callback.data, "admin_yadreno_new_chat")
    previous_binding = get_yaa_page_binding(callback.from_user.id, topic_id)
    try:
        result = await start_new_chat(
            callback.from_user.id,
            api_key,
            topic_id=topic_id,
        )
    except YadrenoAdminError as e:
        await _show_yadreno_callback_error(callback, e, topic_id)
        return

    if result.status != "ok":
        await safe_edit_or_send(
            callback.message,
            escape_html(result.response_text),
            reply_markup=yadreno_admin_agent_kb(
                topic_id, cancel_button_text=result.cancel_button_text,
            ),
        )
        await callback.answer()
        return

    if (
        topic_id == YADRENO_ADMIN_YAA_TOPIC_ID
        and get_yaa_page_binding(callback.from_user.id, topic_id) is previous_binding
    ):
        clear_yaa_page_binding(callback.from_user.id, topic_id)
    await _activate_yadreno_chat_lane(state, topic_id)
    await safe_edit_or_send(
        callback.message,
        escape_html(result.response_text),
        reply_markup=yadreno_admin_chat_kb(topic_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_yadreno_cancel"))
async def cancel_yadreno_dialog_button(callback: CallbackQuery):
    """Cancels an active agent request from a button."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await callback.answer(_tr('yadreno_admin.cancel_yadreno_dialog_button.1'), show_alert=True)
        return

    topic_id = _callback_topic_id(callback.data, "admin_yadreno_cancel")
    try:
        cancel_result = await cancel_active_dialog(
            callback.from_user.id,
            api_key,
            topic_id=topic_id,
        )
    except YadrenoAdminError as e:
        await _show_yadreno_callback_error(callback, e, topic_id)
        return

    await safe_edit_or_send(
        callback.message,
        escape_html(cancel_result.response_text),
        reply_markup=yadreno_admin_agent_kb(
            topic_id,
            active_request=cancel_result.cancel_button_text is not None,
            cancel_button_text=cancel_result.cancel_button_text,
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_yadreno_nudge"))
async def nudge_yadreno_dialog(callback: CallbackQuery):
    """Shows the latest snapshot via /latest without consuming polling."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await callback.answer(_tr('yadreno_admin.cancel_yadreno_dialog_button.1'), show_alert=True)
        return

    topic_id = _callback_topic_id(callback.data, "admin_yadreno_nudge")
    try:
        latest = await fetch_latest_dialog_event(
            callback.from_user.id,
            api_key,
            topic_id=topic_id,
        )
    except YadrenoAdminError as e:
        await _show_yadreno_callback_error(callback, e, topic_id)
        return

    if latest is None:
        await _show_idle_agent_controls(callback.message, topic_id)
        await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.1'), show_alert=False)
        return

    if latest.final is not None:
        await _deliver_final_response(callback.message, latest.final, topic_id)
        await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.2'))
        return

    text = _format_latest_event(latest)
    if text is None:
        active_request_id = get_active_request_id(
            callback.from_user.id,
            topic_id=topic_id,
        )
        if latest.resume_allowed and active_request_id is not None and not is_local_request_active(
            callback.from_user.id,
            topic_id=topic_id,
        ):
            await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.3'))
            progress = _YadrenoProgressRenderer(
                callback.message,
                topic_id=topic_id,
            )
            try:
                final = await resume_active_dialog(
                    callback.from_user.id,
                    api_key,
                    topic_id=topic_id,
                    progress_callback=progress.handle,
                )
            except YadrenoAdminRequestStopped:
                return
            except YadrenoAdminError as e:
                await safe_edit_or_send(
                    progress.final_target,
                    format_yadreno_admin_error(e),
                    reply_markup=_yadreno_request_error_keyboard(
                        callback.from_user.id,
                        topic_id,
                        e,
                    ),
                )
                return
            if final is not None:
                await _deliver_final_response(
                    progress.final_target, final, topic_id,
                )
                return
        await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.4'), show_alert=False)
        return

    active_request_id = get_active_request_id(
        callback.from_user.id,
        topic_id=topic_id,
    )
    if latest.resume_allowed and latest.final is None and active_request_id is not None and not is_local_request_active(
        callback.from_user.id,
        topic_id=topic_id,
    ):
        await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.3'))
        progress = _YadrenoProgressRenderer(
            await safe_edit_or_send(
                callback.message,
                text,
                reply_markup=yadreno_admin_agent_kb(
                    topic_id,
                    active_request=active_request_id is not None,
                    cancel_button_text=latest.cancel_button_text,
                ),
            ),
            topic_id=topic_id,
        )
        try:
            final = await resume_active_dialog(
                callback.from_user.id,
                api_key,
                topic_id=topic_id,
                progress_callback=progress.handle,
            )
        except YadrenoAdminRequestStopped:
            return
        except YadrenoAdminError as e:
            await safe_edit_or_send(
                progress.final_target,
                format_yadreno_admin_error(e),
                reply_markup=_yadreno_request_error_keyboard(
                    callback.from_user.id,
                    topic_id,
                    e,
                ),
            )
            return
        if final is not None:
            await _deliver_final_response(
                progress.final_target, final, topic_id,
            )
            return

    latest_keyboard = (
        yadreno_admin_final_kb(topic_id, latest.final)
        if latest.final is not None
        else yadreno_admin_agent_kb(
            topic_id,
            active_request=active_request_id is not None,
            cancel_button_text=latest.cancel_button_text,
        )
    )
    await safe_edit_or_send(
        callback.message,
        text,
        reply_markup=latest_keyboard,
    )
    await callback.answer(_tr('yadreno_admin.nudge_yadreno_dialog.2'))


@router.callback_query(F.data == "admin_yadreno_set_key")
async def start_yadreno_key_input(callback: CallbackQuery, state: FSMContext):
    """Switches the administrator to api_key input mode."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    await state.set_state(AdminStates.yadreno_waiting_api_key)
    await state.update_data(
        yadreno_editing_message=callback.message,
        yadreno_editing_message_id=callback.message.message_id,
    )
    yadreno_admin_link = build_telegram_link('YadrenoAdmin_Bot')
    await safe_edit_or_send(
        callback.message,
        _tr('yadreno_admin.start_yadreno_key_input.1', p0=f'{yadreno_admin_link}'),
        reply_markup=yadreno_admin_cancel_key_kb(),
    )
    await callback.answer()


@router.message(AdminStates.yadreno_waiting_api_key, F.text, ~F.text.startswith('/'))
async def save_yadreno_key(message: Message, state: FSMContext):
    """Saves the api_key and returns the administrator to the chat."""
    if not is_admin(message.from_user.id):
        return

    raw_api_key = get_message_text_for_storage(message, 'plain')
    try:
        api_key = normalize_yadreno_admin_api_key(raw_api_key)
    except ValueError:
        api_key = None

    data = await state.get_data()
    editing_message = data.get('yadreno_editing_message')

    try:
        await message.delete()
    except Exception:
        pass

    if api_key is None:
        await safe_edit_or_send(
            editing_message or message,
            _tr('yadreno_admin.save_yadreno_key.1'),
            reply_markup=yadreno_admin_cancel_key_kb(),
            force_new=editing_message is None,
        )
        return

    set_yadreno_admin_api_key(api_key)
    server_ip = await detect_public_server_ip(use_cache=False)
    set_yadreno_admin_server_ip(server_ip)

    await _activate_yadreno_chat_lane(state, YADRENO_ADMIN_CHAT_TOPIC_ID)
    target = editing_message or message
    ip_line = (
        _tr('yadreno_admin.save_yadreno_key.2', p0=f'{escape_html(server_ip)}')
        if server_ip
        else _tr('yadreno_admin.save_yadreno_key.3')
    )
    await safe_edit_or_send(
        target,
        _tr('yadreno_admin.save_yadreno_key.4', p0=f'{ip_line}'),
        reply_markup=yadreno_admin_chat_kb(YADRENO_ADMIN_CHAT_TOPIC_ID),
        force_new=editing_message is None,
    )


@router.message(Command("cancel"), AdminStates.yadreno_chat)
async def cancel_yadreno_dialog(message: Message, state: FSMContext):
    """Cancels the current agent request."""
    if not is_admin(message.from_user.id):
        return
    topic_id = await _current_yadreno_chat_topic_id(state)
    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await safe_edit_or_send(
            message,
            _missing_key_text(topic_id),
            reply_markup=yadreno_admin_no_key_kb(),
            force_new=True,
        )
        return

    try:
        cancelled = await cancel_active_dialog(
            message.from_user.id,
            api_key,
            topic_id=topic_id,
        )
    except YadrenoAdminError as e:
        await safe_edit_or_send(
            message,
            format_yadreno_admin_error(
                e,
                title=(
                    None
                    if e.kind == "configuration"
                    else _tr('yadreno_admin.cancel_yadreno_dialog.1')
                ),
            ),
            reply_markup=(
                _yadreno_request_error_keyboard(
                    message.from_user.id,
                    topic_id,
                    e,
                )
                if e.kind == "configuration"
                else None
            ),
            force_new=True,
        )
        return

    await safe_edit_or_send(
        message,
        escape_html(cancelled.response_text),
        reply_markup=yadreno_admin_agent_kb(
            topic_id,
            active_request=cancelled.cancel_button_text is not None,
            cancel_button_text=cancelled.cancel_button_text,
        ),
        force_new=True,
    )


class _TextContext(NamedTuple):
    topic: int
    installation: int
    binding: YaaPageBinding | PendingYaaInput | None
    editor: tuple[object, ...] | None
    last_request: int | None


class YadrenoTextMiddleware(BaseMiddleware):
    """Collect only text routed to the assistant. Keep the original Telegram event intact."""

    def __init__(self) -> None:
        import config

        self.batches = TextBatches(
            float(getattr(config, "YADRENO_TEXT_BATCH_DELAY", 2)),
            int(getattr(config, "YADRENO_TEXT_BATCH_LIMIT", 5)),
        )

    async def _context(self, message: Message, state: FSMContext) -> _TextContext | None:
        actor = message.from_user.id
        if not is_admin(actor):
            return None
        current = await state.get_state()
        if current == AdminStates.yadreno_waiting_task.state:
            pending = await get_pending_yaa_input(state)
            if pending is None:
                return None
            topic = pending.topic_id
            binding = pending
        elif current == AdminStates.yadreno_chat.state:
            topic = await _current_yadreno_chat_topic_id(state)
            binding = get_yaa_page_binding(actor, topic)
        else:
            return None
        api_key = get_yadreno_admin_api_key()
        if not api_key or is_local_request_active(actor, topic) or get_active_request_id(actor, topic) is not None:
            return None
        editor = None
        if topic == YADRENO_ADMIN_BROADCAST_TOPIC_ID:
            from database.db_broadcast_editor import get_broadcast_editor_snapshot

            snapshot = await asyncio.to_thread(get_broadcast_editor_snapshot, actor)
            editor = (snapshot["config_revision"], hash(snapshot["stage"]))
        # A process-local marker detects a replaced key without retaining the key itself.
        return _TextContext(topic, hash(api_key), binding, editor, get_last_request_id(actor, topic))

    async def __call__(
        self, handler: Callable[..., Awaitable[Any]], event: Message | CallbackQuery, data: dict[str, Any],
    ) -> Any:
        message = event.message if isinstance(event, CallbackQuery) else event
        if not isinstance(message, Message) or not event.from_user:
            return await handler(event, data)
        key = chat_key(message, event.from_user.id)
        if isinstance(event, CallbackQuery):
            action = event.data or ""
            if action.startswith("admin_yadreno_cancel") and self.batches.pending(key):
                topic = _callback_topic_id(action, "admin_yadreno_cancel")
                if self.batches.cancel(key, topic=topic):
                    await event.answer()
                    return None
            if action in {
                "admin_panel", "start", "yaa_report_exit", "yaa_broadcast_exit", "broadcast_editor_exit",
                "admin_yadreno", "admin_yadreno_set_key", "admin_yadreno_customization", "admin_yadreno_input_exit",
            } or action.startswith(("admin_yadreno_new_chat", "yaa_resume:")):
                self.batches.cancel(key)
            return await handler(event, data)

        if not data["handler"].flags.get("yadreno_text"):
            command = (event.text or "").partition(" ")[0].partition("@")[0]
            if command in {"/cancel", "/start", "/yaa", "/yaan"}:
                cancelled = self.batches.cancel(key)
                if cancelled and data["handler"].callback is cancel_yadreno_dialog:
                    return None
            return await handler(event, data)

        state = data["state"]
        context = await self._context(message, state)
        if context is None:
            self.batches.cancel(key)
            return await handler(event, data)
        formatted = isinstance(context.binding, PendingYaaInput) or yadreno_admin_message_storage_format(context.topic) == "html"
        part = message.html_text if formatted else message.text
        if not part or not part.strip():
            return await handler(event, data)
        result = self.batches.add(key, context, message.message_id, part)
        if result is None:
            return None
        text = await result
        if text is None or await self._context(message, state) != context:
            notice = "yadreno_admin.batch_cancelled"
        elif prompt_too_large(text):
            notice = "yadreno_admin.batch_too_large"
        else:
            data["batch_text"] = text
            return await handler(event, data)
        await safe_edit_or_send(message, _tr(notice), force_new=True)
        return None


@router.message(AdminStates.yadreno_chat, F.text, ~F.text.startswith('/'), flags={"yadreno_text": True})
async def handle_yadreno_chat_message(message: Message, state: FSMContext, batch_text: str | None = None) -> None:
    """Sends an admin message to the agent and displays the response."""
    if not is_admin(message.from_user.id):
        return

    topic_id = await _current_yadreno_chat_topic_id(state)
    await _run_chat_turn(message, message.from_user.id, state, topic_id, batch_text or _message_prompt_text(message, topic_id))


@router.callback_query(YadrenoResume.filter())
async def continue_yadreno_report(callback: CallbackQuery, callback_data: YadrenoResume, state: FSMContext):
    actor = callback.from_user.id
    topic_id = callback_data.topic_id
    if not is_admin(actor) or topic_id not in YADRENO_ADMIN_ALLOWED_TOPIC_IDS:
        await callback.answer(_tr("broadcast.show_broadcast_menu.1"), show_alert=True)
        return
    if get_last_request_id(actor, topic_id) != callback_data.request_id:
        await callback.answer(_tr("yadreno_admin.resume_unavailable"), show_alert=True)
        return
    await callback.answer()
    await _run_chat_turn(callback.message, actor, state, topic_id, "", resume_request_id=callback_data.request_id)


async def _run_chat_turn(message: Message, actor: int, state: FSMContext, topic_id: int, text: str,
                         *, resume_request_id: int | None = None, web_binding=None):
    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await safe_edit_or_send(
            message,
            _missing_key_text(topic_id),
            reply_markup=yadreno_admin_no_key_kb(),
            force_new=True,
        )
        return

    thinking = await safe_edit_or_send(
        message,
        _tr('yadreno_admin.handle_yadreno_chat_message.1'),
        reply_markup=None,
        force_new=True,
    )
    progress = _YadrenoProgressRenderer(
        thinking,
        topic_id=topic_id,
    )
    bound_page, bound_page_before = _capture_bound_yaa_page_state(
        actor,
        topic_id,
    )
    turn_options = progress.turn_options(actor)
    if web_binding is not None:
        turn_options.update(web_binding=web_binding,
                            accepted_callback=partial(_activate_yadreno_chat_lane, state, topic_id))
    if resume_request_id is not None:
        turn_options.update(resume_request_id=resume_request_id,
                            accepted_callback=partial(_activate_yadreno_chat_lane, state, topic_id))
    try:
        final = await run_dialog(
            actor,
            api_key,
            text,
            topic_id=topic_id,
            **turn_options,
        )
        if await _rerender_bound_yaa_page_if_changed(
            progress,
            actor,
            bound_page,
            bound_page_before,
            topic_id,
        ):
            await _deliver_after_page_refresh(progress.final_target, final, topic_id)
            return
        await _deliver_final_response(
            progress.final_target,
            final,
            topic_id=topic_id,
        )
    except YadrenoAdminRequestStopped:
        return
    except YadrenoAdminError as e:
        if web_binding is not None and e.kind in {'authentication', 'configuration', 'hub_rejection', 'maintenance'}:
            from bot.services.web_transition import rejected
            await asyncio.to_thread(rejected, web_binding)
        await safe_edit_or_send(
            progress.final_target,
            format_yadreno_admin_error(e),
            reply_markup=_yadreno_request_error_keyboard(
                actor,
                topic_id,
                e,
            ),
        )

    finally:
        if topic_id == YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID:
            from bot.services.web_transition import STATE
            from web_tools.paths import PROJECT_ROOT
            if (PROJECT_ROOT / 'web_runtime' / STATE).exists():
                await _show_site_transition(message)


async def _show_site_transition(message):
    from bot.keyboards.web_transition import transition_keyboard
    from bot.utils.update_block import get_blocked_message
    keyboard = await asyncio.to_thread(transition_keyboard)
    if keyboard:
        await safe_edit_or_send(message, get_blocked_message(), reply_markup=keyboard, force_new=True)


@router.callback_query(F.data.regexp(r"^site:(start|ask|reset|publish):[a-f0-9]{32}$"))
async def web_transition_action(callback: CallbackQuery, state: FSMContext):
    from bot.keyboards.web_transition import confirm_standard
    from bot.services import web_transition as migration
    from bot.utils.update_block import try_unblock, get_blocked_message, is_update_blocked
    from core.results import CoreError
    from web_tools.paths import PROJECT_ROOT

    actor = callback.from_user.id
    if not is_admin(actor):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return
    await callback.answer()
    _, action, identifier = callback.data.split(':')
    message = callback.message
    api_key = get_yadreno_admin_api_key()
    if action in ('start', 'publish') and not api_key:
        await _show_yadreno_customization_entry(callback, state)
        return
    try:
        if action == 'ask':
            await asyncio.to_thread(migration._expected, PROJECT_ROOT, identifier)
            await safe_edit_or_send(message, _tr('transition.warning'),
                                    reply_markup=confirm_standard(identifier), force_new=True)
            return
        if action == 'start':
            turn = await asyncio.to_thread(migration.begin, actor, api_key, identifier)
            if turn is None:
                await _show_site_transition(message)
                return
        elif action == 'publish':
            await asyncio.to_thread(migration.publish, actor, api_key, identifier)
        else:
            await asyncio.to_thread(migration.reset, actor, identifier)
    except migration.MissingReference:
        await safe_edit_or_send(message, _tr('transition.missing'), force_new=True)
        return
    except (ValueError, RuntimeError, OSError, CoreError, KeyError):
        await safe_edit_or_send(message, _tr('transition.stale'), force_new=True)
        await _show_site_transition(message)
        return
    if action == 'start':
        binding, prompt = turn
        await _run_chat_turn(message, actor, state, YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID, prompt, web_binding=binding)
        return
    try_unblock()
    await safe_edit_or_send(message, get_blocked_message() if is_update_blocked() else _tr('transition.done'))


def _serialize_for_compare(data: Any) -> str:
    """Serializes the page structure for before/after comparison."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)


def _get_yaa_editable_state(page_key: str) -> dict[str, Any]:
    """Returns the state, changing which should redraw the /yaa screen."""
    state: dict[str, Any] = {
        'page': get_page_data(page_key),
        'display_timezone': get_display_timezone(),
        'user_ui_texts_fingerprint': get_user_ui_texts_fingerprint(),
    }
    if page_key in {'my_keys', 'my_keys_empty'}:
        from bot.utils.my_keys_page import (
            MY_KEYS_ITEM_TEMPLATE_SETTING,
        )

        item_template = get_setting(MY_KEYS_ITEM_TEMPLATE_SETTING)
        if item_template is None:
            raise RuntimeError(
                f"Required setting {MY_KEYS_ITEM_TEMPLATE_SETTING!r} is missing"
            )
        state['my_keys_item_template'] = item_template
    return state


def _capture_bound_yaa_page_state(
    telegram_id: int,
    topic_id: int,
) -> tuple[YaaPageBinding | None, str | None]:
    """Capture editable state only when this lane has an active /yaa binding."""
    binding = get_yaa_page_binding(telegram_id, topic_id)
    if binding is None and topic_id not in {
        YADRENO_ADMIN_YAA_TOPIC_ID,
        YADRENO_ADMIN_CUSTOMIZATION_TOPIC_ID,
    }:
        return None, None
    if binding is None:
        return (
            None,
            _serialize_for_compare({
                'user_ui_texts_fingerprint': get_user_ui_texts_fingerprint(),
            }),
        )
    return (
        binding,
        _serialize_for_compare(_get_yaa_editable_state(binding.page_key)),
    )


async def _rerender_bound_yaa_page_if_changed(
    progress: _YadrenoProgressRenderer,
    telegram_id: int,
    binding: YaaPageBinding | None,
    before: str | None,
    topic_id: int = YADRENO_ADMIN_YAA_TOPIC_ID,
) -> bool:
    """Rerender the pinned Telegram page once after a completed changed turn."""
    if before is None:
        return False
    after_state = (
        _get_yaa_editable_state(binding.page_key)
        if binding is not None
        else {'user_ui_texts_fingerprint': get_user_ui_texts_fingerprint()}
    )
    after = _serialize_for_compare(after_state)
    if before == after:
        return False

    from bot.utils.user_ui_texts import reload_user_ui_text_cache

    reload_user_ui_text_cache()
    if binding is None:
        return False

    await progress.delete_progress_messages()
    page_context = binding.page_context()
    if page_context.page_key == "key_delivery":
        from bot.utils.key_sender import rerender_key_delivery_page_context

        if await rerender_key_delivery_page_context(page_context, telegram_id):
            _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
            return True
    if page_context.page_key == "qr_payment":
        from bot.handlers.user.payments.base import rerender_qr_payment_page_context

        if await rerender_qr_payment_page_context(page_context, telegram_id):
            _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
            return True
    if page_context.page_key in {"my_keys", "my_keys_empty"}:
        from bot.handlers.user.keys import rerender_my_keys_page_context

        if await rerender_my_keys_page_context(page_context, telegram_id):
            _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
            return True
    if page_context.page_key == "key_details":
        from bot.handlers.user.keys import rerender_key_details_page_context

        if await rerender_key_details_page_context(page_context, telegram_id):
            _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
            return True
    if page_context.page_key == "key_devices":
        from bot.handlers.user.keys import rerender_key_devices_page_context

        if await rerender_key_devices_page_context(page_context, telegram_id):
            _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
            return True
    await render_page(
        page_context.message,
        page_key=page_context.page_key,
        route_key=page_context.route_key,
        visibility=page_context.base_visibility,
        context=page_context.base_context,
        text_replacements=page_context.base_text_replacements,
        prepend_buttons=page_context.base_prepend_buttons,
        append_buttons=page_context.base_append_buttons,
    )
    _refresh_yaa_binding_after_rerender(telegram_id, topic_id, binding)
    return True


def _refresh_yaa_binding_after_rerender(
    telegram_id: int,
    topic_id: int,
    previous: YaaPageBinding,
) -> None:
    """Pins the fresh base/effective snapshot produced by the rerender."""
    if get_yaa_page_binding(telegram_id, topic_id) is not previous:
        return
    latest = get_page_context(telegram_id)
    if latest is None:
        return
    remember_yaa_page_binding(
        telegram_id,
        topic_id,
        latest,
        backup_path=previous.backup_path,
        attachment=previous.attachment,
    )


def _safe_upload_filename(raw_name: str | None, fallback: str) -> str:
    """Returns a safe filename without directories."""
    name = Path(raw_name or "").name.strip()
    return name or fallback


def _is_gif_document(document: Any | None) -> bool:
    """Checks if a Telegram document is a GIF animation."""
    if document is None:
        return False
    mime_type = (getattr(document, "mime_type", None) or "").lower()
    file_name = (getattr(document, "file_name", None) or "").lower()
    return mime_type == "image/gif" or file_name.endswith(".gif")


def _is_metadata_only_media(message: Message) -> bool:
    """Returns True for videos/GIFs that are not downloaded by the agent."""
    return bool(message.video or message.animation or _is_gif_document(message.document))


def _message_upload_size(message: Message) -> int | None:
    """Returns the size of an uploadable attachment without a get_file() request."""
    if message.photo:
        return getattr(message.photo[-1], "file_size", None)
    if message.document:
        return getattr(message.document, "file_size", None)
    audio = getattr(message, "voice", None) or getattr(message, "audio", None)
    if audio:
        return getattr(audio, "file_size", None)
    return None


def _format_upload_size(size_bytes: int) -> str:
    """Formats the file size for the message to the administrator."""
    return _tr('yadreno_admin.format_upload_size.1', p0=f'{size_bytes / (1024 * 1024):.1f}')


def _ensure_upload_size_allowed(message: Message, *, size_bytes: int | None = None) -> None:
    """Rejects uploadable files larger than the local limit before get_file()."""
    if size_bytes is None:
        size_bytes = _message_upload_size(message)
    if size_bytes is None or size_bytes <= YADRENO_ADMIN_UPLOAD_MAX_BYTES:
        return

    raise YadrenoAdminError(
        _tr('yadreno_admin.ensure_upload_size_allowed.1', p0=f'{_format_upload_size(size_bytes)}', p1=f'{YADRENO_ADMIN_UPLOAD_MAX_MB}'),
        user_message=(
            _tr('yadreno_admin.ensure_upload_size_allowed.2', p0=f'{YADRENO_ADMIN_UPLOAD_MAX_MB}')
        ),
    )


def _message_upload_meta(message: Message) -> tuple[str, str, str] | None:
    """Get metadata for files supported by Satellite upload, including audio."""
    audio = audio_upload_meta(message)
    if audio is not None:
        return audio
    if message.photo:
        photo = message.photo[-1]
        filename = f"photo_{message.message_id}.jpg"
        return photo.file_id, filename, "image/jpeg"

    document = message.document
    if document:
        if _is_gif_document(document):
            return None
        filename = _safe_upload_filename(
            document.file_name,
            f"document_{message.message_id}",
        )
        content_type = document.mime_type or "application/octet-stream"
        return document.file_id, filename, content_type

    return None


async def _download_yadreno_upload(message: Message) -> list[YadrenoAdminUpload]:
    """Downloads the Telegram attachment to a temporary file for the upload API."""
    meta = _message_upload_meta(message)
    if meta is None:
        return []

    file_id, filename, content_type = meta
    _ensure_upload_size_allowed(message)
    UPLOAD_TMP_DIR.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix or ".bin"
    local_path = UPLOAD_TMP_DIR / (
        f"{message.from_user.id}_{message.message_id}_{uuid.uuid4().hex}{suffix}"
    )

    try:
        telegram_file = await message.bot.get_file(file_id)
    except TelegramBadRequest as e:
        if "file is too big" in str(e).lower():
            raise YadrenoAdminError(
                _tr('yadreno_admin.download_yadreno_upload.1', p0=f'{YADRENO_ADMIN_UPLOAD_MAX_MB}'),
                user_message=(
                    _tr('yadreno_admin.download_yadreno_upload.2', p0=f'{YADRENO_ADMIN_UPLOAD_MAX_MB}')
                ),
            ) from e
        raise YadrenoAdminError(
            _tr('yadreno_admin.download_yadreno_upload.3', p0=f'{e}'),
            user_message=(
                _tr('yadreno_admin.download_yadreno_upload.4')
            ),
        ) from e
    except (TelegramAPIError, OSError, asyncio.TimeoutError) as error:
        raise YadrenoAdminError(
            "Telegram attachment lookup failed",
            user_message=_tr('yadreno_admin.download_yadreno_upload.4'),
        ) from error
    if not telegram_file.file_path:
        raise YadrenoAdminError(
            _tr('yadreno_admin.download_yadreno_upload.5'),
            user_message=(
                _tr('yadreno_admin.download_yadreno_upload.4')
            ),
        )
    try:
        _ensure_upload_size_allowed(message, size_bytes=getattr(telegram_file, "file_size", None))
        await message.bot.download_file(telegram_file.file_path, destination=local_path)
        _ensure_upload_size_allowed(message, size_bytes=local_path.stat().st_size)
    except BaseException as error:
        try:
            local_path.unlink(missing_ok=True)
        except OSError:
            pass
        if isinstance(error, (TelegramAPIError, OSError, asyncio.TimeoutError)):
            raise YadrenoAdminError(
                "Telegram attachment download failed",
                user_message=_tr('yadreno_admin.download_yadreno_upload.4'),
            ) from error
        raise
    return [
        YadrenoAdminUpload(
            path=local_path,
            filename=filename,
            content_type=content_type,
            audio_kind=message_audio_kind(message),
        )
    ]


async def _download_yadreno_turn_uploads(
    messages: list[Message], uploads: list[YadrenoAdminUpload],
) -> tuple[str, int]:
    """Collect one turn, preserving valid album files for the shared retention cleanup."""
    errors: list[YadrenoAdminError] = []
    overflow_count = 0
    for message in messages:
        try:
            if _message_upload_meta(message) is None:
                continue
            if len(uploads) >= YADRENO_ADMIN_UPLOAD_MAX_FILES:
                overflow_count += 1
                continue
            uploads.extend(await _download_yadreno_upload(message))
        except YadrenoAdminError as error:
            if len(messages) == 1:
                raise
            errors.append(error)
    if errors and not uploads and not any(_is_metadata_only_media(msg) for msg in messages):
        raise errors[0]
    notes = ""
    if errors:
        notes += _tr('yadreno_admin.download_yadreno_turn_uploads.1') + "\n".join(
            f"- {error.user_message or str(error)}" for error in errors[:3]
        )
    if overflow_count:
        notes += _tr('yadreno_admin.download_yadreno_turn_uploads.2', p0=f'{overflow_count}')
    return notes, overflow_count


def _extract_yaa_attachment_data(message: Message) -> dict[str, str] | None:
    """Returns the compact data of a file attached to /yaa."""
    if message.photo:
        photo = message.photo[-1]
        return {
            "media_type": "photo",
            "telegram_file_id": photo.file_id,
            "page_media_type": "photo",
            "usage": "ready_bot_api_file_id",
        }

    if message.video:
        video = message.video
        return {
            "media_type": "video",
            "telegram_file_id": video.file_id,
            "file_name": getattr(video, "file_name", None) or "",
            "mime_type": getattr(video, "mime_type", None) or "",
            "page_media_type": "video",
            "usage": "ready_bot_api_file_id",
            "analysis_supported": "false",
        }

    if message.animation:
        animation = message.animation
        return {
            "media_type": "animation",
            "telegram_file_id": animation.file_id,
            "file_name": getattr(animation, "file_name", None) or "",
            "mime_type": getattr(animation, "mime_type", None) or "",
            "page_media_type": "animation",
            "usage": "ready_bot_api_file_id",
            "analysis_supported": "false",
        }

    document = message.document
    if document and _is_gif_document(document):
        return {
            "media_type": "animation",
            "telegram_file_id": document.file_id,
            "file_name": document.file_name or "",
            "mime_type": document.mime_type or "",
            "page_media_type": "animation",
            "usage": "ready_bot_api_file_id",
            "analysis_supported": "false",
        }

    if document and (document.mime_type or "").startswith("image/"):
        return {
            "media_type": "image_document",
            "telegram_file_id": document.file_id,
            "file_name": document.file_name or "",
            "mime_type": document.mime_type or "",
            "page_media_type": "photo",
            "usage": "ready_bot_api_file_id",
        }

    if document:
        return {
            "media_type": "document",
            "file_name": document.file_name or "",
            "mime_type": document.mime_type or "",
            "usage": "not_page_image",
        }

    return None


def _extract_chat_attachment_context(message: Message) -> str:
    """Returns the context of a Telegram attachment for a regular Yadreno Admin chat."""
    if message.photo:
        photo = message.photo[-1]
        return (
            _tr('yadreno_admin.extract_chat_attachment_context.1', p0=f'{photo.file_id}')
        )

    if message.video:
        video = message.video
        return (
            _tr('yadreno_admin.extract_chat_attachment_context.2', p0=f'{video.file_id}', p1=f"{getattr(video, 'file_name', None) or ''}", p2=f"{getattr(video, 'mime_type', None) or ''}")
        )

    if message.animation:
        animation = message.animation
        return (
            _tr('yadreno_admin.extract_chat_attachment_context.3', p0=f'{animation.file_id}', p1=f"{getattr(animation, 'file_name', None) or ''}", p2=f"{getattr(animation, 'mime_type', None) or ''}")
        )

    document = message.document
    if document and _is_gif_document(document):
        return (
            _tr('yadreno_admin.extract_chat_attachment_context.4', p0=f'{document.file_id}', p1=f"{document.file_name or ''}", p2=f"{document.mime_type or ''}")
        )

    if document and (document.mime_type or "").startswith("image/"):
        return (
            _tr('yadreno_admin.extract_chat_attachment_context.5', p0=f'{document.file_id}', p1=f"{document.file_name or ''}", p2=f"{document.mime_type or ''}")
        )

    return ""


def _yadreno_album_key(message: Message, topic_id: int) -> tuple[int, int, str]:
    """Build a stable key for one Telegram media group in one chat lane."""
    return (
        int(message.from_user.id),
        topic_id,
        str(message.media_group_id),
    )


def _yadreno_album_lock(key: tuple[int, int, str]) -> asyncio.Lock:
    """Return the per-album lock without creating locks outside the event loop."""
    lock = _yadreno_album_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _yadreno_album_locks[key] = lock
    return lock


def _message_prompt_text(message: Message, topic_id: int) -> str:
    """Return the topic-appropriate prompt or caption from Telegram."""
    return get_message_text_for_storage(
        message,
        yadreno_admin_message_storage_format(topic_id),
    ).strip()


def _build_yadreno_album_prompt(messages: list[Message], topic_id: int) -> str:
    """Build one agent prompt from a Telegram media group."""
    prompt = next(
        (
            text
            for msg in messages
            if (text := _message_prompt_text(msg, topic_id))
        ),
        "",
    )
    if not prompt and not any(message_audio_kind(msg) for msg in messages):
        prompt = _tr('yadreno_admin.build_yadreno_album_prompt.1')
        if all(_is_metadata_only_media(msg) for msg in messages):
            prompt = (
                _tr('yadreno_admin.build_yadreno_album_prompt.2')
            )

    contexts: list[str] = []
    for index, msg in enumerate(messages, 1):
        context = _extract_chat_attachment_context(msg)
        if context:
            contexts.append(f"\n\n--- Attachment {index} ---{context}")
    return f"{prompt}{''.join(contexts)}"


async def _handle_yadreno_chat_album_item(
    message: Message,
    topic_id: int,
    api_key: str,
    *,
    pending_input: PendingYaaInput | None = None,
    state: FSMContext | None = None,
) -> None:
    """Buffer one media-group item and schedule a single Yadreno Admin turn."""
    key = _yadreno_album_key(message, topic_id)
    lock = _yadreno_album_lock(key)
    async with lock:
        buffer = _yadreno_album_buffers.get(key)
        if buffer is None:
            buffer = _YadrenoAlbumBuffer(
                user_id=message.from_user.id,
                topic_id=topic_id,
                api_key=api_key,
                media_group_id=str(message.media_group_id),
                first_message=message,
                pending_input=pending_input,
                state=state,
            )
            _yadreno_album_buffers[key] = buffer
        buffer.api_key = api_key
        buffer.messages.append(message)
        if buffer.flush_task and not buffer.flush_task.done():
            buffer.flush_task.cancel()
        buffer.flush_task = asyncio.create_task(_flush_yadreno_album_after_delay(key))


async def _flush_yadreno_album_after_delay(key: tuple[int, int, str]) -> None:
    """Flush one buffered Telegram album after the debounce window."""
    try:
        await asyncio.sleep(YADRENO_ADMIN_ALBUM_DEBOUNCE_SEC)
    except asyncio.CancelledError:
        return

    lock = _yadreno_album_locks.get(key)
    if lock is None:
        return
    async with lock:
        buffer = _yadreno_album_buffers.pop(key, None)

    if buffer is None:
        return

    try:
        await _process_yadreno_album_buffer(buffer)
    finally:
        if key not in _yadreno_album_buffers:
            _yadreno_album_locks.pop(key, None)


async def _process_yadreno_album_buffer(buffer: _YadrenoAlbumBuffer) -> None:
    """Download uploadable album files and run one Yadreno Admin request."""
    prompt = _build_yadreno_album_prompt(buffer.messages, buffer.topic_id)
    if buffer.pending_input is not None and buffer.state is not None:
        if await get_pending_yaa_input(buffer.state) is buffer.pending_input:
            await _submit_pending_yaa_input(
                buffer.first_message, buffer.state, buffer.pending_input,
                buffer.api_key, prompt, messages=buffer.messages,
            )
        return
    bound_page, bound_page_before = _capture_bound_yaa_page_state(
        buffer.user_id,
        buffer.topic_id,
    )
    thinking = await safe_edit_or_send(
        buffer.first_message,
        _tr('yadreno_admin.process_yadreno_album_buffer.1'),
        reply_markup=None,
        force_new=True,
    )
    progress = _YadrenoProgressRenderer(
        thinking,
        topic_id=buffer.topic_id,
    )

    uploads: list[YadrenoAdminUpload] = []
    overflow_count = 0
    metadata_only = any(_is_metadata_only_media(msg) for msg in buffer.messages)

    try:
        notes, overflow_count = await _download_yadreno_turn_uploads(buffer.messages, uploads)
        prompt += notes

        if uploads:
            final = await run_dialog_with_uploads(
                buffer.user_id,
                buffer.api_key,
                prompt,
                uploads,
                topic_id=buffer.topic_id,
                **progress.turn_options(buffer.user_id),
                overflow_count=overflow_count,
            )
        elif metadata_only:
            final = await run_dialog(
                buffer.user_id,
                buffer.api_key,
                prompt,
                topic_id=buffer.topic_id,
                **progress.turn_options(buffer.user_id),
            )
        else:
            raise YadrenoAdminError(
                _tr('yadreno_admin.process_yadreno_album_buffer.2'),
                user_message=_tr('yadreno_admin.process_yadreno_album_buffer.3'),
            )

        if await _rerender_bound_yaa_page_if_changed(
            progress,
            buffer.user_id,
            bound_page,
            bound_page_before,
            buffer.topic_id,
        ):
            await _deliver_after_page_refresh(progress.final_target, final, buffer.topic_id)
            return
        await _deliver_final_response(
            progress.final_target, final, buffer.topic_id,
        )
    except YadrenoAdminRequestStopped:
        return
    except YadrenoAdminError as e:
        await safe_edit_or_send(
            progress.final_target,
            format_yadreno_admin_error(e),
            reply_markup=_yadreno_request_error_keyboard(
                buffer.user_id,
                buffer.topic_id,
                e,
            ),
        )


def _extract_yaa_task_html(message: Message, command: CommandObject) -> str:
    """Extracts the command argument, preserving Telegram HTML and custom emoji."""
    formatted_message = get_message_text_for_storage(message, "html")
    command_text = f"{command.prefix}{command.command}"
    if command.mention:
        command_text += f"@{command.mention}"

    if formatted_message.startswith(command_text):
        return formatted_message[len(command_text):].strip()
    return (command.args or "").strip()


async def _reset_yaa_chat(message, state, api_key, topic_id, pending_input=None) -> bool:
    """Use the existing reset/busy contract before entering the common /yaa flow."""
    previous_binding = get_yaa_page_binding(message.from_user.id, topic_id)
    try:
        result = await start_new_chat(message.from_user.id, api_key, topic_id=topic_id)
    except YadrenoAdminError as error:
        await render_yaa_input_error(
            message, state, pending_input, error,
            _yadreno_request_error_keyboard(message.from_user.id, topic_id, error), force_new=True,
        )
        return False
    if result.status != 'ok':
        rendered = await safe_edit_or_send(
            pending_input.prompt_message if pending_input else message,
            escape_html(result.response_text),
            reply_markup=yadreno_admin_agent_kb(topic_id, cancel_button_text=result.cancel_button_text),
            force_new=pending_input is None,
        )
        if pending_input is not None:
            pending_input.prompt_message = rendered
        return False
    if topic_id == YADRENO_ADMIN_YAA_TOPIC_ID and get_yaa_page_binding(message.from_user.id, topic_id) is previous_binding:
        clear_yaa_page_binding(message.from_user.id, topic_id)
    return True


async def _handle_broadcast_yaa(
    message: Message,
    state: FSMContext,
    *,
    api_key: str,
    task_html: str,
    pending_input: PendingYaaInput | None = None,
    messages: list[Message] | None = None,
    new_chat_started: bool = False,
) -> None:
    """Open a fresh topic-1003 editor session from the broadcast screen."""
    from bot.services.broadcast_editor import (
        ensure_broadcast_editor_stage,
        stage_local_broadcast_photo,
    )

    await asyncio.to_thread(ensure_broadcast_editor_stage, message.from_user.id)
    if message.photo:
        staged_photo = await asyncio.to_thread(
            stage_local_broadcast_photo,
            message.from_user.id,
            message.photo[-1].file_id,
        )
        if staged_photo.get("status") != "ok":
            await safe_edit_or_send(
                message,
                _tr('yadreno_admin.handle_broadcast_yaa.1'),
                reply_markup=broadcast_editor_kb(),
                force_new=True,
            )
            return
    if not (new_chat_started or pending_input and pending_input.new_chat_started):
        if not await _reset_yaa_chat(message, state, api_key, YADRENO_ADMIN_BROADCAST_TOPIC_ID, pending_input):
            return
    admission = {}
    if pending_input is None:
        await _activate_yadreno_chat_lane(state, YADRENO_ADMIN_BROADCAST_TOPIC_ID)
    else:
        admission["accepted_callback"] = partial(accept_yaa_input, state, pending_input)
    prompt = task_html
    status_message = await safe_edit_or_send(
        pending_input.prompt_message if pending_input else message,
        _tr('yadreno_admin.handle_broadcast_yaa.2'),
        reply_markup=None,
        force_new=pending_input is None,
    )
    if pending_input:
        pending_input.prompt_message = status_message
    progress = _YadrenoProgressRenderer(
        status_message,
        topic_id=YADRENO_ADMIN_BROADCAST_TOPIC_ID,
    )
    try:
        await message.delete()
    except TelegramBadRequest:
        pass
    uploads: list[YadrenoAdminUpload] = []
    try:
        notes, overflow_count = await _download_yadreno_turn_uploads(messages or [message], uploads)
        prompt += notes
        if uploads:
            final = await run_dialog_with_uploads(
                message.from_user.id,
                api_key,
                prompt,
                uploads,
                topic_id=YADRENO_ADMIN_BROADCAST_TOPIC_ID,
                **progress.turn_options(message.from_user.id),
                overflow_count=overflow_count,
                **admission,
            )
        else:
            final = await run_dialog(
                message.from_user.id,
                api_key,
                prompt,
                topic_id=YADRENO_ADMIN_BROADCAST_TOPIC_ID,
                **progress.turn_options(message.from_user.id),
                **admission,
            )
    except YadrenoAdminRequestStopped:
        return
    except YadrenoAdminError as error:
        await render_yaa_input_error(
            progress.final_target, state, pending_input, error,
            (
                _yadreno_request_error_keyboard(
                    message.from_user.id,
                    YADRENO_ADMIN_BROADCAST_TOPIC_ID,
                    error,
                )
                if error.kind == "configuration"
                else broadcast_editor_kb()
            ),
        )
        return
    await _deliver_final_response(
        progress.final_target,
        final,
        YADRENO_ADMIN_BROADCAST_TOPIC_ID,
        suffix=(
            _tr('yadreno_admin.handle_broadcast_yaa.3')
        ),
        rich_suffix=(
            _tr('yadreno_admin.handle_broadcast_yaa.4')
        ),
    )


@router.message(Command("yaa", "yaan"))
async def handle_yaa_command(message: Message, command: CommandObject, state: FSMContext):
    """Administrator context command from a user page."""
    if not is_admin(message.from_user.id):
        return

    get_state = getattr(state, "get_state", None)
    current_state = await get_state() if callable(get_state) else None
    pending = await get_pending_yaa_input(state)
    is_broadcast_surface = (
        current_state == AdminStates.broadcast_menu.state
        or (pending is not None and pending.topic_id == YADRENO_ADMIN_BROADCAST_TOPIC_ID)
    )
    task_html = _extract_yaa_task_html(message, command)
    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await safe_edit_or_send(
            message,
            _missing_key_text(),
            reply_markup=yadreno_admin_no_key_kb(),
            force_new=True,
        )
        return

    page_context = None if is_broadcast_surface else (
        pending.page_context if pending else get_page_context(message.from_user.id)
    )
    if not is_broadcast_surface and not page_context:
        await safe_edit_or_send(
            message,
            _tr('yadreno_admin.handle_yaa_command.1'),
            force_new=True,
        )
        return

    topic_id = YADRENO_ADMIN_BROADCAST_TOPIC_ID if is_broadcast_surface else YADRENO_ADMIN_YAA_TOPIC_ID
    new_chat_started = command.command == 'yaan'
    if new_chat_started:
        if not await _reset_yaa_chat(message, state, api_key, topic_id, pending):
            return
        if pending is not None:
            pending.new_chat_started = True

    has_attachment = any(getattr(message, name, None) for name in (
        "photo", "document", "video", "animation", "voice", "audio",
    ))
    if not task_html and not has_attachment:
        topic_id = YADRENO_ADMIN_BROADCAST_TOPIC_ID if is_broadcast_surface else YADRENO_ADMIN_YAA_TOPIC_ID
        try:
            normalize_yadreno_admin_api_key(api_key)
        except ValueError:
            error = YadrenoAdminError("Invalid api_key format", kind="configuration")
            await safe_edit_or_send(
                message, format_yadreno_admin_error(error),
                reply_markup=_yadreno_request_error_keyboard(message.from_user.id, topic_id, error),
                force_new=True,
            )
            return
        # Copy render inputs without publishing a binding or creating a backup.
        if page_context is not None:
            page_context = make_yaa_page_binding(page_context, backup_path="").page_context()
        invitation = PendingYaaInput(
            topic_id, page_context, pending.return_state if pending else current_state,
            new_chat_started=new_chat_started or bool(pending and pending.new_chat_started),
        )
        invitation.prompt_message = await safe_edit_or_send(
            pending.prompt_message if pending else message,
            (
                _tr('yadreno_admin.handle_yaa_command.2')
                if is_broadcast_surface else
                _tr('yadreno_admin.handle_yaa_command.3')
            ) + _tr('yadreno_admin.handle_yaa_command.4'),
            reply_markup=yadreno_admin_input_kb(),
            force_new=pending is None,
        )
        await state.update_data(**{PENDING_YAA_INPUT_KEY: invitation})
        await state.set_state(AdminStates.yadreno_waiting_task)
        return

    if pending is not None:
        await _submit_pending_yaa_input(message, state, pending, api_key, task_html)
    elif is_broadcast_surface:
        await _handle_broadcast_yaa(
            message,
            state,
            api_key=api_key,
            task_html=task_html,
            **({'new_chat_started': True} if new_chat_started else {}),
        )
    else:
        await _submit_page_yaa(message, state, api_key, task_html, page_context)


async def _submit_page_yaa(
    message: Message, state: FSMContext, api_key: str, task_html: str, page_context: PageContext,
    *, pending_input: PendingYaaInput | None = None, messages: list[Message] | None = None,
) -> None:
    """Submit a contextual task using the page selected at entry."""
    try:
        backup_path = await asyncio.to_thread(create_bot_database_backup)
    except Exception as e:
        await safe_edit_or_send(
            message,
            _tr('yadreno_admin.submit_page_yaa.1', p0=f'{escape_html(str(e))}'),
            force_new=True,
        )
        return

    before = _serialize_for_compare(_get_yaa_editable_state(page_context.page_key))
    attachment = _extract_yaa_attachment_data(message)
    binding = make_yaa_page_binding(
        page_context,
        backup_path=backup_path,
        attachment=attachment,
    )
    admission = {}
    if pending_input is None:
        await _activate_yadreno_chat_lane(state, YADRENO_ADMIN_YAA_TOPIC_ID)
    else:
        admission["accepted_callback"] = partial(accept_yaa_input, state, pending_input)
    status_message = await safe_edit_or_send(
        pending_input.prompt_message if pending_input else message,
        _tr('yadreno_admin.handle_yadreno_chat_message.1'),
        reply_markup=None,
        force_new=pending_input is None,
    )
    if pending_input:
        pending_input.prompt_message = status_message
    progress = _YadrenoProgressRenderer(
        status_message,
        topic_id=YADRENO_ADMIN_YAA_TOPIC_ID,
    )
    try:
        await message.delete()
    except Exception:
        pass

    uploads: list[YadrenoAdminUpload] = []
    try:
        notes, overflow_count = await _download_yadreno_turn_uploads(messages or [message], uploads)
        task_html += notes
        if uploads:
            final = await run_dialog_with_uploads(
                message.from_user.id,
                api_key,
                task_html,
                uploads,
                topic_id=YADRENO_ADMIN_YAA_TOPIC_ID,
                **progress.turn_options(message.from_user.id),
                page_binding=binding,
                overflow_count=overflow_count,
                **admission,
            )
        else:
            final = await run_dialog(
                message.from_user.id,
                api_key,
                task_html,
                topic_id=YADRENO_ADMIN_YAA_TOPIC_ID,
                **progress.turn_options(message.from_user.id),
                page_binding=binding,
                **admission,
            )
    except YadrenoAdminRequestStopped:
        return
    except YadrenoAdminError as e:
        await render_yaa_input_error(
            progress.final_target, state, pending_input, e,
            _yadreno_request_error_keyboard(message.from_user.id, YADRENO_ADMIN_YAA_TOPIC_ID, e),
        )
        return

    if await _rerender_bound_yaa_page_if_changed(
        progress,
        message.from_user.id,
        binding,
        before,
        YADRENO_ADMIN_YAA_TOPIC_ID,
    ):
        await _deliver_after_page_refresh(progress.final_target, final, YADRENO_ADMIN_YAA_TOPIC_ID)
        return

    await _deliver_final_response(
        progress.final_target,
        final,
        YADRENO_ADMIN_YAA_TOPIC_ID,
        suffix=(
            _tr('yadreno_admin.submit_page_yaa.2')
        ),
        rich_suffix=(
            _tr('yadreno_admin.submit_page_yaa.3')
        ),
    )


async def _submit_pending_yaa_input(
    message: Message, state: FSMContext, pending: PendingYaaInput,
    api_key: str, task: str, *, messages: list[Message] | None = None,
) -> None:
    """Use the normal contextual entry after a locally collected first task."""
    pending.submissions += 1
    try:
        if pending.topic_id == YADRENO_ADMIN_BROADCAST_TOPIC_ID:
            await _handle_broadcast_yaa(
                message, state, api_key=api_key, task_html=task,
                pending_input=pending, messages=messages,
            )
        else:
            await _submit_page_yaa(
                message, state, api_key, task, pending.page_context,
                pending_input=pending, messages=messages,
            )
    finally:
        pending.submissions -= 1


@router.callback_query(F.data == "admin_yadreno_input_exit")
async def exit_yaa_input(callback: CallbackQuery, state: FSMContext) -> None:
    """Close only an unsent invitation; never cancel or reset a Hub request."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return
    pending = await get_pending_yaa_input(state)
    if pending is None:
        await callback.answer(_tr('yadreno_admin.exit_yaa_input.1'))
        return
    if pending.submissions:
        await callback.answer(_tr('yadreno_admin.exit_yaa_input.2'))
        return
    await close_yaa_input(state, pending)
    await safe_edit_or_send(callback.message, _tr('yadreno_admin.exit_yaa_input.3'))
    await callback.answer()


@router.message(Command("cancel"), AdminStates.yadreno_waiting_task)
async def cancel_yaa_input(message: Message, state: FSMContext) -> None:
    """Keep /cancel local until the first request has been submitted."""
    if not is_admin(message.from_user.id):
        return
    pending = await get_pending_yaa_input(state)
    if pending is not None and not pending.submissions:
        await close_yaa_input(state, pending)
        await safe_edit_or_send(pending.prompt_message, _tr('yadreno_admin.exit_yaa_input.3'))


@router.message(AdminStates.yadreno_waiting_task, F.text, ~F.text.startswith('/'), flags={"yadreno_text": True})
@router.message(AdminStates.yadreno_waiting_task, F.photo | F.document | F.video | F.animation | F.voice | F.audio)
async def handle_yaa_input(message: Message, state: FSMContext, batch_text: str | None = None) -> None:
    """Accept text or media against the surface selected by the empty /yaa."""
    if not is_admin(message.from_user.id):
        return
    pending = await get_pending_yaa_input(state)
    if pending is None:
        return
    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await safe_edit_or_send(
            message, _missing_key_text(), reply_markup=yadreno_admin_no_key_kb(), force_new=True,
        )
        return
    if getattr(message, "media_group_id", None):
        await _handle_yadreno_chat_album_item(
            message, pending.topic_id, api_key, pending_input=pending, state=state,
        )
        return
    task = batch_text or get_message_text_for_storage(message, "html").strip()
    if not task and getattr(message, "text", None):
        await handle_yaa_unsupported_input(message, state)
        return
    if not task and _is_metadata_only_media(message):
        await render_yaa_input_error(
            message, state, pending,
            YadrenoAdminError(
                "Metadata-only media requires a task",
                user_message=_tr('yadreno_admin.handle_yaa_input.1'),
            ),
            yadreno_admin_input_kb(),
        )
        return
    await _submit_pending_yaa_input(message, state, pending, api_key, task)


@router.message(AdminStates.yadreno_waiting_task, ~F.text)
async def handle_yaa_unsupported_input(message: Message, state: FSMContext) -> None:
    """Unsupported Telegram content leaves the invitation available."""
    if not is_admin(message.from_user.id):
        return
    pending = await get_pending_yaa_input(state)
    if pending is not None:
        pending.prompt_message = await safe_edit_or_send(
            pending.prompt_message,
            _tr('yadreno_admin.handle_yaa_unsupported_input.1'),
            reply_markup=yadreno_admin_input_kb(),
        )


@router.message(AdminStates.yadreno_chat, F.photo | F.document | F.video | F.animation | F.voice | F.audio)
async def handle_yadreno_chat_attachment(message: Message, state: FSMContext):
    """Send supported Telegram media to the current agent lane."""
    if not is_admin(message.from_user.id):
        return

    topic_id = await _current_yadreno_chat_topic_id(state)
    bound_page, bound_page_before = _capture_bound_yaa_page_state(
        message.from_user.id,
        topic_id,
    )
    if topic_id == YADRENO_ADMIN_BROADCAST_TOPIC_ID and message.photo:
        from bot.services.broadcast_editor import stage_local_broadcast_photo

        staged_photo = await asyncio.to_thread(
            stage_local_broadcast_photo,
            message.from_user.id,
            message.photo[-1].file_id,
        )
        if staged_photo.get("status") != "ok":
            await safe_edit_or_send(
                message,
                _tr('yadreno_admin.handle_yadreno_chat_attachment.1'),
                reply_markup=broadcast_editor_kb(),
                force_new=True,
            )
            return
    api_key = get_yadreno_admin_api_key()
    if not api_key:
        await safe_edit_or_send(
            message,
            _missing_key_text(topic_id),
            reply_markup=yadreno_admin_no_key_kb(),
            force_new=True,
        )
        return

    if message.media_group_id:
        await _handle_yadreno_chat_album_item(message, topic_id, api_key)
        return

    raw_prompt = _message_prompt_text(message, topic_id)
    metadata_only = _is_metadata_only_media(message)
    attachment_context = _extract_chat_attachment_context(message)
    if metadata_only and not raw_prompt:
        await safe_edit_or_send(
            message,
            _tr('yadreno_admin.handle_yadreno_chat_attachment.2'),
            reply_markup=yadreno_admin_chat_kb(topic_id),
            force_new=True,
        )
        return

    prompt = raw_prompt
    if not prompt and message_audio_kind(message) is None:
        if topic_id == YADRENO_ADMIN_BROADCAST_TOPIC_ID and message.photo:
            prompt = (
                _tr('yadreno_admin.handle_yadreno_chat_attachment.3')
            )
        else:
            prompt = (
                _tr('yadreno_admin.handle_yadreno_chat_attachment.4')
                if message.photo
                else _tr('yadreno_admin.handle_yadreno_chat_attachment.5')
            )
    prompt = f"{prompt}{attachment_context}"
    status_text = (
        _tr('yadreno_admin.handle_yadreno_chat_attachment.6')
        if metadata_only
        else _tr('yadreno_admin.handle_yadreno_chat_attachment.7')
    )

    thinking = await safe_edit_or_send(
        message,
        f"🤖 <b>Yadreno Admin</b>\n\n{status_text}",
        reply_markup=None,
        force_new=True,
    )
    progress = _YadrenoProgressRenderer(
        thinking,
        topic_id=topic_id,
    )

    uploads: list[YadrenoAdminUpload] = []
    try:
        uploads = await _download_yadreno_upload(message)
        if uploads:
            final = await run_dialog_with_uploads(
                message.from_user.id,
                api_key,
                prompt,
                uploads,
                topic_id=topic_id,
                **progress.turn_options(message.from_user.id),
            )
        elif metadata_only:
            final = await run_dialog(
                message.from_user.id,
                api_key,
                prompt,
                topic_id=topic_id,
                **progress.turn_options(message.from_user.id),
            )
        else:
            raise YadrenoAdminError(
                _tr('yadreno_admin.handle_yadreno_chat_attachment.8'),
                user_message=_tr('yadreno_admin.handle_yadreno_chat_attachment.9'),
            )
        if await _rerender_bound_yaa_page_if_changed(
            progress,
            message.from_user.id,
            bound_page,
            bound_page_before,
            topic_id,
        ):
            await _deliver_after_page_refresh(progress.final_target, final, topic_id)
            return
        await _deliver_final_response(progress.final_target, final, topic_id)
    except YadrenoAdminRequestStopped:
        return
    except YadrenoAdminError as e:
        await safe_edit_or_send(
            progress.final_target,
            format_yadreno_admin_error(e),
            reply_markup=_yadreno_request_error_keyboard(
                message.from_user.id,
                topic_id,
                e,
            ),
        )
