"""
Main router of the admin panel.

Processes login to the admin panel and the main menu.
"""

from localization import text as _tr
import asyncio
import logging
from aiogram import Router, F
from aiogram.types import CallbackQuery, ReplyKeyboardRemove
from aiogram.fsm.context import FSMContext

from bot.services.admin_monitoring import (
    build_admin_summary_text,
    AdminMonitoringRead,
)
from bot.states.admin_states import AdminStates
from bot.keyboards.admin import admin_main_menu_kb, author_support_kb, marketing_menu_kb
from bot.utils.admin import is_admin
from bot.utils.telegram_links import build_telegram_link
from bot.utils.web_app_buttons import supports_web_app
from bot.utils.text import safe_edit_or_send
from bot.utils.admin_monitoring_view import monitoring_turn, show_monitoring_screen

logger = logging.getLogger(__name__)

router = Router()


# ============================================================================
# ADMINISTRATOR CHECK
# ============================================================================




# ============================================================================
# ADMIN MAIN MENU
# ============================================================================

from aiogram.exceptions import TelegramBadRequest

@router.callback_query(F.data == "admin_panel")
async def show_admin_panel(callback: CallbackQuery, state: FSMContext):
    """Shows the main menu of the admin panel."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    from bot.keyboards.admin_yadreno import legacy_report_exit
    if legacy_report_exit(getattr(callback.message, "reply_markup", None)):
        from bot.handlers.user.start import show_home_from_button
        await show_home_from_button(callback, state, force_new=True)
        return
    turn = await monitoring_turn(state)
    await callback.answer()
    # Complete the keyboard-removal message before showing the menu. Only the
    # Telegram calls hold the delivery lock; the one-second pause does not.
    try:
        async with turn.delivery_lock:
            if not turn.current():
                return
            temp_msg = await callback.message.answer("⏳", reply_markup=ReplyKeyboardRemove())
        await asyncio.sleep(1.0)
        async with turn.delivery_lock:
            await temp_msg.delete()
    except Exception:
        logger.warning('Не удалось очистить обычную клавиатуру перед админкой', exc_info=True)

    if not turn.current():
        return
    await state.set_state(AdminStates.admin_menu)
    from bot.services.page_context import clear_page_context
    clear_page_context(callback.from_user.id)
    try:
        await show_monitoring_screen(
            callback.message, turn, AdminMonitoringRead(),
            lambda snapshot: (build_admin_summary_text(snapshot), admin_main_menu_kb()),
            deliver=safe_edit_or_send,
        )
    except TelegramBadRequest as e:
        if "is not modified" not in str(e):
            logger.error(f"Ошибка при обновлении меню: {e}")


# ============================================================================
# MARKETING SECTION
# ============================================================================

@router.callback_query(F.data == "admin_marketing")
async def show_marketing_menu(callback: CallbackQuery, state: FSMContext):
    """Shows a menu of marketing tools."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return

    await state.set_state(AdminStates.admin_menu)

    text = (
        _tr('main.show_marketing_menu.1')
    )

    await safe_edit_or_send(
        callback.message,
        text,
        reply_markup=marketing_menu_kb(
            private=supports_web_app(callback.message),
            bot_username=getattr(callback.bot, 'my_username', None),
        )
    )
    await callback.answer()


@router.callback_query(F.data == "admin_placeholder")
async def admin_placeholder(callback: CallbackQuery):
    """A placeholder for a temporarily empty button in the main menu."""
    if not is_admin(callback.from_user.id):
        await callback.answer()
        return

    await callback.answer(_tr('main.admin_placeholder.1'))


# ============================================================================
# SUPPORT SECTION
# ============================================================================

@router.callback_query(F.data == "admin_author_support")
async def show_author_support(callback: CallbackQuery):
    """Shows the author support screen."""
    if not is_admin(callback.from_user.id):
        await callback.answer(_tr('broadcast.show_broadcast_menu.1'), show_alert=True)
        return
        
    await callback.answer()

    developer_link = build_telegram_link('plushkin_blog')
    seller_link = build_telegram_link('Ya_SellerBot', 'item-40')
    
    text = (
        _tr('main.show_author_support.1', p0=f'{developer_link}', p1=f'{seller_link}')
    )
    
    try:
        await safe_edit_or_send(
            callback.message, 
            text,
            reply_markup=author_support_kb()
        )
    except TelegramBadRequest as e:
        if "is not modified" not in str(e):
            logger.error(f"Ошибка при показе поддержки автора: {e}")

# ============================================================================
# READDRESSING TO SUBROOUTERS
# ============================================================================

# The Users section is implemented in users.py
# The “Bot Settings” section is implemented in system.py

