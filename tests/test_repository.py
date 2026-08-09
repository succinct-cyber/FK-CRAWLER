"""Tests for app.db.repository against an in-memory (mongomock) database."""
from __future__ import annotations

from app.db.repository import BookRepository, ChangeLogRepository
from app.models.book import BookRecord
from app.models.change import ChangeLogEntry, ChangeType
from tests.test_models import _make_raw
from datetime import datetime, timezone


async def test_upsert_and_get_by_source_url(mongo_db):
    repo = BookRepository(mongo_db)
    raw = _make_raw()
    record = BookRecord.from_raw(raw)

    await repo.upsert(record)
    doc = await repo.get_by_source_url(raw.source_url)

    assert doc is not None
    assert doc["_id"] == record.id
    assert doc["title"] == "A Light in the Attic"


async def test_upsert_is_idempotent_dedupe(mongo_db):
    """Upserting the same source_url twice must not create duplicate documents."""
    repo = BookRepository(mongo_db)
    raw = _make_raw()

    await repo.upsert(BookRecord.from_raw(raw))
    await repo.upsert(BookRecord.from_raw(raw))

    docs, total = await repo.find(limit=100)
    assert total == 1
    assert len(docs) == 1


async def test_find_filters_by_category_case_insensitive(mongo_db):
    repo = BookRepository(mongo_db)
    await repo.upsert(BookRecord.from_raw(_make_raw(category="Poetry", source_url="https://x/1")))
    await repo.upsert(BookRecord.from_raw(_make_raw(category="Fiction", source_url="https://x/2")))

    docs, total = await repo.find(category="poetry", limit=10)
    assert total == 1
    assert docs[0]["category"] == "Poetry"


async def test_find_filters_by_price_range(mongo_db):
    repo = BookRepository(mongo_db)
    await repo.upsert(
        BookRecord.from_raw(_make_raw(price_incl_tax=10, price_excl_tax=10, source_url="https://x/cheap"))
    )
    await repo.upsert(
        BookRecord.from_raw(_make_raw(price_incl_tax=90, price_excl_tax=90, source_url="https://x/pricey"))
    )

    docs, total = await repo.find(min_price=50, max_price=100, limit=10)
    assert total == 1
    assert docs[0]["source_url"] == "https://x/pricey"


async def test_find_pagination(mongo_db):
    repo = BookRepository(mongo_db)
    for i in range(5):
        await repo.upsert(BookRecord.from_raw(_make_raw(source_url=f"https://x/{i}")))

    page1, total = await repo.find(skip=0, limit=2)
    page2, _ = await repo.find(skip=2, limit=2)

    assert total == 5
    assert len(page1) == 2
    assert len(page2) == 2
    assert {d["_id"] for d in page1}.isdisjoint({d["_id"] for d in page2})


async def test_find_excludes_removed_books(mongo_db):
    repo = BookRepository(mongo_db)
    raw = _make_raw()
    record = BookRecord.from_raw(raw)
    await repo.upsert(record)
    await repo.mark_removed(record.id)

    docs, total = await repo.find(limit=10)
    assert total == 0


async def test_all_source_urls(mongo_db):
    repo = BookRepository(mongo_db)
    await repo.upsert(BookRecord.from_raw(_make_raw(source_url="https://x/1")))
    await repo.upsert(BookRecord.from_raw(_make_raw(source_url="https://x/2")))

    urls = await repo.all_source_urls()
    assert urls == {"https://x/1", "https://x/2"}


async def test_change_log_insert_and_recent(mongo_db):
    repo = ChangeLogRepository(mongo_db)
    entry = ChangeLogEntry(
        book_id="abc123",
        title="Some Book",
        change_type=ChangeType.NEW_BOOK,
        detected_at=datetime.now(timezone.utc),
    )
    await repo.insert(entry)

    docs, total = await repo.recent(limit=10)
    assert total == 1
    assert docs[0]["book_id"] == "abc123"


async def test_change_log_filter_by_type(mongo_db):
    repo = ChangeLogRepository(mongo_db)
    now = datetime.now(timezone.utc)
    await repo.insert_many(
        [
            ChangeLogEntry(book_id="1", title="A", change_type=ChangeType.NEW_BOOK, detected_at=now),
            ChangeLogEntry(book_id="2", title="B", change_type=ChangeType.REMOVED, detected_at=now),
        ]
    )

    docs, total = await repo.recent(change_type=ChangeType.REMOVED.value, limit=10)
    assert total == 1
    assert docs[0]["book_id"] == "2"
