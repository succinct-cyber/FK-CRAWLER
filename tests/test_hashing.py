"""Unit tests for app.utils.hashing."""
from __future__ import annotations

from app.utils.hashing import content_fingerprint, stable_id


def test_stable_id_deterministic():
    url = "https://books.toscrape.com/catalogue/book-a/index.html"
    assert stable_id(url) == stable_id(url)


def test_stable_id_case_and_whitespace_insensitive():
    assert stable_id("  HTTPS://Example.com/x  ") == stable_id("https://example.com/x")


def test_stable_id_different_urls_differ():
    assert stable_id("https://x/a") != stable_id("https://x/b")


def test_content_fingerprint_order_independent():
    a = content_fingerprint({"price": 10, "title": "Foo"})
    b = content_fingerprint({"title": "Foo", "price": 10})
    assert a == b


def test_content_fingerprint_changes_with_value():
    a = content_fingerprint({"price": 10})
    b = content_fingerprint({"price": 11})
    assert a != b
