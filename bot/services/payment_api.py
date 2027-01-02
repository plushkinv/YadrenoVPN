"""Shared timeout, retry and timing policy for payment provider API calls."""
from __future__ import annotations

import asyncio
import logging
import time
import math
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from collections.abc import Awaitable, Callable
from typing import TypeVar

import aiohttp

from database.requests import (
    PAYMENT_API_CONNECT_TIMEOUT_SECONDS,
    PAYMENT_API_TOTAL_TIMEOUT_SECONDS,
    get_payment_api_timeouts,
)

logger = logging.getLogger(__name__)

PAYMENT_API_MAX_ATTEMPTS = 3
PAYMENT_API_RETRY_DELAYS_SECONDS = (1, 2)

T = TypeVar('T')
_check_status_reader: ContextVar[Callable[[], str | None] | None] = ContextVar('payment_check_status_reader', default=None)
_before_cancel: ContextVar[bool] = ContextVar('payment_before_cancel', default=False)


class PaymentCheckResolved(Exception):
    """Stop a request/retry when another path has already resolved this check."""

    def __init__(self, status: str):
        self.status = status
        super().__init__(status)


@contextmanager
def payment_check_scope(read_status: Callable[[], str | None], *, before_cancel: bool = False):
    """Apply the caller's persisted-state rule at each transport attempt."""
    token = _check_status_reader.set(read_status)
    mode = _before_cancel.set(before_cancel)
    try:
        yield
    finally:
        _before_cancel.reset(mode)
        _check_status_reader.reset(token)


def checking_before_cancel() -> bool:
    """Navigation may observe settlement but must never initiate a charge."""
    return _before_cancel.get()


class PaymentCheckInconclusive(Exception):
    """Do not close the invoice while money may already be in transit."""


def pending_payment_status(*, can_cancel: bool) -> str:
    """Keep normal polling semantics while distinguishing unpaid from processing."""
    if checking_before_cancel() and not can_cancel:
        raise PaymentCheckInconclusive
    return 'pending'


class PaymentApiError(RuntimeError):
    """Base error for classified payment provider failures."""

    def __init__(self, message: str, *, retry_after_seconds: int | None = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class PaymentApiTransientError(PaymentApiError):
    """Retryable provider failure, normally an HTTP 5xx response."""


class PaymentApiResponseError(PaymentApiError):
    """Non-retryable provider response or contract failure."""


class PaymentApiRateLimitError(PaymentApiResponseError):
    """Non-retryable immediate rate-limit response."""


def payment_retry_after(value: str | None) -> int | None:
    """Read either HTTP Retry-After format without trusting malformed values."""
    if not value:
        return None
    try:
        return max(0, math.ceil(float(value)))
    except (ValueError, OverflowError):
        try:
            deadline = parsedate_to_datetime(value)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            return max(0, math.ceil((deadline - datetime.now(timezone.utc)).total_seconds()))
        except (ValueError, TypeError, OverflowError):
            return None


class PaymentApiRetryExhausted(PaymentApiTransientError):
    """All allowed attempts ended in retryable failures."""


def payment_client_timeout() -> aiohttp.ClientTimeout:
    """Returns the explicit aiohttp timeout shared by built-in providers."""
    connect, total = get_payment_api_timeouts()
    return aiohttp.ClientTimeout(total=total, connect=connect, sock_connect=connect)


def is_retryable_payment_error(error: BaseException) -> bool:
    """Returns whether a failed payment API attempt can be repeated safely."""
    if isinstance(error, PaymentApiResponseError):
        return False
    if isinstance(error, aiohttp.ClientResponseError):
        return int(error.status or 0) >= 500
    if isinstance(error, (aiohttp.InvalidURL, ValueError)):
        return False
    return isinstance(
        error,
        (
            PaymentApiTransientError,
            aiohttp.ClientError,
            asyncio.TimeoutError,
            TimeoutError,
        ),
    )


async def run_payment_api_operation(
    *,
    provider: str,
    operation: str,
    order_id: str | None,
    call: Callable[[], Awaitable[T]],
    retry: bool,
    max_attempts: int = PAYMENT_API_MAX_ATTEMPTS,
    timeout: aiohttp.ClientTimeout | None = None,
) -> T:
    """Runs one provider operation with bounded timing and optional retries."""
    from runtime.readiness import require_active

    require_active()
    attempt_timeout = (timeout or payment_client_timeout()).total
    retry = retry and not checking_before_cancel()
    attempts_allowed = max(1, int(max_attempts)) if retry else 1
    started = time.monotonic()
    last_error: BaseException | None = None

    for attempt in range(1, attempts_allowed + 1):
        read_status = _check_status_reader.get()
        if read_status is not None:
            known = read_status()
            if known is not None:
                raise PaymentCheckResolved(known)
        attempt_started = time.monotonic()
        try:
            result = await asyncio.wait_for(
                call(),
                timeout=attempt_timeout,
            )
            total_duration = time.monotonic() - started
            logger.info(
                "%s: provider=%s operation=%s order=%s "
                "attempt=%s/%s duration=%.3fs total=%.3fs",
                (
                    'Payment API recovered after retry'
                    if attempt > 1
                    else 'Payment API success'
                ),
                provider,
                operation,
                order_id or '-',
                attempt,
                attempts_allowed,
                time.monotonic() - attempt_started,
                total_duration,
            )
            return result
        except Exception as error:
            last_error = error
            retryable = retry and is_retryable_payment_error(error)
            duration = time.monotonic() - attempt_started
            if isinstance(error, PaymentApiRateLimitError) or (
                isinstance(error, aiohttp.ClientResponseError)
                and int(error.status or 0) == 429
            ):
                logger.warning(
                    "Payment API rate-limited: provider=%s operation=%s order=%s "
                    "attempt=%s duration=%.3fs error=%s",
                    provider,
                    operation,
                    order_id or '-',
                    attempt,
                    duration,
                    error,
                )
                raise
            if not retryable or attempt >= attempts_allowed:
                if retryable:
                    logger.warning(
                        "Payment API attempts exhausted: provider=%s operation=%s "
                        "order=%s attempts=%s duration=%.3fs error=%s",
                        provider,
                        operation,
                        order_id or '-',
                        attempt,
                        time.monotonic() - started,
                        error,
                    )
                    raise PaymentApiRetryExhausted(str(error)) from error
                logger.error(
                    "Payment API failure: provider=%s operation=%s order=%s "
                    "attempt=%s duration=%.3fs error=%s",
                    provider,
                    operation,
                    order_id or '-',
                    attempt,
                    duration,
                    error,
                )
                raise

            delay = PAYMENT_API_RETRY_DELAYS_SECONDS[
                min(attempt - 1, len(PAYMENT_API_RETRY_DELAYS_SECONDS) - 1)
            ]
            logger.warning(
                "Payment API retry: provider=%s operation=%s order=%s "
                "attempt=%s/%s duration=%.3fs retry_in=%ss error=%s",
                provider,
                operation,
                order_id or '-',
                attempt,
                attempts_allowed,
                duration,
                delay,
                error,
            )
            await asyncio.sleep(delay)

    raise PaymentApiRetryExhausted(str(last_error or 'Unknown payment API error'))


__all__ = [
    'PAYMENT_API_CONNECT_TIMEOUT_SECONDS',
    'PAYMENT_API_MAX_ATTEMPTS',
    'PAYMENT_API_RETRY_DELAYS_SECONDS',
    'PAYMENT_API_TOTAL_TIMEOUT_SECONDS',
    'PaymentApiError',
    'PaymentApiRateLimitError',
    'PaymentApiResponseError',
    'PaymentApiRetryExhausted',
    'PaymentApiTransientError',
    'is_retryable_payment_error',
    'payment_client_timeout',
    'run_payment_api_operation',
]
