"""Daily scheduler.

Uses APScheduler's ``AsyncIOScheduler`` to run the crawl once a day (time
configurable via ``SCHEDULER_CRON_HOUR`` / ``SCHEDULER_CRON_MINUTE``). Each
run:

    1. Executes ``BookCrawler.run()`` (crawl + inline change detection).
    2. Writes a JSON and CSV change report to ``settings.reports_dir``.
    3. Logs a summary and optionally emails an alert.

Designed to be started either as a long-lived process (``scripts/run_scheduler.py``)
or driven externally by cron/Docker, in which case ``run_once`` can be
invoked directly without the scheduler loop.
"""
from __future__ import annotations

import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import Settings, get_settings
from app.crawler.crawler import BookCrawler, CrawlSummary
from app.db.mongodb import ensure_indexes, get_database
from app.logging_config import get_logger
from app.scheduler.alerts import notify
from app.scheduler.reports import write_csv_report, write_json_report

logger = get_logger(__name__)


async def run_once(settings: Settings | None = None) -> CrawlSummary:
    """Run a single crawl + change-detection + report + alert cycle."""
    settings = settings or get_settings()
    await ensure_indexes()

    db = get_database()
    crawler = BookCrawler(db, settings)

    logger.info("Starting scheduled crawl run")
    summary = await crawler.run()

    write_json_report(summary, settings)
    write_csv_report(summary, settings)
    notify(summary, settings)

    return summary


def build_scheduler(settings: Settings | None = None) -> AsyncIOScheduler:
    """Construct (but do not start) an ``AsyncIOScheduler`` with the daily job registered."""
    settings = settings or get_settings()
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        run_once,
        trigger=CronTrigger(hour=settings.scheduler_cron_hour, minute=settings.scheduler_cron_minute),
        id="daily_book_crawl",
        name="Daily books.toscrape.com crawl + change detection",
        replace_existing=True,
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,  # never let two crawl runs overlap
    )
    return scheduler


async def main() -> None:
    """Entry point for a long-lived scheduler process (see scripts/run_scheduler.py)."""
    settings = get_settings()
    scheduler = build_scheduler(settings)
    scheduler.start()
    logger.info(
        "Scheduler started; daily crawl scheduled for %02d:%02d UTC",
        settings.scheduler_cron_hour,
        settings.scheduler_cron_minute,
    )
    try:
        await asyncio.Event().wait()  # run forever
    finally:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    asyncio.run(main())
