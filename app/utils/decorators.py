"""Small collection of generic, dependency-free decorators used across the
crawler and scheduler. Kept dependency-free (no tenacity) so the behaviour
is explicit and easy to unit test.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import random
import time
from typing import Awaitable, Callable, ParamSpec, Tuple, Type, TypeVar

P = ParamSpec("P")
T = TypeVar("T")

logger = logging.getLogger(__name__)


def async_retry(
    *,
    max_attempts: int = 4,
    base_delay: float = 0.5,
    max_delay: float = 30.0,
    exceptions: Tuple[Type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """Retry an async function with exponential backoff + full jitter.

    Args:
        max_attempts: total attempts including the first (non-retried) call.
        base_delay: base delay in seconds; doubles every attempt.
        max_delay: hard ceiling for the backoff delay.
        exceptions: exception types that trigger a retry. Anything else
            propagates immediately.

    The wrapped function must be a coroutine function. Retries are logged at
    WARNING level; the final failure is re-raised so callers can decide how
    to handle a permanently-failed operation (e.g. mark a page as failed and
    move on rather than crashing the whole crawl).
    """

    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            attempt = 0
            while True:
                attempt += 1
                try:
                    return await func(*args, **kwargs)
                except exceptions as exc:  # noqa: BLE001 - intentional broad catch, re-raised on exhaustion
                    if attempt >= max_attempts:
                        logger.error(
                            "%s failed permanently after %d attempts: %s",
                            func.__qualname__,
                            attempt,
                            exc,
                        )
                        raise
                    delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
                    delay = random.uniform(0, delay)  # full jitter, avoids thundering herd
                    logger.warning(
                        "%s attempt %d/%d failed (%s); retrying in %.2fs",
                        func.__qualname__,
                        attempt,
                        max_attempts,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)

        return wrapper

    return decorator


def timed(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    """Log the wall-clock duration of an async function call."""

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        start = time.perf_counter()
        try:
            return await func(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - start
            logger.debug("%s completed in %.3fs", func.__qualname__, elapsed)

    return wrapper
