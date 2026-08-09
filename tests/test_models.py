"""Unit tests for app.models.book."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from typing import Any

from app.models.book import BookRecord, RawBookPage


def _make_raw(**overrides) -> RawBookPage:
    defaults: dict[str, Any] = dict(
        title="  A   Light in the Attic  ",
        description="Some description",
        category="Poetry",
        price_excl_tax=51.77,
        price_incl_tax=51.77,
        tax=0.0,
        availability_raw="In stock (22 available)",
        available_count=22,
        in_stock=True,
        num_reviews=0,
        rating=3,
        image_url="https://books.toscrape.com/media/x.jpg",
        source_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        upc="a897fe39b1053632",
    )
    defaults.update(overrides)
    return RawBookPage(**defaults)


def test_raw_book_page_strips_whitespace():
    book = _make_raw()
    assert book.title == "A Light in the Attic"


def test_raw_book_page_rejects_incl_lower_than_excl():
    with pytest.raises(ValidationError):
        _make_raw(price_excl_tax=100.0, price_incl_tax=50.0)


def test_raw_book_page_rejects_empty_title():
    with pytest.raises(ValidationError):
        _make_raw(title="")


def test_raw_book_page_rejects_negative_price():
    with pytest.raises(ValidationError):
        _make_raw(price_excl_tax=-1.0)


def test_raw_book_page_rejects_out_of_range_rating():
    with pytest.raises(ValidationError):
        _make_raw(rating=7)


def test_fingerprint_fields_are_deterministic():
    a = _make_raw().fingerprint_fields
    b = _make_raw().fingerprint_fields
    assert a == b


def test_book_record_from_raw_derives_stable_id():
    raw = _make_raw()
    record = BookRecord.from_raw(raw)
    # same source_url -> same id, every time
    record2 = BookRecord.from_raw(raw)
    assert record.id == record2.id
    assert len(record.id) == 24


def test_book_record_from_raw_different_url_different_id():
    raw_a = _make_raw(source_url="https://books.toscrape.com/catalogue/book-a/index.html")
    raw_b = _make_raw(source_url="https://books.toscrape.com/catalogue/book-b/index.html")
    assert BookRecord.from_raw(raw_a).id != BookRecord.from_raw(raw_b).id
