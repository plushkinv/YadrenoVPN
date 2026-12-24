"""Telegram presentation for durable initial setup transitions."""
import logging

from bot.services.key_issuance import now
from bot.services.new_key_setup import NewKeySetupStatus
from database import requests as db

logger = logging.getLogger(__name__)


def dispatch_pending_notice(key_id, notice):
    from runtime.delivery import dispatch
    dispatch(lambda bot: deliver_issuance_notice(bot, key_id, notice))


async def _alert(bot, admin, row, user, key):
    from bot.keyboards.admin_users import issuance_profile_kb
    from bot.utils.text import escape_html
    from localization import text
    order = db.find_order_by_order_id(row['order_id'])
    server = db.get_server_by_id(row['server_id']) if row['server_id'] else None
    kind = text('issuance.trial' if order['purpose'] == 'trial' else 'issuance.purchase')
    owner = str(user.get('telegram_id') or f"#{user['id']}")
    if user.get('username'):
        owner += ' @' + user['username']
    body = text('issuance.failed', kind=kind, owner=escape_html(owner), key_id=key['id'],
                tariff=escape_html(key.get('tariff_name') or '—'),
                server=escape_html((server or {}).get('name') or str(row['server_id'] or '—')),
                count=row['attempts'], error=escape_html(row['last_error'] or '—'))
    return await bot.send_message(chat_id=admin, text=body, parse_mode='HTML',
                                  reply_markup=issuance_profile_kb(user))


async def _user_notice(bot, row, key, *, anchor, target, force_new):
    from bot.handlers.user.payments.keys_config import BackgroundKeyFlowTarget, run_new_key_setup_flow
    from bot.utils.background_page_delivery import send_background_page
    from bot.utils.key_pages import build_key_page_context
    from bot.utils.page_renderer import deliver_page_prepare_outcome, prepare_page_render, render_page

    recipient, notice = row['recipient'], row['notice']
    if notice in ('ready', 'select'):
        flow = BackgroundKeyFlowTarget(bot, recipient, message=anchor)
        result = await run_new_key_setup_flow(flow, row['order_id'], owner_telegram_id=recipient,
                                              _notice_delivery=notice)
        return result.status is (NewKeySetupStatus.READY if notice == 'ready' else NewKeySetupStatus.AWAITING_SERVER)
    page = 'key_setup_' + notice
    context = {**build_key_page_context(key), 'key_id': key['id'], 'order_id': row['order_id'],
               'telegram_id': recipient}
    if anchor is not None:
        if isinstance(target, BackgroundKeyFlowTarget):
            prepared = await prepare_page_render(bot, page, context=context)
            return (await deliver_page_prepare_outcome(anchor, prepared)).message
        return await render_page(anchor, page_key=page, context=context)
    if target is not None and not isinstance(target, BackgroundKeyFlowTarget):
        return await render_page(target, page_key=page, context=context, force_new=force_new)
    return await send_background_page(bot, telegram_id=recipient, page_key=page, context=context)


async def deliver_issuance_notice(bot, key_id, notice, *, anchor=None, target=None, force_new=False):
    """Claim once, acknowledge each recipient separately, and isolate transport failures."""
    if bot is None or not notice:
        return
    row = db.claim_issuance_notice(key_id, notice, now())
    if not row:
        return
    order = db.find_order_by_order_id(row['order_id'])
    user = db.get_user_by_id(order['user_id']) if order else None
    key = db.get_key_details_for_account(key_id, user['id']) if user else None
    if (not key or order['vpn_key_id'] != key_id or user['is_banned'] or not db.is_key_active(key)
            or bool(key.get('server_id')) != (notice == 'ready')
            or db.has_silent_key_attachment(user['id'], key_id, row['order_id'])):
        db.finish_issuance_notice(key_id, notice)
        return
    recipient = row['recipient']
    if recipient and recipient == user.get('telegram_id') and f'{notice}:{recipient}' not in row['notified']:
        try:
            sent = await _user_notice(bot, row, key, anchor=anchor, target=target, force_new=force_new)
        except Exception as error:
            logger.warning('key_setup_notice key=%s kind=%s type=%s', key_id, notice, type(error).__name__)
            sent = False
        db.record_issuance_notice(key_id, notice, recipient, 'sent' if sent else 'not_sent')
    if notice == 'failed':
        from config import ADMIN_IDS
        for admin in set(ADMIN_IDS):
            if f'admin:{admin}' in row['notified']:
                continue
            try:
                await _alert(bot, admin, row, user, key)
            except Exception as error:
                logger.warning('key_setup_alert key=%s type=%s', key_id, type(error).__name__)
                sent = False
            else:
                sent = True
            db.record_issuance_notice(key_id, notice, admin, 'sent' if sent else 'not_sent', role='admin')
    db.finish_issuance_notice(key_id, notice)
