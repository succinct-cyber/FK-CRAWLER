"""Unit tests for app.api.rate_limiter.SlidingWindowRateLimiter."""
from __future__ import annotations

import asyncio

from app.api.rate_limiter import SlidingWindowRateLimiter


async def test_allows_requests_under_the_limit():
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=10)
    for _ in range(3):
        result = await limiter.check("key-a")
        assert result.allowed is True


async def test_blocks_requests_over_the_limit():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10)
    await limiter.check("key-a")
    await limiter.check("key-a")
    result = await limiter.check("key-a")
    assert result.allowed is False
    assert result.retry_after > 0


async def test_keys_are_independent():
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=10)
    a = await limiter.check("key-a")
    b = await limiter.check("key-b")
    assert a.allowed is True
    assert b.allowed is True


async def test_window_resets_after_expiry():
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=0.05)
    first = await limiter.check("key-a")
    assert first.allowed is True

    blocked = await limiter.check("key-a")
    assert blocked.allowed is False

    await asyncio.sleep(0.1)
    recovered = await limiter.check("key-a")
    assert recovered.allowed is True
