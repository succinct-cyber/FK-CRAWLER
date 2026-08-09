"""Repository layer: the *only* place that speaks raw Mongo query syntax.

Every other module (crawler, scheduler, API routers) talks to this layer
instead of touching Motor collections directly. That keeps query logic in
one place, makes it trivial to swap the storage engine later, and is what
makes the unit tests fast (we mock this layer instead of a real database).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.models.book import BookRecord, CrawlStatus
from app.models.change import ChangeLogEntry


class BookRepository:
    """CRUD + query helpers for the ``books`` collection."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._collection = db["books"]

    async def get_by_source_url(self, source_url: str) -> Optional[dict]:
        return await self._collection.find_one({"source_url": source_url})

    async def get_by_id(self, book_id: str) -> Optional[dict]:
        return await self._collection.find_one({"_id": book_id})

    async def upsert(self, record: BookRecord) -> None:
        """Insert or fully replace a book document, keyed by its stable id."""
        doc = record.model_dump(by_alias=True)
        await self._collection.replace_one({"_id": doc["_id"]}, doc, upsert=True)

    async def mark_removed(self, book_id: str, *, when: Optional[datetime] = None) -> None:
        when = when or datetime.now(timezone.utc)
        await self._collection.update_one(
            {"_id": book_id},
            {"$set": {"status": CrawlStatus.REMOVED.value, "last_crawled_at": when}},
        )

    async def all_source_urls(self) -> set[str]:
        cursor = self._collection.find({}, {"source_url": 1})
        return {doc["source_url"] async for doc in cursor}

    async def find(
        self,
        *,
        category: Optional[str] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        rating: Optional[int] = None,
        sort_by: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[dict], int]:
        """Filtered, sorted, paginated query. Returns (page_of_docs, total_count)."""
        query: dict[str, Any] = {"status": {"$ne": CrawlStatus.REMOVED.value}}
        if category:
            query["category"] = {"$regex": f"^{category}$", "$options": "i"}
        if rating is not None:
            query["rating"] = rating
        if min_price is not None or max_price is not None:
            price_filter: dict[str, float] = {}
            if min_price is not None:
                price_filter["$gte"] = min_price
            if max_price is not None:
                price_filter["$lte"] = max_price
            query["price_incl_tax"] = price_filter

        sort_map = {
            "rating": [("rating", -1)],
            "price": [("price_incl_tax", 1)],
            "reviews": [("num_reviews", -1)],
        }
        sort_spec = sort_map.get(sort_by, [("last_crawled_at", -1)]) if sort_by else [("last_crawled_at", -1)]

        total = await self._collection.count_documents(query)
        cursor = self._collection.find(query).sort(sort_spec).skip(skip).limit(limit)
        docs = [doc async for doc in cursor]
        return docs, total


class ChangeLogRepository:
    """CRUD + query helpers for the ``change_log`` collection."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._collection = db["change_log"]

    async def insert(self, entry: ChangeLogEntry) -> None:
        await self._collection.insert_one(entry.model_dump(by_alias=True, exclude={"id"}))

    async def insert_many(self, entries: list[ChangeLogEntry]) -> None:
        if not entries:
            return
        await self._collection.insert_many(
            [entry.model_dump(by_alias=True, exclude={"id"}) for entry in entries]
        )

    async def recent(
        self,
        *,
        since: Optional[datetime] = None,
        change_type: Optional[str] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        query: dict[str, Any] = {}
        if since is not None:
            query["detected_at"] = {"$gte": since}
        if change_type is not None:
            query["change_type"] = change_type

        total = await self._collection.count_documents(query)
        cursor = self._collection.find(query).sort([("detected_at", -1)]).skip(skip).limit(limit)
        docs = [doc async for doc in cursor]
        return docs, total


class CheckpointRepository:
    """Persists crawl progress so an interrupted run can resume instead of
    restarting from scratch (see app/crawler/state.py).
    """

    def __init__(self, db: AsyncIOMotorDatabase, collection_name: str) -> None:
        self._collection = db[collection_name]

    async def save(self, run_id: str, state: dict) -> None:
        await self._collection.update_one(
            {"run_id": run_id},
            {"$set": {**state, "run_id": run_id, "updated_at": datetime.now(timezone.utc)}},
            upsert=True,
        )

    async def load(self, run_id: str) -> Optional[dict]:
        return await self._collection.find_one({"run_id": run_id})

    async def clear(self, run_id: str) -> None:
        await self._collection.delete_one({"run_id": run_id})
