"""Keyboards of the Yadreno Admin section."""
from __future__ import annotations

from typing import TYPE_CHECKING

from localization import text as _tr

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.utils.telegram_links import build_telegram_link

from .admin_misc import back_button, home_button


if TYPE_CHECKING:
    from bot.services.yadreno_admin import YadrenoAdminFinal


class YadrenoResume(CallbackData, prefix="yaa_resume"):
    topic_id: int
    request_id: int


def legacy_report_exit(markup: InlineKeyboardMarkup | None) -> bool:
    """Identify the released report row that used admin_panel as its exit."""
    for row in getattr(markup, "inline_keyboard", ()):
        actions = {button.callback_data or "" for button in row}
        if "admin_panel" in actions and any(a.split(":")[0] == "admin_yadreno_nudge" for a in actions):
            return True
    return False


def yadreno_admin_final_kb(topic_id: int, final: YadrenoAdminFinal | None) -> InlineKeyboardMarkup:
    from bot.services.yadreno_admin import YADRENO_ADMIN_BROADCAST_TOPIC_ID
    from .admin_broadcast import broadcast_editor_kb

    if topic_id == YADRENO_ADMIN_BROADCAST_TOPIC_ID:
        keyboard = broadcast_editor_kb(from_report=final is not None)
    else:
        keyboard = yadreno_admin_agent_kb(topic_id, active_request=False,
                                          viewer_url=final.viewer_url if final else None, from_report=final is not None)
    if final and final.show_resume and final.request_id:
        keyboard.inline_keyboard.insert(0, [InlineKeyboardButton(
            text=_tr("yadreno_admin.resume"), callback_data=YadrenoResume(
                topic_id=topic_id, request_id=final.request_id).pack(),
        )])
    return keyboard


def original_image_keyboard(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=_tr("yadreno_admin.download_original"), url=url)]])


def yadreno_admin_no_key_kb() -> InlineKeyboardMarkup:
    """Screen keyboard where api_key has not yet been set."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=_tr('admin_yadreno.yadreno_admin_no_key_kb.1'),
            callback_data='admin_yadreno_set_key',
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=_tr('admin_yadreno.yadreno_admin_no_key_kb.2'),
            url=build_telegram_link('YadrenoAdmin_Bot'),
        )
    )
    builder.row(back_button('admin_panel'), home_button())
    return builder.as_markup()


def yadreno_admin_chat_kb(
    topic_id: int = 0,
    *,
    show_api_key_action: bool = True,
) -> InlineKeyboardMarkup:
    """Agent chat input keyboard."""
    builder = InlineKeyboardBuilder()
    primary_buttons = [
        InlineKeyboardButton(
            text=_tr('admin_yadreno.yadreno_admin_chat_kb.1'),
            callback_data=f'admin_yadreno_new_chat:{int(topic_id)}',
        )
    ]
    if show_api_key_action:
        primary_buttons.append(
            InlineKeyboardButton(
                text=_tr('admin_yadreno.yadreno_admin_chat_kb.2'),
                callback_data='admin_yadreno_set_key',
            )
        )
    builder.row(*primary_buttons)
    builder.row(back_button('admin_panel'), home_button())
    return builder.as_markup()


def yadreno_admin_agent_kb(
    topic_id: int = 0,
    *,
    active_request: bool = True,
    viewer_url: str | None = None,
    cancel_button_text: str | None = None,
    from_report: bool = False,
) -> InlineKeyboardMarkup:
    """Build controls for an active request or a completed agent response."""
    builder = InlineKeyboardBuilder()
    if viewer_url:
        builder.row(
            InlineKeyboardButton(
                text=_tr('admin_yadreno.yadreno_admin_agent_kb.1'),
                url=viewer_url,
            )
        )

    buttons: list[InlineKeyboardButton] = []
    if active_request and cancel_button_text:
        buttons.append(InlineKeyboardButton(
            text=cancel_button_text,
            callback_data=f'admin_yadreno_cancel:{int(topic_id)}',
        ))
    elif not active_request:
        buttons.append(InlineKeyboardButton(
            text=_tr('admin_broadcast.broadcast_editor_kb.4'),
            callback_data='yaa_report_exit' if from_report else 'admin_panel',
        ))
    builder.row(
        *buttons,
        InlineKeyboardButton(
            text=_tr('admin_yadreno.yadreno_admin_agent_kb.2'),
            callback_data=f'admin_yadreno_nudge:{int(topic_id)}',
        ),
    )
    return builder.as_markup()


def yadreno_admin_request_error_kb(
    topic_id: int = 0,
    *,
    active_request: bool,
    cancel_button_text: str | None = None,
    configuration_error: bool = False,
    show_api_key_action: bool = True,
) -> InlineKeyboardMarkup:
    """Show task controls only when the rejected turn has an active request."""
    if configuration_error:
        return yadreno_admin_chat_kb(topic_id)
    if active_request:
        return yadreno_admin_agent_kb(topic_id, cancel_button_text=cancel_button_text)
    return yadreno_admin_chat_kb(
        topic_id,
        show_api_key_action=show_api_key_action,
    )


def yadreno_admin_cancel_key_kb() -> InlineKeyboardMarkup:
    """Keyboard to cancel input api_key."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_yadreno',
        )
    )
    return builder.as_markup()


def yadreno_admin_input_kb(task_controls: InlineKeyboardMarkup | None = None) -> InlineKeyboardMarkup:
    """Local navigation before a contextual task has been sent to the Hub."""
    builder = InlineKeyboardBuilder()
    if task_controls:
        builder.attach(InlineKeyboardBuilder.from_markup(task_controls))
    builder.row(back_button('admin_yadreno_input_exit'), home_button())
    return builder.as_markup()
