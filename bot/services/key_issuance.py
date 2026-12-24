"""Shared initial access recovery. The purchase and its entitlement stay independent."""
import asyncio
import logging
import time
import uuid
from dataclasses import replace

from bot.services.new_key_setup import (
    NewKeySetupStatus as Status, _has_complete_binding, _provision_resolved_new_key,
    provision_new_key, resolve_new_key_setup,
)
from bot.services.panel_sync_coordinator import regular_panel_operation
from bot.services.panels.base import PanelRequestError
from bot.services.user_locks import user_locks
from bot.utils.panel_email import generate_unique_panel_email
from core.context import AccountContext, get_account_context
from core.results import CoreError
from database import requests as db

logger = logging.getLogger(__name__)
WINDOW = 3600
INTERVAL = 300


def now():
    return int(time.time())


def _notice(kind, user):
    return dict(notice=kind, recipient=user.get('telegram_id'), notice_at=now() if kind else None)


def _closed(code):
    return {'state': 'failed', 'error': code}


def _candidate_email(row, user):
    return row['candidate_email'] or generate_unique_panel_email(
        user, stable_identity=f"payment-key:{row['order_id']}:{row['key_id']}")


def stop_issuance(key_id):
    db.save_key_issuance(key_id, state='stopped', next_at=None, notice_at=None,
                         finish=_closed('action_unavailable'))


def _expire(row, user):
    db.save_key_issuance(row['key_id'], state='manual_required', next_at=None,
                         finish=_closed('key_configuration_failed'), **_notice('failed', user))


def _failure(row, user, code):
    if row['state'] == 'manual_required':
        db.save_key_issuance(row['key_id'], next_at=None)
        return
    stamp = now()
    deadline = row['deadline'] or stamp + (row['remaining'] or WINDOW)
    changes = dict(started_at=row['started_at'] or stamp, remaining=None, last_error=code,
                   state='retrying', deadline=deadline, next_at=min(stamp + INTERVAL, deadline))
    if not row['started_at']:
        changes.update(_notice('retrying', user))
    if stamp >= deadline:
        changes.update(state='manual_required', next_at=None, finish=_closed('key_configuration_failed'),
                       **_notice('failed', user))
    db.save_key_issuance(row['key_id'], **changes)
    logger.warning('key_setup_retry order=%s key=%s server=%s attempt=%s reason=%s',
                   row['order_id'], row['key_id'], row['server_id'], row['attempts'], code)


def _ready(row, user, *, recovered=False):
    # Ordinary immediate output stays with the original caller. Only a restored
    # delivery needs a durable Telegram recipient.
    deliver = (row['started_at'] or recovered) and user.get('telegram_id')
    finish = {'state': 'completed', 'key_id': row['key_id']} if recovered else None
    db.save_key_issuance(row['key_id'], state='ready', next_at=None, candidate_email=None, finish=finish,
                         **_notice('ready' if deliver else None, user))


async def verify_server_change(row, server_id):
    """Never abandon a possibly created client after a lost response."""
    if not row['candidate_email'] or row['server_id'] == server_id:
        return
    from bot.services.vpn_api import get_client
    try:
        client = await get_client(row['server_id'])
        record = await client._get_client_record(row['candidate_email'], confirm_absence=True)
    except Exception:
        raise CoreError('server_unavailable') from None
    if record is not None:
        raise CoreError('server_unavailable')


async def configure_issuance(actor, key, setup, row):
    """Run inside the existing key.configure receipt and account lock."""
    user = db.get_user_by_id(actor.account_id)
    if not db.is_key_active(key) or user['is_banned']:
        stop_issuance(key['id'])
        raise CoreError('action_unavailable')
    if row['state'] == 'retrying' and now() >= row['deadline']:
        _expire(row, user)
        raise CoreError('key_configuration_failed')
    if setup.status is not Status.PROVISIONING:
        if setup.error_code in ('no_servers', 'server_unavailable') and row['state'] != 'manual_required':
            _unavailable(row, user, setup)
            raise CoreError('key_operation_pending', retryable=True)
        raise CoreError('server_unavailable')
    await verify_server_change(row, setup.server_id)
    email = _candidate_email(row, user)
    changes = dict(server_id=setup.server_id, candidate_email=email, attempts=row['attempts'] + 1)
    if row['state'] == 'awaiting_server':
        changes.update(state='pending', next_at=now() + 60)
        if row['remaining']:
            changes.update(deadline=now() + row['remaining'], remaining=None, state='retrying')
    # A crash during a manual attempt must not reopen an automatic window.
    db.save_key_issuance(key['id'], **changes)
    row.update(changes)
    try:
        await _provision_resolved_new_key(setup, candidate_email=email)
    except Exception as error:
        # A late reconciliation/hook failure can follow a committed binding.
        if not _has_complete_binding(db.get_vpn_key_by_id(key['id']) or {}):
            code = (error.kind.value if isinstance(error, PanelRequestError)
                    else 'timeout' if isinstance(error, TimeoutError)
                    else 'network' if isinstance(error, ConnectionError)
                    else 'provisioning_failed')
            _failure(row, user, code)
            raise CoreError('key_configuration_failed' if row['state'] == 'manual_required'
                            else 'key_operation_pending', retryable=row['state'] != 'manual_required') from None
    _ready(row, user)
    return {'key_id': key['id'], 'state': 'completed'}


def _unavailable(row, user, setup):
    row['attempts'] += 1
    row['server_id'] = row['server_id'] or setup.server_id
    db.save_key_issuance(row['key_id'], attempts=row['attempts'], server_id=row['server_id'])
    _failure(row, user, setup.error_code)


def _status(setup, row, *, deferred=False):
    stopped = row['state'] in ('manual_required', 'stopped')
    return replace(setup, status=Status.UNAVAILABLE if stopped else Status.RETRYABLE_FAILURE,
                   error_code=row['last_error'] or 'key_operation_pending', deferred=deferred,
                   notice=row['notice'] if row['notice_at'] is not None else None,
                   page_key='key_operation_failed' if stopped else 'key_setup_retrying')


@regular_panel_operation
async def advance_issuance(setup, *, expected_telegram_id, manual=False, worker=False):
    """Revalidate ownership, deadline and selected server after acquiring the lock."""
    from core.key_operations import mutate_key
    owner, key_id = setup.internal_user_id, setup.key_id
    async with user_locks[owner]:
        row = db.get_key_issuance(key_id, setup.order_id)
        key = db.get_vpn_key_by_id(key_id)
        user = db.get_user_by_id(owner)
        if not row or not user or not key or key['user_id'] != owner or (
                expected_telegram_id is not None and user.get('telegram_id') != expected_telegram_id):
            return replace(setup, status=Status.UNAVAILABLE, page_key='payment_order_unavailable')
        if db.has_silent_key_attachment(owner, key_id, setup.order_id):
            if _has_complete_binding(key):
                return replace(setup, status=Status.READY, key_data=key, already_configured=True, deferred=True)
            return replace(setup, status=Status.RETRYABLE_FAILURE, deferred=True, error_code='key_operation_pending')
        if _has_complete_binding(key):
            if row['state'] != 'ready':
                _ready(row, user, recovered=True)
            return replace(setup, status=Status.READY, already_configured=True, key_data=key,
                           server_id=key['server_id'], deferred=True)
        if not db.is_key_active(key) or user['is_banned']:
            stop_issuance(key_id)
            return replace(setup, status=Status.UNAVAILABLE, error_code='inactive', page_key='key_operation_unavailable')
        if row['state'] == 'retrying' and now() >= row['deadline']:
            _expire(row, user)
            row = db.get_key_issuance(key_id)
        if worker and row['state'] == 'manual_required' and row['next_at'] is not None:
            # A crash can leave a manual receipt open. Never replay that click.
            db.save_key_issuance(key_id, next_at=None, finish=_closed('key_configuration_failed'))
            return _status(setup, row, deferred=True)
        if ((not manual and not worker and row['state'] != 'pending')
                or (worker and (row['next_at'] is None or now() < row['next_at']))):
            if row['state'] == 'awaiting_server':
                return replace(setup, status=Status.AWAITING_SERVER, deferred=True)
            return _status(setup, row, deferred=True)
        receipt = db.get_pending_key_configuration(owner, key_id)
        if receipt and row['server_id'] and not row['candidate_email'] and not row['attempts']:
            # The pre-v140 receipt stores the server. Reconstruct the stable
            # candidate before accepting a different server on the first click.
            row['candidate_email'] = _candidate_email(row, user)
            db.save_key_issuance(key_id, candidate_email=row['candidate_email'])
        server = setup.server_id if manual else row['server_id'] or setup.server_id
        if receipt and not manual:
            server = receipt['request']['inputs']['server_id']
        current = await resolve_new_key_setup(setup.order_id, expected_telegram_id=expected_telegram_id,
                                              server_id=server)
        if current.key_id != key_id or current.internal_user_id != owner:
            return current
        if current.status is Status.AWAITING_SERVER:
            if row['state'] not in ('manual_required', 'stopped') and not (manual and row['server_id']):
                remaining = row['deadline'] - now() if row['deadline'] else row['remaining']
                if remaining is not None and remaining <= 0:
                    _expire(row, user)
                    return _status(current, db.get_key_issuance(key_id))
                prompt = worker and user.get('telegram_id')
                db.save_key_issuance(key_id, state='awaiting_server', remaining=remaining, deadline=None,
                                     next_at=None, **_notice('select' if prompt else None, user))
            return current
        if current.status is not Status.PROVISIONING:
            if current.error_code not in ('no_servers', 'server_unavailable'):
                return current
            _unavailable(row, user, current)
            return _status(current, db.get_key_issuance(key_id))
        if receipt and receipt['request']['inputs']['server_id'] != current.server_id:
            try:
                await verify_server_change(row, current.server_id)
            except CoreError:
                return _status(current, row)
            db.finish_module_operation(owner, receipt['id'], _closed('server_unavailable'))
            db.save_key_issuance(key_id, server_id=current.server_id)
            receipt = None
        account = get_account_context()
        if not account or account.account_id != owner:
            account = AccountContext(owner, user.get('telegram_id'), 'system')
        token = receipt['idempotency_key'] if receipt else 'setup:' + uuid.uuid4().hex
        try:
            await mutate_key(account, 'configure', {'key_id': key_id, 'server_id': current.server_id},
                             token, _policy_checked=True, _locked=True, _recovery=bool(receipt))
        except CoreError as error:
            logger.info('key_setup_pending order=%s code=%s', setup.order_id, error.code)
            updated = db.get_key_issuance(key_id)
            if updated and updated['state'] in ('pending', 'retrying') and updated['attempts'] == row['attempts']:
                _failure(updated, user, 'configuration_pending')
                updated = db.get_key_issuance(key_id)
            return _status(current, updated) if updated else replace(
                current, status=Status.UNAVAILABLE, page_key='key_operation_unavailable')
        updated = db.get_key_issuance(key_id)
        if worker and not updated['notice'] and user.get('telegram_id'):
            db.save_key_issuance(key_id, **_notice('ready', user))
            updated = db.get_key_issuance(key_id)
        return replace(current, status=Status.READY, key_data=db.get_vpn_key_by_id(key_id),
                       notice=updated['notice'])


async def recover_issuance(bot, *, limit=25):
    """Run from the minute worker only, separate from provider and traffic retries."""
    from bot.services.key_issuance_delivery import deliver_issuance_notice

    slots = asyncio.Semaphore(3)

    async def run(item, notices):
        async with slots:
            try:
                row = db.get_key_issuance(item['key_id'], item['order_id'])
                if not row:
                    return
                if notices:
                    await deliver_issuance_notice(bot, row['key_id'], row['notice'])
                    return
                setup = await resolve_new_key_setup(row['order_id'])
                if not setup.managed:
                    return
                await provision_new_key(setup, worker=True)
            except Exception as error:
                logger.warning('key_setup_worker key=%s type=%s', item['key_id'], type(error).__name__)

    for notices in (False, True):
        rows = db.due_key_issuance(now(), notices=notices, limit=limit)
        await asyncio.gather(*(run(item, notices) for item in rows))


async def run_key_issuance_scheduler(bot):
    """Keep panel timeouts independent of invoice polling and traffic sync."""
    while True:
        try:
            await recover_issuance(bot)
        except Exception as error:
            logger.error('Key issuance scheduler failed type=%s', type(error).__name__)
        await asyncio.sleep(60)
