"""Generates daily change reports (JSON and CSV) from a crawl run summary."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from app.config import Settings, get_settings
from app.crawler.crawler import CrawlSummary
from app.logging_config import get_logger

logger = get_logger(__name__)


def _report_basename(summary: CrawlSummary) -> str:
    return f"change_report_{summary.finished_at:%Y-%m-%d_%H%M%S}"


def write_json_report(summary: CrawlSummary, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    path = settings.reports_dir / f"{_report_basename(summary)}.json"
    payload = {
        "started_at": summary.started_at.isoformat(),
        "finished_at": summary.finished_at.isoformat(),
        "books_discovered": summary.books_discovered,
        "books_scanned": summary.books_scanned,
        "new_books": summary.new_books,
        "updated_books": summary.updated_books,
        "unchanged_books": summary.unchanged_books,
        "removed_books": summary.removed_books,
        "fetch_errors": summary.fetch_errors,
        "changes": [
            {
                "book_id": c.book_id,
                "title": c.title,
                "change_type": c.change_type.value,
                "field": c.field,
                "old_value": c.old_value,
                "new_value": c.new_value,
                "detected_at": c.detected_at.isoformat(),
            }
            for c in summary.change_log_entries
        ],
    }
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    logger.info("Wrote JSON change report to %s", path)
    return path


def write_csv_report(summary: CrawlSummary, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    path = settings.reports_dir / f"{_report_basename(summary)}.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["book_id", "title", "change_type", "field", "old_value", "new_value", "detected_at"])
        for c in summary.change_log_entries:
            writer.writerow([c.book_id, c.title, c.change_type.value, c.field, c.old_value, c.new_value, c.detected_at.isoformat()])
    logger.info("Wrote CSV change report to %s", path)
    return path
