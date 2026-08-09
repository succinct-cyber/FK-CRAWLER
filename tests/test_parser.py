"""Unit tests for app.crawler.parser - pure functions, no I/O."""
from __future__ import annotations

from app.crawler.parser import parse_book_page, parse_listing_page
from tests.conftest import (
    BOOK_PAGE_HTML,
    BOOK_PAGE_HTML_MALFORMED,
    LISTING_PAGE_HTML,
    LISTING_PAGE_HTML_LAST,
)

PAGE_URL = "https://books.toscrape.com/catalogue/page-1.html"
BOOK_URL = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"


def test_parse_listing_page_extracts_book_urls_and_next_page():
    result = parse_listing_page(LISTING_PAGE_HTML, PAGE_URL)
    assert len(result.book_urls) == 2
    assert result.book_urls[0].endswith("a-light-in-the-attic_1000/index.html")
    assert result.next_page_url == "https://books.toscrape.com/catalogue/page-2.html"


def test_parse_listing_page_last_page_has_no_next():
    result = parse_listing_page(LISTING_PAGE_HTML_LAST, PAGE_URL)
    assert result.next_page_url is None
    assert len(result.book_urls) == 2


def test_parse_listing_page_empty_html_returns_empty():
    result = parse_listing_page("<html><body></body></html>", PAGE_URL)
    assert result.book_urls == []
    assert result.next_page_url is None


def test_parse_book_page_extracts_all_fields():
    book = parse_book_page(BOOK_PAGE_HTML, BOOK_URL)
    assert book.title == "A Light in the Attic"
    assert book.category == "Poetry"
    assert book.price_excl_tax == 51.77
    assert book.price_incl_tax == 51.77
    assert book.tax == 0.0
    assert book.available_count == 22
    assert book.in_stock is True
    assert book.num_reviews == 0
    assert book.rating == 3
    assert book.upc == "a897fe39b1053632"
    assert "hard to imagine" in book.description
    assert book.image_url.startswith("https://books.toscrape.com/media/")
    assert book.source_url == BOOK_URL


def test_parse_book_page_handles_malformed_page_gracefully():
    """A page missing most expected elements should still parse without raising,
    falling back to safe defaults."""
    book = parse_book_page(BOOK_PAGE_HTML_MALFORMED, BOOK_URL)
    assert book.title == "Broken Book"
    assert book.price_excl_tax == 0.0
    assert book.rating == 0
    assert book.available_count == 0  # "Weird format" has no parseable count
    assert book.category == "Unknown"


def test_parse_book_page_price_parsing_tolerates_currency_artifacts():
    from app.crawler.parser import _parse_price

    assert _parse_price("£51.77") == 51.77
    assert _parse_price("Â£51.77") == 51.77
    assert _parse_price("") == 0.0
    assert _parse_price("not a price") == 0.0
