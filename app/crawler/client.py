"""Thin async HTTP client used by the crawler.

Wraps ``httpx.AsyncClient`` with:
    * a bounded semaphore so we never exceed ``crawler_concurrency`` in-flight
      requests, regardless of how many coroutines are scheduled at once;
    * automatic retry with exponential backoff + jitter on transient errors
      (timeouts, connection errors, 5xx, 429);
    * a small politeness delay between requests to avoid hammering the
      target site.
"""
from __future__ import annotations

import asyncio
from types import TracebackType
from typing import Optional, Type

import httpx

from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.utils.decorators import async_retry

logger = get_logger(__name__)

# Status codes worth retrying - transient/server-side issues, not "page really
# doesn't exist" (404) which should fail fast instead of burning retries.
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class RetryableHTTPError(RuntimeError):
    """Raised for a response status that warrants a retry."""

    def __init__(self, status_code: int, url: str) -> None:
        self.status_code = status_code
        self.url = url
        super().__init__(f"Retryable HTTP {status_code} for {url}")


class AsyncCrawlerClient:
    """Async context-manager wrapping a shared ``httpx.AsyncClient``.

    Usage::

        async with AsyncCrawlerClient() as client:
            html = await client.get_text("https://books.toscrape.com/")
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or get_settings()
        self._semaphore = asyncio.Semaphore(self._settings.crawler_concurrency)
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "AsyncCrawlerClient":
        self._client = httpx.AsyncClient(
            headers={"User-Agent": self._settings.crawler_user_agent},
            timeout=self._settings.crawler_request_timeout,
            follow_redirects=True,
            limits=httpx.Limits(
                max_connections=self._settings.crawler_concurrency * 2,
                max_keepalive_connections=self._settings.crawler_concurrency,
            ),
        )
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def get_text(self, url: str) -> str:
        """Fetch a URL and return the decoded response body as text.

        Raises ``httpx.HTTPStatusError`` for a non-retryable 4xx (e.g. 404),
        and re-raises the last error after exhausting retries for anything
        transient.
        """
        if self._client is None:
            raise RuntimeError("AsyncCrawlerClient must be used as an async context manager")

        @async_retry(
            max_attempts=self._settings.crawler_max_retries + 1,
            base_delay=self._settings.crawler_backoff_base,
            exceptions=(RetryableHTTPError, httpx.TransportError, httpx.TimeoutException),
        )
        async def _do_get() -> str:
            async with self._semaphore:
                response = await self._client.get(url)  # type: ignore[union-attr]
                if self._settings.crawler_politeness_delay:
                    await asyncio.sleep(self._settings.crawler_politeness_delay)

            if response.status_code in _RETRYABLE_STATUS_CODES:
                raise RetryableHTTPError(response.status_code, url)

            response.raise_for_status()  # raises for other 4xx immediately, no retry
            return response.text

        return await _do_get()
