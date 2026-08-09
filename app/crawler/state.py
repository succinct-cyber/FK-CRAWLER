"""Crawl checkpoint state, used to resume an interrupted crawl.

The checkpoint records which listing pages have already been fully
processed and which book URLs are still pending, so a crash/kill part-way
through a run can pick up roughly where it left off instead of re-crawling
~1000 pages from scratch.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


class CrawlCheckpoint(BaseModel):
    run_id: str
    next_listing_page_url: Optional[str] = Field(
        None, description="Listing page URL to resume from; None means listing crawl is done"
    )
    pending_book_urls: list[str] = Field(default_factory=list)
    completed_book_urls: list[str] = Field(default_factory=list)
    failed_book_urls: list[str] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    finished: bool = False

    def mark_done(self, url: str) -> None:
        if url in self.pending_book_urls:
            self.pending_book_urls.remove(url)
        self.completed_book_urls.append(url)

    def mark_failed(self, url: str) -> None:
        if url in self.pending_book_urls:
            self.pending_book_urls.remove(url)
        self.failed_book_urls.append(url)
