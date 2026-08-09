"""Top-level crawl orchestration.

Two phases, both resumable via a Mongo-backed checkpoint:

    1. Discovery - paginate the catalogue, collecting every book detail URL.
    2. Fetch - concurrently fetch + parse each book page, run change
       detection against the previously stored document, persist the
       result, and snapshot the raw HTML to disk.

A single fixed ``run_id`` ("daily-crawl") is used so that if the process is
killed mid-run, the *next* invocation automatically resumes from the last
checkpoint instead of re-crawling ~1000 pages. On successful completion the
checkpoint is cleared so the following day's run starts fresh.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.config import Settings, get_settings
from app.crawler.client import AsyncCrawlerClient
from app.crawler.parser import parse_book_page, parse_listing_page
from app.crawler.state import CrawlCheckpoint
from app.db.repository import BookRepository, CheckpointRepository, ChangeLogRepository
from app.logging_config import get_logger
from app.models.change import ChangeLogEntry
from app.scheduler.change_detector import detect_book_change, detect_removed_books
from app.utils.hashing import stable_id

logger = get_logger(__name__)

DEFAULT_RUN_ID = "daily-crawl"


@dataclass
class CrawlSummary:
    """Aggregate result of a full crawl run, used for logging and reports."""

    started_at: datetime
    finished_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    books_discovered: int = 0
    books_scanned: int = 0
    new_books: int = 0
    updated_books: int = 0
    unchanged_books: int = 0
    removed_books: int = 0
    fetch_errors: int = 0
    change_log_entries: list[ChangeLogEntry] = field(default_factory=list)


class BookCrawler:
    """Crawls books.toscrape.com and persists results to MongoDB."""

    def __init__(self, db: AsyncIOMotorDatabase, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._books = BookRepository(db)
        self._changes = ChangeLogRepository(db)
        self._checkpoints = CheckpointRepository(db, self._settings.checkpoint_collection)

    async def run(self, *, run_id: str = DEFAULT_RUN_ID, resume: bool = True) -> CrawlSummary:
        started_at = datetime.now(timezone.utc)
        checkpoint = await self._load_or_create_checkpoint(run_id, resume=resume)
        previous_urls = await self._books.all_source_urls()

        async with AsyncCrawlerClient(self._settings) as client:
            if checkpoint.next_listing_page_url is not None:
                # Discovery phase not yet complete (fresh run, or resumed
                # mid-pagination) - walk remaining listing pages first.
                await self._discover(client, checkpoint, run_id)

            summary = await self._fetch_all(client, checkpoint, run_id, started_at)

        # A book only counts as "removed from the site" if we know for sure -
        # i.e. we successfully re-crawled the catalogue and it wasn't there.
        # URLs whose fetch merely *failed* this run must NOT be treated as
        # removed (that would be a false positive caused by a transient
        # error, not an actual site change).
        confirmed_present_or_failed = set(checkpoint.completed_book_urls) | set(checkpoint.failed_book_urls)
        removed_entries = detect_removed_books(previous_urls, confirmed_present_or_failed)
        for entry in removed_entries:
            await self._books.mark_removed(entry.book_id)
        await self._changes.insert_many(removed_entries)
        summary.removed_books = len(removed_entries)
        summary.change_log_entries.extend(removed_entries)

        await self._checkpoints.clear(run_id)
        summary.finished_at = datetime.now(timezone.utc)
        logger.info(
            "Crawl run '%s' complete: scanned=%d new=%d updated=%d unchanged=%d removed=%d errors=%d",
            run_id,
            summary.books_scanned,
            summary.new_books,
            summary.updated_books,
            summary.unchanged_books,
            summary.removed_books,
            summary.fetch_errors,
        )
        return summary

    # -- internal helpers ---------------------------------------------------

    async def _load_or_create_checkpoint(self, run_id: str, *, resume: bool) -> CrawlCheckpoint:
        if resume:
            saved = await self._checkpoints.load(run_id)
            if saved:
                logger.info("Resuming crawl run '%s' from checkpoint", run_id)
                saved.pop("_id", None)
                saved.pop("updated_at", None)
                return CrawlCheckpoint(**saved)

        start_url = self._settings.base_url.rstrip("/") + "/catalogue/page-1.html"
        return CrawlCheckpoint(run_id=run_id, next_listing_page_url=start_url)

    async def _discover(
        self, client: AsyncCrawlerClient, checkpoint: CrawlCheckpoint, run_id: str
    ) -> None:
        """Phase 1: walk the paginated catalogue collecting book URLs."""
        page_url = checkpoint.next_listing_page_url
        seen = set(checkpoint.pending_book_urls) | set(checkpoint.completed_book_urls)

        while page_url:
            try:
                html = await client.get_text(page_url)
            except httpx.HTTPStatusError as exc:
                logger.error("Listing page %s returned %s; stopping discovery", page_url, exc)
                break

            listing = parse_listing_page(html, page_url)
            for url in listing.book_urls:
                if url not in seen:
                    checkpoint.pending_book_urls.append(url)
                    seen.add(url)

            page_url = listing.next_page_url
            checkpoint.next_listing_page_url = page_url
            await self._checkpoints.save(run_id, checkpoint.model_dump())

        checkpoint.next_listing_page_url = None
        await self._checkpoints.save(run_id, checkpoint.model_dump())
        logger.info("Discovery complete: %d book URLs queued", len(checkpoint.pending_book_urls))

    async def _fetch_all(
        self,
        client: AsyncCrawlerClient,
        checkpoint: CrawlCheckpoint,
        run_id: str,
        started_at: datetime,
    ) -> CrawlSummary:
        """Phase 2: concurrently fetch, parse, diff and persist every pending book."""
        summary = CrawlSummary(started_at=started_at, books_discovered=len(checkpoint.pending_book_urls))
        pending = list(checkpoint.pending_book_urls)
        checkpoint_lock = asyncio.Lock()
        save_every = 25

        async def process(url: str) -> None:
            try:
                html = await client.get_text(url)
                raw = parse_book_page(html, url)
            except Exception:  # noqa: BLE001 - one bad page must not sink the whole run
                logger.exception("Failed to fetch/parse %s", url)
                async with checkpoint_lock:
                    checkpoint.mark_failed(url)
                summary.fetch_errors += 1
                return

            raw_html_path = self._save_raw_html(stable_id(url), html)
            existing = await self._books.get_by_source_url(url)
            result = detect_book_change(raw, existing, raw_html_path=raw_html_path)
            await self._books.upsert(result.record)
            if result.changes:
                await self._changes.insert_many(result.changes)
                summary.change_log_entries.extend(result.changes)

            summary.books_scanned += 1
            if result.is_new:
                summary.new_books += 1
            elif result.changes:
                summary.updated_books += 1
            else:
                summary.unchanged_books += 1

            async with checkpoint_lock:
                checkpoint.mark_done(url)
                if summary.books_scanned % save_every == 0:
                    await self._checkpoints.save(run_id, checkpoint.model_dump())

        semaphore = asyncio.Semaphore(self._settings.crawler_concurrency)

        async def bounded_process(url: str) -> None:
            async with semaphore:
                await process(url)

        await asyncio.gather(*(bounded_process(url) for url in pending))
        await self._checkpoints.save(run_id, checkpoint.model_dump())
        return summary

    def _save_raw_html(self, book_id: str, html: str) -> str:
        """Persist a raw HTML snapshot to disk as a fallback/audit trail."""
        path = self._settings.raw_html_dir / f"{book_id}.html"
        path.write_text(html, encoding="utf-8")
        return str(path)
