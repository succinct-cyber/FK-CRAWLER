#!/usr/bin/env python3
"""Run a single crawl (+ inline change detection) and print a summary.

Usage:
    python -m scripts.run_crawler [--no-resume]
"""
from __future__ import annotations

import argparse
import asyncio

from app.config import get_settings
from app.crawler.crawler import BookCrawler
from app.db.mongodb import close_client, ensure_indexes, get_database
from app.logging_config import configure_logging, get_logger
from app.scheduler.alerts import notify
from app.scheduler.reports import write_csv_report, write_json_report

logger = get_logger(__name__)


async def _main(resume: bool) -> None:
    configure_logging()
    settings = get_settings()
    await ensure_indexes()

    crawler = BookCrawler(get_database(), settings)
    summary = await crawler.run(resume=resume)

    json_path = write_json_report(summary, settings)
    csv_path = write_csv_report(summary, settings)
    notify(summary, settings)

    logger.info("Reports written to %s and %s", json_path, csv_path)
    await close_client()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore any existing checkpoint and start the crawl from scratch",
    )
    args = parser.parse_args()
    asyncio.run(_main(resume=not args.no_resume))
