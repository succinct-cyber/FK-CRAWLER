"""Rate limiting.

A dependency-free, async-safe sliding-window limiter keyed by API key. It is
in-memory and therefore scoped to a single process; see the README's
"Scaling the rate limiter" note for how to swap this for a Redis-backed
implementation (same interface) when running multiple API workers/replicas.

Algorithm: for each key we keep a deque of request timestamps. On each
request we drop timestamps older than the window, then check whether the
remaining count is under the limit. This gives an accurate sliding window
(as opposed to a fixed-bucket counter, which allows bursts at window
boundaries) at O(1) amortised cost per request.
"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

from app.api.security import require_api_key
from app.config import Settings, get_settings


@dataclass
class RateLimitStatus:
    allowed: bool
    remaining: int
    retry_after: float


class SlidingWindowRateLimiter:
    """Thread-/task-safe sliding window limiter, one window per key."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str) -> RateLimitStatus:
        now = time.monotonic()
        async with self._lock:
            hits = self._hits[key]
            cutoff = now - self._window_seconds
            while hits and hits[0] < cutoff:
                hits.popleft()

            if len(hits) >= self._max_requests:
                retry_after = self._window_seconds - (now - hits[0])
                return RateLimitStatus(allowed=False, remaining=0, retry_after=max(retry_after, 0.0))

            hits.append(now)
            return RateLimitStatus(
                allowed=True,
                remaining=self._max_requests - len(hits),
                retry_after=0.0,
            )


_limiter: SlidingWindowRateLimiter | None = None


def get_rate_limiter(settings: Settings = Depends(get_settings)) -> SlidingWindowRateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = SlidingWindowRateLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds)
    return _limiter


async def enforce_rate_limit(
    request: Request,
    api_key: str = Depends(require_api_key),
    limiter: SlidingWindowRateLimiter = Depends(get_rate_limiter),
) -> None:
    """FastAPI dependency: apply the sliding-window limit, keyed by API key.

    Runs *after* ``require_api_key`` so unauthenticated requests are rejected
    with 401 before ever consuming a slot in the rate limit window.
    """
    result = await limiter.check(api_key)
    request.state.rate_limit_remaining = result.remaining
    if not result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please slow down.",
            headers={"Retry-After": str(int(result.retry_after) + 1)},
        )
