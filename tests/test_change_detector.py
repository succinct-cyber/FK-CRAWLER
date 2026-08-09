"""Unit tests for app.scheduler.change_detector."""
from __future__ import annotations

from datetime import datetime, timezone

from app.models.change import ChangeType
from app.scheduler.change_detector import detect_book_change, detect_removed_books
from app.utils.hashing import stable_id
from tests.test_models import _make_raw


def test_new_book_produces_new_book_change():
    raw = _make_raw()
    result = detect_book_change(raw, existing_doc=None)
    assert result.is_new is True
    assert len(result.changes) == 1
    assert result.changes[0].change_type == ChangeType.NEW_BOOK


def test_unchanged_book_produces_no_changes():
    raw = _make_raw()
    first = detect_book_change(raw, existing_doc=None)
    existing_doc = first.record.model_dump(by_alias=True)

    second = detect_book_change(raw, existing_doc=existing_doc)
    assert second.is_new is False
    assert second.changes == []
    # content hash should be stable across re-crawls with identical data
    assert second.record.content_hash == first.record.content_hash


def test_price_change_is_detected():
    raw_v1 = _make_raw(price_incl_tax=51.77, price_excl_tax=51.77)
    first = detect_book_change(raw_v1, existing_doc=None)
    existing_doc = first.record.model_dump(by_alias=True)

    raw_v2 = _make_raw(price_incl_tax=45.00, price_excl_tax=45.00)
    second = detect_book_change(raw_v2, existing_doc=existing_doc)

    assert second.is_new is False
    fields_changed = {c.field for c in second.changes}
    assert "price_incl_tax" in fields_changed
    assert "price_excl_tax" in fields_changed


def test_availability_change_is_detected():
    raw_v1 = _make_raw(available_count=22, in_stock=True)
    first = detect_book_change(raw_v1, existing_doc=None)
    existing_doc = first.record.model_dump(by_alias=True)

    raw_v2 = _make_raw(available_count=0, in_stock=False)
    second = detect_book_change(raw_v2, existing_doc=existing_doc)

    fields_changed = {c.field for c in second.changes}
    assert "available_count" in fields_changed
    assert "in_stock" in fields_changed


def test_first_crawled_at_preserved_across_updates():
    raw_v1 = _make_raw()
    first = detect_book_change(raw_v1, existing_doc=None, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    existing_doc = first.record.model_dump(by_alias=True)

    raw_v2 = _make_raw(price_incl_tax=10.0, price_excl_tax=10.0)
    second = detect_book_change(
        raw_v2, existing_doc=existing_doc, now=datetime(2026, 2, 1, tzinfo=timezone.utc)
    )
    assert second.record.first_crawled_at == first.record.first_crawled_at
    assert second.record.last_changed_at != first.record.last_changed_at


def test_detect_removed_books():
    previous = {"https://x/a", "https://x/b", "https://x/c"}
    current = {"https://x/a", "https://x/c"}
    removed = detect_removed_books(previous, current)
    assert len(removed) == 1
    assert removed[0].change_type == ChangeType.REMOVED
    assert removed[0].book_id == stable_id("https://x/b")


def test_detect_removed_books_none_removed():
    previous = {"https://x/a"}
    current = {"https://x/a"}
    assert detect_removed_books(previous, current) == []
