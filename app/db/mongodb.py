"""Async MongoDB connection management (Motor).

Exposes a single lazily-initialised client for the whole process and a
helper to (idempotently) ensure the indexes the application relies on for
efficient querying + deduplication exist.
"""
from __future__ import annotations

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)

_client: AsyncIOMotorClient | None = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncIOMotorClient(settings.mongo_uri, uuidRepresentation="standard")
    return _client


def get_database() -> AsyncIOMotorDatabase:
    settings = get_settings()
    return get_client()[settings.mongo_db_name]


async def ensure_indexes() -> None:
    """Create (or confirm) the indexes the app depends on.

    Safe to call on every start-up: ``create_index`` is a no-op if an
    equivalent index already exists.
    """
    db = get_database()

    books = db["books"]
    await books.create_index("source_url", unique=True, name="uniq_source_url")
    await books.create_index("category", name="idx_category")
    await books.create_index("rating", name="idx_rating")
    await books.create_index("price_incl_tax", name="idx_price")
    await books.create_index("status", name="idx_status")
    await books.create_index([("last_crawled_at", -1)], name="idx_last_crawled")

    change_log = db["change_log"]
    await change_log.create_index([("detected_at", -1)], name="idx_detected_at")
    await change_log.create_index("book_id", name="idx_change_book_id")
    await change_log.create_index("change_type", name="idx_change_type")

    checkpoints = db[get_settings().checkpoint_collection]
    await checkpoints.create_index("run_id", unique=True, name="uniq_run_id")

    logger.info("MongoDB indexes ensured on database '%s'", db.name)


async def close_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None
