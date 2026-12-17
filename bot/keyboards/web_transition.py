"""Shared actions for startup, daily and manual blocked-update notices."""
import logging

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from bot.utils.telegram_links import build_telegram_link
from localization import text as _tr

logger = logging.getLogger(__name__)


def _action(key, action, identifier):
    return [InlineKeyboardButton(text=_tr('transition.' + key), callback_data=f'site:{action}:{identifier}')]


def confirm_standard(live):
    return InlineKeyboardMarkup(inline_keyboard=[
        _action('confirm', 'reset', live),
        [InlineKeyboardButton(text=_tr('transition.cancel'), callback_data='dismiss_msg')],
    ])


def transition_keyboard(existing=None):
    from bot.services.web_transition import controls
    from database.requests import get_yadreno_admin_api_key
    from bot.utils.update_block import web_transition_required
    if not web_transition_required():
        return existing
    try:
        info = controls(get_yadreno_admin_api_key())
    except Exception:
        logger.exception('Could not inspect the migration candidate')
        return existing
    if not info:
        return existing
    live, started, checked = info
    rows = []
    if not started:
        rows.append(_action('start', 'start', live))
    if checked:
        from web_api.settings import get_web_settings
        try:
            settings = get_web_settings()
            if settings.enabled and settings.public_origin:
                rows.append([InlineKeyboardButton(text=_tr('transition.preview'),
                    web_app=WebAppInfo(url=settings.public_origin.rstrip('/') + '/?migration=' + checked))])
        except ValueError:
            logger.warning('No public origin for migration preview')
        rows.append(_action('publish', 'publish', checked))
    if started:
        rows.append([InlineKeyboardButton(text=_tr('transition.refine'), callback_data='admin_yadreno_customization')])
    rows.extend([
        [InlineKeyboardButton(text=_tr('transition.contact'), url=build_telegram_link('plushkinva'))],
        _action('standard', 'ask', live),
    ])
    if existing:
        rows.extend(existing.inline_keyboard)
    return InlineKeyboardMarkup(inline_keyboard=rows)
