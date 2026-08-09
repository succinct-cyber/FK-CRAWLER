"""Hashing helpers.

Two distinct uses:
    1. ``stable_id`` -> a deterministic, collision-resistant document id
       derived from the book's source URL. This gives us natural
       deduplication (upsert by ``_id``) without needing a DB round-trip to
       check "does this book already exist".
    2. ``content_fingerprint`` -> a hash of the *mutable* business fields of
       a book (price, availability, rating, ...). Comparing fingerprints is
       an O(1) way to detect "did anything about this book change since the
       last crawl" without diffing every field by hand.
"""
from __future__ import annotations

import hashlib
from typing import Any, Mapping


def stable_id(source_url: str) -> str:
    """Derive a stable, deterministic id from a book's canonical URL."""
    return hashlib.sha256(source_url.strip().lower().encode("utf-8")).hexdigest()[:24]


def content_fingerprint(fields: Mapping[str, Any]) -> str:
    """Compute a stable SHA-256 fingerprint over a mapping of scalar fields.

    Keys are sorted so the resulting hash is independent of insertion order,
    and every value is coerced to ``str`` so the fingerprint is stable across
    equivalent numeric representations (e.g. ``Decimal('51.77')`` vs
    ``51.77``).
    """
    normalized = "|".join(f"{key}={fields[key]!s}" for key in sorted(fields))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
