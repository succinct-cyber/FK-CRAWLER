"""End-to-end tests for the FastAPI app, exercised via an in-process ASGI
transport (no real network / no real MongoDB - the DB dependency is
overridden with an in-memory mongomock database per test).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db
from app.api.main import app
from app.api.rate_limiter import SlidingWindowRateLimiter, get_rate_limiter
from app.db.repository import BookRepository, ChangeLogRepository
from app.models.book import BookRecord
from app.models.change import ChangeLogEntry, ChangeType
from tests.test_models import _make_raw

VALID_KEY = "test-key-123"


@pytest_asyncio.fixture
async def client(mongo_db):
    app.dependency_overrides[get_db] = lambda: mongo_db
    # Fresh, generous limiter per test so rate-limit state never leaks
    # between tests; the dedicated rate-limit test below overrides it again
    # with a deliberately tiny limiter.
    app.dependency_overrides[get_rate_limiter] = lambda: SlidingWindowRateLimiter(1000, 3600)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def _seed_book(mongo_db, **overrides) -> BookRecord:
    repo = BookRepository(mongo_db)
    record = BookRecord.from_raw(_make_raw(**overrides))
    await repo.upsert(record)
    return record


async def test_health_check_requires_no_auth(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_books_endpoint_requires_api_key(client):
    resp = await client.get("/books")
    assert resp.status_code == 401


async def test_books_endpoint_rejects_invalid_key(client):
    resp = await client.get("/books", headers={"X-API-Key": "wrong-key"})
    assert resp.status_code == 401


async def test_list_books_returns_seeded_book(client, mongo_db):
    await _seed_book(mongo_db)
    resp = await client.get("/books", headers={"X-API-Key": VALID_KEY})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "A Light in the Attic"


async def test_list_books_filter_by_category(client, mongo_db):
    await _seed_book(mongo_db, category="Poetry", source_url="https://x/1")
    await _seed_book(mongo_db, category="Fiction", source_url="https://x/2")

    resp = await client.get("/books", params={"category": "Fiction"}, headers={"X-API-Key": VALID_KEY})
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["category"] == "Fiction"


async def test_list_books_filter_by_price_range(client, mongo_db):
    await _seed_book(mongo_db, price_incl_tax=10, price_excl_tax=10, source_url="https://x/cheap")
    await _seed_book(mongo_db, price_incl_tax=90, price_excl_tax=90, source_url="https://x/pricey")

    resp = await client.get(
        "/books", params={"min_price": 50, "max_price": 100}, headers={"X-API-Key": VALID_KEY}
    )
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["source_url"] == "https://x/pricey"


async def test_list_books_rejects_inverted_price_range(client):
    resp = await client.get(
        "/books", params={"min_price": 100, "max_price": 10}, headers={"X-API-Key": VALID_KEY}
    )
    assert resp.status_code == 400


async def test_list_books_pagination(client, mongo_db):
    for i in range(3):
        await _seed_book(mongo_db, source_url=f"https://x/{i}")

    resp = await client.get(
        "/books", params={"page": 1, "page_size": 2}, headers={"X-API-Key": VALID_KEY}
    )
    body = resp.json()
    assert len(body["items"]) == 2
    assert body["total"] == 3
    assert body["total_pages"] == 2
    assert body["has_next"] is True


async def test_get_book_by_id(client, mongo_db):
    record = await _seed_book(mongo_db)
    resp = await client.get(f"/books/{record.id}", headers={"X-API-Key": VALID_KEY})
    assert resp.status_code == 200
    assert resp.json()["id"] == record.id


async def test_get_book_not_found(client):
    resp = await client.get("/books/does-not-exist", headers={"X-API-Key": VALID_KEY})
    assert resp.status_code == 404


async def test_list_changes(client, mongo_db):
    repo = ChangeLogRepository(mongo_db)
    await repo.insert(
        ChangeLogEntry(
            book_id="abc",
            title="Some Book",
            change_type=ChangeType.NEW_BOOK,
            detected_at=datetime.now(timezone.utc),
        )
    )
    resp = await client.get("/changes", headers={"X-API-Key": VALID_KEY})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["change_type"] == "new_book"


async def test_rate_limit_returns_429_when_exceeded(client):
    limiter = SlidingWindowRateLimiter(2, 60)
    app.dependency_overrides[get_rate_limiter] = lambda: limiter

    ok1 = await client.get("/books", headers={"X-API-Key": VALID_KEY})
    ok2 = await client.get("/books", headers={"X-API-Key": VALID_KEY})
    blocked = await client.get("/books", headers={"X-API-Key": VALID_KEY})

    assert ok1.status_code == 200
    assert ok2.status_code == 200
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
