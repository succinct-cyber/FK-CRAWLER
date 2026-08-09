"""Change detection logic.

Deliberately framework-agnostic (no APScheduler/Mongo imports beyond typed
repositories) so it can run either as part of every crawl, or as a
stand-alone comparison pass, and so it's trivial to unit test in isolation.

Detection strategy: instead of diffing every field by hand, we compare a
SHA-256 *content fingerprint* computed over the book's mutable fields (see
``app.utils.hashing.content_fingerprint``). Equal fingerprint -> nothing to
do (cheap, O(1) comparison). Different fingerprint -> fall back to a
field-by-field diff purely to produce a human-readable change log.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app.models.book import BookRecord, RawBookPage
from app.models.change import ChangeLogEntry, ChangeType
from app.utils.hashing import content_fingerprint, stable_id


class ChangeDetectionResult:
    """Outcome of comparing one freshly-scraped page against its stored state."""

    __slots__ = ("record", "changes", "is_new")

    def __init__(self, record: BookRecord, changes: list[ChangeLogEntry], is_new: bool) -> None:
        self.record = record
        self.changes = changes
        self.is_new = is_new


def detect_book_change(
    raw: RawBookPage,
    existing_doc: Optional[dict],
    *,
    raw_html_path: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ChangeDetectionResult:
    """Compare a freshly parsed page against the previously stored document.

    Returns the ``BookRecord`` that should be (up)written to Mongo, plus any
    ``ChangeLogEntry`` items describing what changed (empty list if nothing
    did).
    """
    now = now or datetime.now(timezone.utc)
    new_hash = content_fingerprint(raw.fingerprint_fields)
    book_id = stable_id(raw.source_url)

    if existing_doc is None:
        record = BookRecord.from_raw(raw, now=now, raw_html_path=raw_html_path)
        change = ChangeLogEntry(
            book_id=book_id,
            title=raw.title,
            change_type=ChangeType.NEW_BOOK,
            detected_at=now,
        )
        return ChangeDetectionResult(record=record, changes=[change], is_new=True)

    if existing_doc.get("content_hash") == new_hash:
        # Nothing meaningful changed; refresh crawl timestamp only.
        record = BookRecord.from_raw(
            raw,
            now=now,
            raw_html_path=raw_html_path or existing_doc.get("raw_html_path"),
            first_crawled_at=existing_doc.get("first_crawled_at"),
            last_changed_at=existing_doc.get("last_changed_at"),
        )
        return ChangeDetectionResult(record=record, changes=[], is_new=False)

    changes = _diff_fields(book_id, raw.title, existing_doc, raw.fingerprint_fields, now)
    record = BookRecord.from_raw(
        raw,
        now=now,
        raw_html_path=raw_html_path or existing_doc.get("raw_html_path"),
        first_crawled_at=existing_doc.get("first_crawled_at"),
        last_changed_at=now,
    )
    return ChangeDetectionResult(record=record, changes=changes, is_new=False)


def _diff_fields(
    book_id: str,
    title: str,
    existing_doc: dict,
    new_fields: dict,
    now: datetime,
) -> list[ChangeLogEntry]:
    entries: list[ChangeLogEntry] = []
    for field, new_value in new_fields.items():
        old_value = existing_doc.get(field)
        if old_value != new_value:
            entries.append(
                ChangeLogEntry(
                    book_id=book_id,
                    title=title,
                    change_type=ChangeType.FIELD_UPDATED,
                    field=field,
                    old_value=old_value,
                    new_value=new_value,
                    detected_at=now,
                )
            )
    return entries


def detect_removed_books(
    previous_source_urls: set[str],
    current_source_urls: set[str],
    *,
    now: Optional[datetime] = None,
) -> list[ChangeLogEntry]:
    """Books present in the DB before this run but absent from the site now."""
    now = now or datetime.now(timezone.utc)
    removed = previous_source_urls - current_source_urls
    return [
        ChangeLogEntry(
            book_id=stable_id(url),
            title=url,
            change_type=ChangeType.REMOVED,
            detected_at=now,
        )
        for url in removed
    ]
