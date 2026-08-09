"""Unit tests for app.utils.decorators."""
from __future__ import annotations

import pytest

from app.utils.decorators import async_retry


async def test_async_retry_succeeds_after_transient_failures():
    calls = {"count": 0}

    @async_retry(max_attempts=3, base_delay=0.001, exceptions=(ValueError,))
    async def flaky() -> str:
        calls["count"] += 1
        if calls["count"] < 3:
            raise ValueError("transient")
        return "ok"

    result = await flaky()
    assert result == "ok"
    assert calls["count"] == 3


async def test_async_retry_exhausts_and_raises():
    calls = {"count": 0}

    @async_retry(max_attempts=2, base_delay=0.001, exceptions=(ValueError,))
    async def always_fails() -> None:
        calls["count"] += 1
        raise ValueError("permanent")

    with pytest.raises(ValueError):
        await always_fails()
    assert calls["count"] == 2


async def test_async_retry_does_not_catch_unlisted_exceptions():
    @async_retry(max_attempts=3, base_delay=0.001, exceptions=(ValueError,))
    async def raises_type_error() -> None:
        raise TypeError("not retried")

    with pytest.raises(TypeError):
        await raises_type_error()


async def test_async_retry_first_attempt_success_no_delay():
    calls = {"count": 0}

    @async_retry(max_attempts=3, base_delay=1.0, exceptions=(ValueError,))
    async def succeeds_immediately() -> str:
        calls["count"] += 1
        return "ok"

    result = await succeeds_immediately()
    assert result == "ok"
    assert calls["count"] == 1
