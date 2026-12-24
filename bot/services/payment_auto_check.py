"""Bounded background polling and completion for API payment providers."""
from __future__ import annotations

from localization import text as _tr

import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from database.requests import (
    cancel_pending_order,
    get_due_payment_auto_checks,
    get_payment_auto_check,
    get_payment_provider_order,
    get_payment_check_status,
    record_payment_provider_check,
    get_retryable_confirmed_payment_intents,
    record_payment_auto_check_attempt,
    record_payment_completion_attempt,
    update_payment_auto_check,
)

logger = logging.getLogger(__name__)

AUTO_CHECK_OFFSETS_SECONDS = (120, 300, 600, 1200, 1800)
AUTO_CHECK_MAX_ATTEMPTS = len(AUTO_CHECK_OFFSETS_SECONDS)
AUTO_CHECK_MAX_AGE_SECONDS = AUTO_CHECK_OFFSETS_SECONDS[-1]
AUTO_CHECK_BATCH_LIMIT = 10
AUTO_CHECK_CONCURRENCY = 3
COMPLETION_RETRY_DELAYS_SECONDS = (60, 120)
COMPLETION_MAX_ATTEMPTS = 3

async def auto_check_payment_orders(
    *,
    bot: Any,
    limit: int = AUTO_CHECK_BATCH_LIMIT,
    concurrency: int = AUTO_CHECK_CONCURRENCY,
) -> dict[str, int]:
    """Checks one bounded batch with a hard concurrency cap."""
    rows = get_due_payment_auto_checks(limit=min(max(1, int(limit)), AUTO_CHECK_BATCH_LIMIT))
    summary = {
        'queued': len(rows),
        'checked': 0,
        'pending': 0,
        'completed': 0,
        'canceled': 0,
        'exhausted': 0,
        'errors': 0,
    }
    semaphore = asyncio.Semaphore(min(max(1, int(concurrency)), AUTO_CHECK_CONCURRENCY))

    async def _run(row: Mapping[str, Any]) -> None:
        async with semaphore:
            if row.get('state') == 'active':
                summary['checked'] += 1
            outcome = await _process_due_row(bot, row)
            summary[outcome] = summary.get(outcome, 0) + 1

    await asyncio.gather(*(_run(row) for row in rows))
    return summary


async def retry_confirmed_payment_intents(
    *,
    bot: Any,
    limit: int = AUTO_CHECK_BATCH_LIMIT,
    concurrency: int = AUTO_CHECK_CONCURRENCY,
) -> dict[str, int]:
    """Retries settled v1 intents that are not owned by an active polling row."""
    from database.requests import expire_unprepared_payment_offers
    expire_unprepared_payment_offers()
    rows = get_retryable_confirmed_payment_intents(
        limit=min(max(1, int(limit)), AUTO_CHECK_BATCH_LIMIT), exclude_issuance=True
    )
    summary = {'queued': 0, 'completed': 0, 'pending': 0, 'errors': 0}
    semaphore = asyncio.Semaphore(min(max(1, int(concurrency)), AUTO_CHECK_CONCURRENCY))

    async def _run(row: Mapping[str, Any]) -> None:
        order_id = str(row.get('order_id') or '')
        queue_row = get_payment_auto_check(order_id)
        if queue_row and str(queue_row.get('state') or '') in {'active', 'provider_succeeded'}:
            return
        summary['queued'] += 1
        async with semaphore:
            try:
                from bot.services.payment_completion import complete_confirmed_payment

                result = await complete_confirmed_payment(
                    order_id,
                    bot=bot,
                    background=True,
                    notify_user=True,
                )
                if result.ok:
                    summary['completed'] += 1
                elif str(row.get('fulfillment_status') or '') == 'processing':
                    summary['pending'] += 1
                else:
                    summary['errors'] += 1
            except Exception as error:
                summary['errors'] += 1
                logger.warning(
                    'Confirmed payment intent retry failed provider=%s order=%s error=%s',
                    row.get('provider_id'),
                    order_id,
                    error,
                )

    await asyncio.gather(*(_run(row) for row in rows))
    return summary


async def _process_due_row(bot: Any, row: Mapping[str, Any]) -> str:
    order_id = str(row.get('order_id') or '')
    if not order_id:
        return 'errors'
    current = get_payment_auto_check(order_id)
    if current:
        row = {**row, **current}
        if current['state'] not in {'active', 'provider_succeeded'}:
            return current['state'] if current['state'] in {'completed', 'canceled', 'exhausted'} else 'errors'
    known = get_payment_check_status(order_id)
    if known == 'succeeded':
        record_payment_provider_check(order_id, 'succeeded')
        update_payment_auto_check(order_id, state='provider_succeeded', next_delay_seconds=0, expected_state='active')
        return await _complete_confirmed_queue_row(bot, get_payment_auto_check(order_id) or row)
    if known == 'canceled':
        cancel_pending_order(order_id)
        update_payment_auto_check(order_id, state='canceled', expected_state='active')
        return 'canceled'
    if row.get('state') == 'provider_succeeded':
        return await _complete_confirmed_queue_row(bot, row)

    is_wata = row.get('provider_id') == 'wata'
    if is_wata:
        if not _wata_within_window(row):
            update_payment_auto_check(order_id, state='exhausted', expected_state='active')
            return 'exhausted'

    minimum_interval = _custom_minimum_interval(row)
    if (
        int(row.get('check_attempts') or 0) == 0
        and minimum_interval is not None
        and minimum_interval > AUTO_CHECK_MAX_AGE_SECONDS
    ):
        logger.warning(
            "Автопроверка custom payment отключена общим лимитом: "
            "provider=%s order=%s interval=%ss max_age=%ss",
            row.get('provider_id'),
            order_id,
            minimum_interval,
            AUTO_CHECK_MAX_AGE_SECONDS,
        )
        update_payment_auto_check(
            order_id,
            state='exhausted',
            expected_state='active',
        )
        return 'exhausted'

    attempt_no = int(row.get('check_attempts') or 0) + 1
    if not is_wata:
        record_payment_auto_check_attempt(order_id)
    try:
        status = await _check_provider_status(row)
    except Exception as error:
        if is_wata:
            from bot.services.wata import WataCheckDeferred

            if isinstance(error, WataCheckDeferred):
                delay = error.retry_after_seconds
                if _wata_within_window(row, delay):
                    update_payment_auto_check(order_id, state='active', next_delay_seconds=delay, expected_state='active')
                    return 'pending'
                update_payment_auto_check(order_id, state='exhausted', expected_state='active')
                return 'exhausted'
            record_payment_auto_check_attempt(order_id)
        logger.warning(
            "Автопроверка платежа не выполнена: provider=%s order=%s check=%s/%s error=%s",
            row.get('provider_id'),
            order_id,
            attempt_no,
            AUTO_CHECK_MAX_ATTEMPTS,
            error,
        )
        if attempt_no >= AUTO_CHECK_MAX_ATTEMPTS:
            update_payment_auto_check(
                order_id,
                state='exhausted',
                last_error=str(error)[:500],
                expected_state='active',
            )
            return 'exhausted'
        delay = _next_check_delay(row, attempt_no)
        if is_wata and delay is not None:
            delay = max(delay, getattr(error, 'retry_after_seconds', None) or 0)
            if not _wata_within_window(row, delay):
                delay = None
        if delay is None:
            update_payment_auto_check(
                order_id,
                state='exhausted',
                last_error=str(error)[:500],
                expected_state='active',
            )
            return 'exhausted'
        update_payment_auto_check(
            order_id,
            state='active',
            next_delay_seconds=delay,
            last_error=str(error)[:500],
            expected_state='active',
        )
        return 'errors'

    if is_wata:
        record_payment_auto_check_attempt(order_id)
    if status == 'succeeded':
        transitioned = update_payment_auto_check(
            order_id,
            state='provider_succeeded',
            next_delay_seconds=0,
            expected_state='active',
        )
        current = get_payment_auto_check(order_id) or dict(row)
        if not transitioned and str(current.get('state') or '') == 'completed':
            return 'completed'
        if str(current.get('state') or '') != 'provider_succeeded':
            return 'errors'
        return await _complete_confirmed_queue_row(bot, current)

    if status == 'canceled':
        cancel_pending_order(order_id)
        update_payment_auto_check(
            order_id,
            state='canceled',
            expected_state='active',
        )
        return 'canceled'

    if attempt_no >= AUTO_CHECK_MAX_ATTEMPTS:
        logger.warning(
            "Автопроверки платежа исчерпаны: provider=%s order=%s checks=%s",
            row.get('provider_id'),
            order_id,
            attempt_no,
        )
        update_payment_auto_check(
            order_id,
            state='exhausted',
            expected_state='active',
        )
        return 'exhausted'

    delay = _next_check_delay(row, attempt_no)
    if delay is None:
        update_payment_auto_check(
            order_id,
            state='exhausted',
            expected_state='active',
        )
        return 'exhausted'
    update_payment_auto_check(
        order_id,
        state='active',
        next_delay_seconds=delay,
        expected_state='active',
    )
    return 'pending'


async def _check_provider_status(row: Mapping[str, Any]) -> str:
    order_id = str(row.get('order_id') or '')
    from bot.services.payment_intents import load_payment_intent
    from bot.services.payment_provider_adapters import check_provider_invoice

    intent = load_payment_intent(order_id)
    if intent is None:
        raise ValueError('Payment intent not found')
    return await check_provider_invoice(intent)


def _wata_within_window(row: Mapping[str, Any], delay: int = 0) -> bool:
    provider = get_payment_provider_order(str(row.get('order_id') or '')) or {}
    created = _parse_timestamp(provider.get('created_at') or row.get('started_at'))
    now = datetime.now(timezone.utc)
    # SQLite schedules delays from CURRENT_TIMESTAMP at whole-second precision.
    scheduled = now.replace(microsecond=0) if delay else now
    return bool(created and scheduled + timedelta(seconds=delay)
                <= created + timedelta(seconds=AUTO_CHECK_MAX_AGE_SECONDS))


def _next_check_delay(row: Mapping[str, Any], completed_attempts: int) -> int | None:
    if completed_attempts >= AUTO_CHECK_MAX_ATTEMPTS:
        return None
    started_at = _parse_timestamp(row.get('started_at'))
    now = datetime.now(timezone.utc)
    if started_at is None:
        base_delay = (
            AUTO_CHECK_OFFSETS_SECONDS[completed_attempts]
            - AUTO_CHECK_OFFSETS_SECONDS[completed_attempts - 1]
        )
    else:
        target = started_at + timedelta(
            seconds=AUTO_CHECK_OFFSETS_SECONDS[completed_attempts]
        )
        base_delay = max(0, math.ceil((target - now).total_seconds()))
    interval = _custom_minimum_interval(row)
    delay = max(base_delay, interval or 0)
    if started_at is not None:
        deadline = started_at + timedelta(seconds=AUTO_CHECK_MAX_AGE_SECONDS)
        scheduled = now.replace(microsecond=0) if row.get('provider_id') == 'wata' and delay else now
        if scheduled + timedelta(seconds=delay) > deadline:
            return None
    return delay


def _custom_minimum_interval(row: Mapping[str, Any]) -> int | None:
    payment_type = str(row.get('payment_type') or '')
    if not payment_type.startswith('ext_'):
        return None
    from bot.utils.payment_provider_registry import get_payment_provider

    try:
        provider = get_payment_provider(str(row.get('provider_id') or ''))
    except ValueError:
        return None
    if provider is None or not provider.auto_check_interval_seconds:
        return None
    return int(provider.auto_check_interval_seconds)


async def _complete_confirmed_queue_row(bot: Any, row: Mapping[str, Any]) -> str:
    order_id = str(row.get('order_id') or '')

    def queue_is_completed() -> bool:
        current = get_payment_auto_check(order_id)
        return bool(current and str(current.get('state') or '') == 'completed')

    completed_before = int(row.get('completion_attempts') or 0)
    if completed_before >= COMPLETION_MAX_ATTEMPTS:
        transitioned = update_payment_auto_check(
            order_id,
            state='completion_failed',
            expected_state='provider_succeeded',
        )
        if not transitioned and queue_is_completed():
            return 'completed'
        return 'errors'

    attempt_no = record_payment_completion_attempt(order_id)
    claimed_row = get_payment_auto_check(order_id)
    if claimed_row and str(claimed_row.get('state') or '') != 'provider_succeeded':
        return (
            'completed'
            if str(claimed_row.get('state') or '') == 'completed'
            else 'errors'
        )
    try:
        from bot.services.payment_completion import complete_confirmed_payment

        result = await complete_confirmed_payment(
            order_id,
            bot=bot,
            background=True,
            notify_user=True,
            show_primary_result=attempt_no == 1,
        )
        if not result.ok and queue_is_completed():
            return 'completed'
        if not result.ok:
            if not result.retryable:
                error = RuntimeError(str(result.text or 'payment_not_completed'))
                transitioned = update_payment_auto_check(
                    order_id,
                    state='completion_failed',
                    last_error=str(error)[:500],
                    expected_state='provider_succeeded',
                )
                if not transitioned and queue_is_completed():
                    return 'completed'
                logger.error(
                    "Неповторяемая ошибка завершения подтверждённого платежа: "
                    "provider=%s order=%s error=%s",
                    row.get('provider_id'),
                    order_id,
                    error,
                )
                if transitioned:
                    await _notify_admins_completion_failure(bot, row, error)
                return 'errors'
            raise RuntimeError(str(result.text or 'payment_not_completed'))
    except Exception as error:
        if attempt_no >= COMPLETION_MAX_ATTEMPTS:
            logger.error(
                "Не удалось завершить подтверждённый платёж: provider=%s order=%s attempts=%s error=%s",
                row.get('provider_id'),
                order_id,
                attempt_no,
                error,
                exc_info=True,
            )
            transitioned = update_payment_auto_check(
                order_id,
                state='completion_failed',
                last_error=str(error)[:500],
                expected_state='provider_succeeded',
            )
            if not transitioned and queue_is_completed():
                return 'completed'
            if transitioned:
                await _notify_admins_completion_failure(bot, row, error)
        else:
            delay = COMPLETION_RETRY_DELAYS_SECONDS[attempt_no - 1]
            logger.warning(
                "Повтор завершения подтверждённого платежа: provider=%s order=%s "
                "attempt=%s/%s retry_in=%ss error=%s",
                row.get('provider_id'),
                order_id,
                attempt_no,
                COMPLETION_MAX_ATTEMPTS,
                delay,
                error,
            )
            transitioned = update_payment_auto_check(
                order_id,
                state='provider_succeeded',
                next_delay_seconds=delay,
                last_error=str(error)[:500],
                expected_state='provider_succeeded',
            )
            if not transitioned and queue_is_completed():
                return 'completed'
        return 'errors'

    update_payment_auto_check(
        order_id,
        state='completed',
        expected_state='provider_succeeded',
    )
    return 'completed'


async def _notify_admins_completion_failure(
    bot: Any,
    row: Mapping[str, Any],
    error: Exception,
) -> None:
    from config import ADMIN_IDS
    from bot.utils.text import escape_html

    text = (
        _tr('payment_auto_check.notify_admins_completion_failure.1', p0=f"{escape_html(str(row.get('provider_id') or '-'))}", p1=f"{escape_html(str(row.get('order_id') or '-'))}", p2=f'{escape_html(str(error))}')
    )
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, parse_mode='HTML')
        except Exception as notify_error:
            logger.warning(
                "Не удалось уведомить администратора %s о сбое order=%s: %s",
                admin_id,
                row.get('order_id'),
                notify_error,
            )


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or '').strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace(' ', 'T'))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


async def run_payment_auto_check_scheduler(bot: Any) -> None:
    """Runs the bounded payment polling queue once per minute."""
    logger.info("Scheduler автопроверки API-платежей запущен")
    while True:
        try:
            summary = await auto_check_payment_orders(bot=bot)
            if summary['queued']:
                logger.info("Автопроверка API-платежей: %s", summary)
            retry_summary = await retry_confirmed_payment_intents(bot=bot)
            if retry_summary['queued']:
                logger.info('Confirmed Payment Intent retries: %s', retry_summary)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error("Ошибка scheduler автопроверки API-платежей: %s", error, exc_info=True)
        try:
            from bot.services.extension_completion import (
                process_due_extension_completions,
            )
            from database.requests import expire_semantic_action_contexts

            expired_contexts = expire_semantic_action_contexts()
            completion_summary = await process_due_extension_completions(bot=bot)
            if (
                completion_summary['queued']
                or completion_summary['promoted']
                or expired_contexts
            ):
                logger.info(
                    'Extension completion deliveries: %s expired_contexts=%s',
                    completion_summary,
                    expired_contexts,
                )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error(
                'Extension completion scheduler tick failed type=%s',
                type(error).__name__,
            )
        try:
            from bot.services.extension_events import process_due_extension_events

            event_summary = await process_due_extension_events(bot=bot)
            if event_summary['queued']:
                logger.info('Core event deliveries: %s', event_summary)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error('Core event scheduler tick failed type=%s', type(error).__name__)
        try:
            from bot.services.extension_tasks import process_due_extension_tasks

            task_summary = await process_due_extension_tasks(bot=bot)
            if task_summary['queued']:
                logger.info('Scheduled extension tasks: %s', task_summary)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error('Extension task scheduler tick failed type=%s', type(error).__name__)
        await asyncio.sleep(60)


__all__ = [
    'AUTO_CHECK_BATCH_LIMIT',
    'AUTO_CHECK_CONCURRENCY',
    'AUTO_CHECK_MAX_ATTEMPTS',
    'AUTO_CHECK_OFFSETS_SECONDS',
    'auto_check_payment_orders',
    'retry_confirmed_payment_intents',
    'run_payment_auto_check_scheduler',
]
