"""Administrator cards for the two independent Cardlink shops."""
from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from localization import text as _tr

from bot.keyboards.admin import back_and_home_kb, cardlink_management_kb
from bot.states.admin_states import AdminStates
from bot.utils.admin import is_admin
from bot.utils.admin_dialog import render_admin_dialog, render_admin_dialog_from_input
from bot.utils.telegram_links import build_telegram_link
from bot.utils.text import escape_html, get_message_text_for_storage
from core.payment_provider_specs import CARDLINK_PROFILES
from database.requests import get_cardlink_credentials, get_setting, is_cardlink_enabled, set_setting

router = Router()
_FIELDS = {
    'shop_id': (AdminStates.cardlink_setup_shop_id, 4,
                'payments.cardlink_edit_shop_id.1', 'payments.cardlink_setup_shop_id_handler.1'),
    'api_token': (AdminStates.cardlink_setup_api_token, 8,
                  'payments.cardlink_edit_api_token.1', 'payments.wata_setup_token_handler.1'),
}


def _masked(value, minimum_length):
    if not value:
        return _tr('cryptobot.masked_token.1')
    if len(value) < minimum_length:
        return _tr('cryptobot.masked_token.2')
    return _tr('cryptobot.masked_token.3', p0=escape_html(value[:4]), p1=escape_html(value[-4:]))


async def _show_card(message, state, pid, *, from_input=False, result=''):
    shop, token = get_cardlink_credentials(pid)
    enabled = is_cardlink_enabled(pid)
    origin = (get_setting('web_public_origin', '') or '').rstrip('/')
    returns = [escape_html(origin + '/orders/ORDER_ID')]
    if pid == 'cardlink':
        try:
            username = (await message.bot.me()).username
        except Exception:
            username = 'your_bot'
        returns.insert(0, escape_html(build_telegram_link(username, 'pay_cardlink_ORDER_ID')))
        if not origin:
            returns.pop()
    text = _tr('payments.show_cardlink_management_menu.1', provider=CARDLINK_PROFILES[pid],
               p0='\n'.join(returns), p1='🟢' if enabled else '⚪',
               p2=_tr('coupons.render_purchase_settings.1' if enabled else 'coupons.render_purchase_settings.2'),
               p3=_masked(shop, 8), p4=_masked(token, 12))
    if result:
        text += '\n\n' + result
    render = render_admin_dialog_from_input if from_input else render_admin_dialog
    await render(message, state, text, reply_markup=cardlink_management_kb(enabled, pid))
    await state.set_state(AdminStates.payments_menu)


@router.callback_query(F.data.in_({f'admin_payments_{pid}' for pid in CARDLINK_PROFILES}))
async def show_cardlink(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await _show_card(callback.message, state, callback.data.removeprefix('admin_payments_'))
    await callback.answer()


@router.callback_query(F.data.regexp(r'^admin_(cardlink|cardlink_web)_mgmt_(set:[01]|toggle|edit_shop_id|edit_api_token)$'))
async def manage_cardlink(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    pid, action = callback.data.removeprefix('admin_').split('_mgmt_', 1)
    if action.startswith('edit_'):
        field = action.removeprefix('edit_')
        step, _, prompt, _ = _FIELDS[field]
        await state.update_data(cardlink_profile=pid, cardlink_field=field)
        await state.set_state(step)
        await render_admin_dialog(callback.message, state, _tr(prompt, provider=CARDLINK_PROFILES[pid]),
                                  reply_markup=back_and_home_kb(f'admin_payments_{pid}'))
        await callback.answer()
        return
    enabled = not is_cardlink_enabled(pid) if action == 'toggle' else action == 'set:1'
    if enabled and not all((value or '').strip() for value in get_cardlink_credentials(pid)):
        await callback.answer(_tr('payments.set_cardlink_enabled.2'), show_alert=True)
        return
    set_setting(f'{pid}_enabled', '1' if enabled else '0')
    await _show_card(callback.message, state, pid)
    await callback.answer()


@router.message(StateFilter(AdminStates.cardlink_setup_shop_id, AdminStates.cardlink_setup_api_token))
async def save_cardlink_field(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    pid, field = data.get('cardlink_profile'), data.get('cardlink_field')
    if pid not in CARDLINK_PROFILES or field not in _FIELDS:
        return
    value = get_message_text_for_storage(message, 'plain').strip()
    _, minimum, prompt, error = _FIELDS[field]
    if len(value) < minimum:
        text = _tr(error) + '\n\n' + _tr(prompt, provider=CARDLINK_PROFILES[pid])
        await render_admin_dialog_from_input(message, state, text, reply_markup=back_and_home_kb(f'admin_payments_{pid}'))
        return
    key = f'{pid}_{field}'
    changed = value != get_setting(key, '')
    if changed:
        set_setting(key, value)
    await _show_card(message, state, pid, from_input=True, result=_tr('gateway.saved' if changed else 'gateway.unchanged'))
