
from localization import text as _tr
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from typing import List, Dict, Any, Optional

from .admin_misc import back_button, home_button, cancel_button
from bot.services.admin_user_filters import (
    USER_FILTER_LABELS, available_user_filters, visible_user_filters,
)
from bot.utils.inbounds import format_inbound_label

USERS_FILTERS = USER_FILTER_LABELS

def users_menu_kb(stats: Dict[str, int]) -> InlineKeyboardMarkup:
    """
    Main menu of the users section.
    
    Args:
        stats: User statistics by filters
    """
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.1', p0=f"{stats.get('total', 0)}"), callback_data='admin_users_list'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.2'), callback_data='admin_users_select'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.6'), callback_data='admin_client_create'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.3'), callback_data='admin_sync_db_to_panel'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.4'), callback_data='admin_sync_panel_to_db'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.users_menu_kb.5'), callback_data='admin_sync_deleted_menu'))
    builder.row(back_button('admin_panel'), home_button())
    return builder.as_markup()


def manual_sync_preview_kb(direction: str, token: str) -> InlineKeyboardMarkup:
    """Confirmation keyboard for a previously calculated manual sync preview."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('admin_users.manual_sync_preview_kb.1'),
        callback_data=f'admin_sync_apply:{direction}:{token}',
    ))
    builder.row(InlineKeyboardButton(
        text=_tr('system.extension_setting_cancel_kb.1'),
        callback_data=f'admin_sync_cancel:{token}',
    ))
    builder.row(back_button('admin_users'), home_button())
    return builder.as_markup()


def _user_list_button_text(user: Dict[str, Any]) -> str:
    """Builds a compact user label for the admin user list."""
    username = str(user.get('username') or '').strip()
    telegram_id = user.get('telegram_id')
    identifier = f'@{username}' if username else f'ID: {telegram_id}'
    if telegram_id is None:
        identifier = _tr('admin_users.user_list_button_text.1', p0=f"{user['id']}")
    name_parts = [
        ' '.join(str(user.get(field) or '').split())
        for field in ('first_name', 'last_name')
    ]
    display_name = ' '.join(part for part in name_parts if part)
    text = f'{identifier} = {display_name}' if display_name else identifier
    if len(text) <= 64:
        return text
    return f'{text[:63].rstrip()}…'


def users_list_kb(users: List[Dict[str, Any]], page: int, total_pages: int, current_filter: object='all', *, web_enabled: bool=False) -> InlineKeyboardMarkup:
    """
    User list keyboard with pagination and filters.
    
    Args:
        users: List of users on the current page
        page: Current page number (starting from 0)
        total_pages: Total number of pages
        current_filter: Selected conditions, or a legacy single filter
        web_enabled: Whether to display Telegram and website login filters
    """
    builder = InlineKeyboardBuilder()
    if page == 0:
        selected = visible_user_filters(current_filter, web_enabled)
        filter_buttons = [
            InlineKeyboardButton(
                text=f"{'🟢' if key in selected else '⚪'} {USERS_FILTERS[key]}",
                callback_data=f'admin_users_filter:{key}',
            )
            for key in available_user_filters(web_enabled)
        ]
        for index in range(0, len(filter_buttons), 2):
            builder.row(*filter_buttons[index:index + 2])
    else:
        builder.row(InlineKeyboardButton(
            text=_tr('admin_users.users_list_kb.1'), callback_data='admin_users_reset_filters',
        ))
    for user in users:
        telegram_id = user.get('telegram_id')
        text = _user_list_button_text(user)
        destination = (f'admin_user_view:{telegram_id}' if telegram_id is not None
                       else f"admin_account_view:{user['id']}")
        builder.row(InlineKeyboardButton(text=text, callback_data=destination))
    if total_pages > 1:
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text='◀️', callback_data=f'admin_users_page:{page - 1}'))
        nav_buttons.append(InlineKeyboardButton(text=f'{page + 1}/{total_pages}', callback_data='noop'))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text='▶️', callback_data=f'admin_users_page:{page + 1}'))
        builder.row(*nav_buttons)
    builder.row(back_button('admin_users'), home_button())
    return builder.as_markup()

def account_read_kb(user_id: int, vpn_keys: List[Dict[str, Any]], is_banned=False, balance_cents=0, referral_coefficient=1.0) -> InlineKeyboardMarkup:
    """Use internal identity for accounts without a Telegram recipient."""
    return user_view_kb('account_' + str(user_id), vpn_keys, is_banned, balance_cents, referral_coefficient)


def user_view_kb(telegram_id: int, vpn_keys: List[Dict[str, Any]], is_banned: bool, balance_cents: int=0, referral_coefficient: float=1.0) -> InlineKeyboardMarkup:
    """
    User view keyboard.
    
    Args:
        telegram_id: Telegram user ID
        vpn_keys: List of user's VPN keys
        is_banned: Whether the user is banned
        balance_cents: Balance in current base-currency minor units
        referral_coefficient: Referral coefficient
    """
    builder = InlineKeyboardBuilder()
    for key in vpn_keys:
        key_id = key['id']
        key_name = key.get('custom_name') or _tr('users_keys.show_key_view.2', p0=f'{key_id}')
        expires_at = key.get('expires_at')
        if expires_at:
            status = '🔑'
        else:
            status = '🔑'
        builder.row(InlineKeyboardButton(text=f'{status} {key_name}', callback_data=f'admin_key_view:{key_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.user_view_kb.1'), callback_data=f'admin_user_add_key:{telegram_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.user_view_kb.2'), callback_data=f'admin_support_start:{telegram_id}'))
    from bot.services.money import format_money_minor
    from database.requests import get_base_currency

    balance_text = format_money_minor(balance_cents, get_base_currency())
    builder.row(InlineKeyboardButton(text=_tr('admin_users.user_view_kb.3', p0=f'{balance_text}'), callback_data=f'admin_user_balance:{telegram_id}'), InlineKeyboardButton(text=_tr('admin_users.user_view_kb.4'), callback_data=f'admin_user_balance_add:{telegram_id}'), InlineKeyboardButton(text=_tr('admin_users.user_view_kb.5'), callback_data=f'admin_user_balance_deduct:{telegram_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.user_view_kb.6', p0=f'{referral_coefficient}'), callback_data=f'admin_user_coefficient:{telegram_id}'))
    if is_banned:
        ban_text = _tr('admin_users.user_view_kb.7')
    else:
        ban_text = _tr('admin_users.user_view_kb.8')
    builder.row(InlineKeyboardButton(text=ban_text, callback_data=f'admin_user_toggle_ban:{telegram_id}'))
    builder.row(back_button('admin_users_list'), home_button())
    return builder.as_markup()

def user_ban_confirm_kb(telegram_id: int, is_banned: bool) -> InlineKeyboardMarkup:
    """
    Ban/unban confirmation keyboard.
    
    Args:
        telegram_id: Telegram user ID
        is_banned: Current status (True = banned)
    """
    builder = InlineKeyboardBuilder()
    if is_banned:
        confirm_text = _tr('admin_users.user_ban_confirm_kb.1')
    else:
        confirm_text = _tr('admin_users.user_ban_confirm_kb.2')
    builder.row(InlineKeyboardButton(text=confirm_text, callback_data=f'admin_user_ban_confirm:{telegram_id}'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data=f'admin_user_view:{telegram_id}'))
    return builder.as_markup()

def key_view_kb(
    key_id: int,
    user_telegram_id: int,
    *,
    show_subscription: bool = False,
) -> InlineKeyboardMarkup:
    """
    VPN key management keyboard.
    
    Args:
        key_id: Key ID
        user_telegram_id: Telegram owner ID (for return)
        show_subscription: Whether the current key can display its subscription
    """
    builder = InlineKeyboardBuilder()
    if show_subscription:
        builder.row(InlineKeyboardButton(
            text=_tr('admin_users.key_view_kb.1'),
            callback_data=f'admin_key_show:{key_id}',
        ))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_view_kb.2'), callback_data=f'admin_key_extend:{key_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_view_kb.3'), callback_data=f'admin_key_reset_traffic:{key_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_view_kb.4'), callback_data=f'admin_key_change_plan:{key_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_view_kb.5'), callback_data=f'admin_key_delete_ask:{key_id}'))
    builder.row(back_button(f'admin_user_view:{user_telegram_id}'), home_button())
    return builder.as_markup()


def key_delivery_admin_kb(key_id: int) -> InlineKeyboardMarkup:
    """Return from subscription delivery to its administrator key card."""
    builder = InlineKeyboardBuilder()
    builder.row(
        back_button(f'admin_key_view:{key_id}'),
        InlineKeyboardButton(text=_tr('system.extension_settings_kb.8'), callback_data='admin_panel'),
    )
    return builder.as_markup()


def key_plan_select_kb(
    key_id: int,
    tariffs: List[Dict[str, Any]],
    custom_tariff_id: int | List[Dict[str, Any]],
) -> InlineKeyboardMarkup:
    """Tariff choices for a full administrator key reissue."""
    builder = InlineKeyboardBuilder()
    for tariff in tariffs:
        hidden_suffix = _tr('admin_users.key_plan_select_kb.1') if not tariff.get('is_active') else ''
        builder.row(InlineKeyboardButton(
            text=f"📋 {tariff['name']}{hidden_suffix}",
            callback_data=f"admin_key_plan_select:{key_id}:{tariff['id']}",
        ))
    customs = custom_tariff_id if isinstance(custom_tariff_id, list) else [{'id': custom_tariff_id}]
    for custom in customs:
        builder.row(InlineKeyboardButton(
            text=_tr('admin_users.key_plan_select_kb.2') + (f" · {custom['name']}" if len(customs) > 1 else ''),
            callback_data=f"admin_key_plan_select:{key_id}:{custom['id']}",
        ))
    builder.row(back_button(f'admin_key_view:{key_id}'), home_button())
    return builder.as_markup()


def key_plan_confirm_kb(key_id: int, tariff_id: int) -> InlineKeyboardMarkup:
    """Confirmation for a full key plan reissue."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('admin_users.key_plan_confirm_kb.1'),
        callback_data=f'admin_key_plan_apply:{key_id}:{tariff_id}',
    ))
    builder.row(InlineKeyboardButton(
        text=_tr('system.extension_settings_kb.7'),
        callback_data=f'admin_key_change_plan:{key_id}',
    ))
    builder.row(home_button())
    return builder.as_markup()


def key_plan_custom_confirm_kb(key_id: int) -> InlineKeyboardMarkup:
    """Confirmation for an administrator-defined custom plan."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('admin_users.key_plan_confirm_kb.1'),
        callback_data='admin_key_plan_custom_apply',
    ))
    builder.row(InlineKeyboardButton(
        text=_tr('system.extension_settings_kb.7'),
        callback_data=f'admin_key_change_plan:{key_id}',
    ))
    builder.row(home_button())
    return builder.as_markup()


def add_key_group_kb(groups: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """Group selection for a custom administrator key."""
    builder = InlineKeyboardBuilder()
    for group in groups:
        builder.row(InlineKeyboardButton(
            text=f"📂 {group['name']}",
            callback_data=f"admin_add_key_group:{group['id']}",
        ))
    builder.row(InlineKeyboardButton(
        text=_tr('system.extension_setting_cancel_kb.1'),
        callback_data='admin_user_add_key_cancel',
    ))
    return builder.as_markup()

def add_key_server_kb(servers: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """
    Server selection keyboard for a new key.
    
    Args:
        servers: List of active servers
    """
    builder = InlineKeyboardBuilder()
    for server in servers:
        builder.row(InlineKeyboardButton(text=f"🖥️ {server['name']}", callback_data=f"admin_add_key_server:{server['id']}"))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_user_add_key_cancel'))
    return builder.as_markup()

def add_key_step_kb(step: int) -> InlineKeyboardMarkup:
    """
    Keyboard for steps to add a key (traffic, days).
    
    Args:
        step: Current step
    """
    builder = InlineKeyboardBuilder()
    buttons = []
    if step > 1:
        buttons.append(InlineKeyboardButton(text=_tr('system.extension_settings_kb.7'), callback_data='admin_add_key_back'))
    buttons.append(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_user_add_key_cancel'))
    builder.row(*buttons)
    return builder.as_markup()

def add_key_confirm_kb() -> InlineKeyboardMarkup:
    """Keyboard confirmation for key creation."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.add_key_confirm_kb.1'), callback_data='admin_add_key_confirm'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_settings_kb.7'), callback_data='admin_add_key_back'), InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_user_add_key_cancel'))
    return builder.as_markup()


def client_create_server_kb(servers: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """Server selection for a standalone panel client."""
    builder = InlineKeyboardBuilder()
    for server in servers:
        builder.row(InlineKeyboardButton(
            text=f"🖥️ {server['name']}",
            callback_data=f"admin_client_server:{server['id']}",
        ))
    builder.row(InlineKeyboardButton(
        text=_tr('system.extension_setting_cancel_kb.1'),
        callback_data='admin_client_create_cancel',
    ))
    return builder.as_markup()


def client_create_days_kb() -> InlineKeyboardMarkup:
    """Validity step: unlimited button, back and cancel."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('client_create.days_unlimited.1'),
        callback_data='admin_client_days_unlimited',
    ))
    builder.row(
        back_button('admin_client_back:email'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_traffic_kb() -> InlineKeyboardMarkup:
    """Traffic step: unlimited button, back and cancel."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('client_create.traffic_unlimited.1'),
        callback_data='admin_client_traffic_unlimited',
    ))
    builder.row(
        back_button('admin_client_back:days'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_email_kb() -> InlineKeyboardMarkup:
    """Email step: back to server selection and cancel."""
    builder = InlineKeyboardBuilder()
    builder.row(
        back_button('admin_client_back:server'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_devices_kb() -> InlineKeyboardMarkup:
    """Device limit step: unlimited button, back and cancel."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('client_create.devices_unlimited.1'),
        callback_data='admin_client_devices_unlimited',
    ))
    builder.row(
        back_button('admin_client_back:traffic'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_inbounds_kb(
    descriptors: List[Dict[str, Any]],
    selected_ids: List[int],
) -> InlineKeyboardMarkup:
    """Toggle available inbounds before creating the client."""
    selected = {int(value) for value in selected_ids}
    builder = InlineKeyboardBuilder()
    for item in descriptors:
        inbound_id = int(item['id'])
        mark = '✅' if inbound_id in selected else '⬜'
        label = format_inbound_label(item, max_length=40)
        builder.row(InlineKeyboardButton(
            text=f"{mark} {label}",
            callback_data=f"admin_client_inbound:{inbound_id}",
        ))
    builder.row(
        InlineKeyboardButton(
            text=_tr('client_create.inbounds_all.1'),
            callback_data='admin_client_inbounds_all',
        ),
        InlineKeyboardButton(
            text=_tr('client_create.inbounds_none.1'),
            callback_data='admin_client_inbounds_none',
        ),
    )
    builder.row(InlineKeyboardButton(
        text=_tr('client_create.inbounds_done.1'),
        callback_data='admin_client_inbounds_done',
    ))
    builder.row(
        back_button('admin_client_back:devices'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_confirm_kb() -> InlineKeyboardMarkup:
    """Confirmation of standalone panel client creation."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=_tr('client_create.confirm.1'),
        callback_data='admin_client_confirm',
    ))
    builder.row(
        back_button('admin_client_back:inbounds'),
        InlineKeyboardButton(
            text=_tr('system.extension_setting_cancel_kb.1'),
            callback_data='admin_client_create_cancel',
        ),
    )
    return builder.as_markup()


def client_create_result_kb() -> InlineKeyboardMarkup:
    """Return from the created client result to the users menu."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=_tr('client_create.result_kb.1'),
            callback_data='admin_users',
        ),
        home_button(),
    )
    return builder.as_markup()

def users_input_cancel_kb() -> InlineKeyboardMarkup:
    """Cancel keyboard."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_users'))
    return builder.as_markup()

def key_action_cancel_kb(key_id: int, user_telegram_id: int) -> InlineKeyboardMarkup:
    """Undo keypad with key."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data=f'admin_key_view:{key_id}'))
    return builder.as_markup()


def key_action_back_kb(key_id: int) -> InlineKeyboardMarkup:
    """Back navigation for a one-value key action."""
    builder = InlineKeyboardBuilder()
    builder.row(back_button(f'admin_key_view:{key_id}'))
    return builder.as_markup()


def key_delete_confirm_kb(key_id: int, user_telegram_id: int) -> InlineKeyboardMarkup:
    """Keypad to confirm key deletion."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_delete_confirm_kb.1'), callback_data=f'admin_key_delete_confirm:{key_id}'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_delete_confirm_kb.2'), callback_data=f'admin_key_view:{key_id}'))
    return builder.as_markup()

def sync_deleted_menu_kb() -> InlineKeyboardMarkup:
    """Submenu for synchronizing remote keys."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_deleted_menu_kb.1'), callback_data='admin_sync_deleted_panel_ask'))
    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_deleted_menu_kb.2'), callback_data='admin_sync_deleted_db_ask'))
    builder.row(back_button('admin_users'), home_button())
    return builder.as_markup()

def sync_deleted_panel_confirm_kb() -> InlineKeyboardMarkup:
    """Panel clear confirmation keypad."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_deleted_panel_confirm_kb.1'), callback_data='admin_sync_deleted_panel_confirm'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()

def sync_deleted_db_confirm_kb() -> InlineKeyboardMarkup:
    """Keyboard confirmation to start scanning the database."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_deleted_db_confirm_kb.1'), callback_data='admin_sync_deleted_db_confirm'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()

def sync_deleted_db_report_kb(report: Dict[str, Any]) -> InlineKeyboardMarkup:
    """Database scan report keyboard - a button for each category of problematic keys."""
    builder = InlineKeyboardBuilder()

    # Category 1: Serverless keys
    if report.get('null_total', 0) > 0:
        builder.row(InlineKeyboardButton(
            text=_tr('admin_users.sync_deleted_db_report_kb.1', p0=f"{report['null_total']}"),
            callback_data='admin_sync_db_orphans_ask'
        ))

    # Category 2: remote servers
    for sid, count in report.get('deleted_srv_keys', {}).items():
        builder.row(InlineKeyboardButton(
            text=_tr('admin_users.sync_deleted_db_report_kb.2', p0=f'{sid}', p1=f'{count}'),
            callback_data=f'admin_sync_db_gone_ask:{sid}'
        ))

    # Categories 3-5: by server
    for r in report.get('server_results', []):
        if r['status'] == 'reachable' and r.get('missing_count', 0) > 0:
            builder.row(InlineKeyboardButton(
                text=_tr('admin_users.sync_deleted_db_report_kb.3', p0=f"{r['name']}", p1=f"{r['missing_count']}"),
                callback_data=f'admin_sync_db_missing_ask:{r["server_id"]}'
            ))
        elif r['status'] == 'unreachable':
            active_mark = "" if r['is_active'] else " ⏸️"
            builder.row(InlineKeyboardButton(
                text=_tr('admin_users.sync_deleted_db_report_kb.4', p0=f"{r['name']}", p1=f'{active_mark}', p2=f"{r['total_keys']}"),
                callback_data=f'admin_sync_db_unreach_ask:{r["server_id"]}'
            ))

    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_deleted_db_report_kb.5'), callback_data='admin_sync_deleted_db_confirm'))
    builder.row(back_button('admin_sync_deleted_menu'), home_button())
    return builder.as_markup()

def sync_db_orphans_confirm_kb() -> InlineKeyboardMarkup:
    """Keyboard confirmation for deleting keys without a server."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_delete_confirm_kb.1'), callback_data='admin_sync_db_orphans_confirm'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()

def sync_db_gone_confirm_kb(server_id: int) -> InlineKeyboardMarkup:
    """Keyboard for confirming the deletion of remote server keys."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_delete_confirm_kb.1'), callback_data=f'admin_sync_db_gone_confirm:{server_id}'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()

def sync_db_missing_confirm_kb(server_id: int) -> InlineKeyboardMarkup:
    """Keyboard to confirm deletion of keys missing from the panel."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.key_delete_confirm_kb.1'), callback_data=f'admin_sync_db_missing_confirm:{server_id}'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()

def sync_db_unreach_confirm_kb(server_id: int) -> InlineKeyboardMarkup:
    """Confirmation keyboard for deleting unavailable server keys."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=_tr('admin_users.sync_db_unreach_confirm_kb.1'), callback_data=f'admin_sync_db_unreach_confirm:{server_id}'))
    builder.row(InlineKeyboardButton(text=_tr('system.extension_setting_cancel_kb.1'), callback_data='admin_sync_deleted_menu'))
    return builder.as_markup()
