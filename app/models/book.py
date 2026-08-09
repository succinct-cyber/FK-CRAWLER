"""Pydantic schemas describing a Book at each stage of its lifecycle:

    RawBookPage   -> as freshly scraped, before we know if it's new/changed
    BookRecord    -> the canonical document persisted in MongoDB
    BookOut       -> the shape returned by the public API

Keeping these as separate models (rather than one "do everything" class)
means validation rules stay specific to the stage they apply to, and the API
layer never accidentally leaks internal-only fields (raw_html_path,
content_hash, checkpoint bookkeeping, ...).
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.utils.hashing import content_fingerprint, stable_id


class CrawlStatus(str, Enum):
    """Lifecycle status of a crawled record."""

    OK = "ok"
    PARSE_ERROR = "parse_error"
    FETCH_ERROR = "fetch_error"
    REMOVED = "removed"  # previously seen, no longer found on the site


class RawBookPage(BaseModel):
    """What the parser extracts from a single book detail page.

    This is intentionally the *only* place raw HTML strings are coerced
    into typed values, so every downstream consumer can trust the types.
    """

    model_config = ConfigDict(populate_by_name=True)
    title: str = Field(..., min_length=1, max_length=500)
    description: str = Field("", description="Product description; may be empty on the source site")
    category: str = Field(..., min_length=1)
    price_excl_tax: float = Field(..., ge=0)
    price_incl_tax: float = Field(..., ge=0)
    tax: float = Field(0.0, ge=0)
    availability_raw: str = Field("", description="Raw availability text, e.g. 'In stock (22 available)'")
    available_count: int = Field(0, ge=0)
    in_stock: bool = True
    num_reviews: int = Field(0, ge=0)
    rating: int = Field(0, ge=0, le=5)
    image_url: str
    source_url: str
    upc: Optional[str] = Field(None, description="Universal Product Code, used as a natural key when present")

    @field_validator("title", "category", "availability_raw", mode="before")
    @classmethod
    def _strip_whitespace(cls, value: object) -> object:
        if isinstance(value, str):
            return " ".join(value.split())
        return value

    @field_validator("price_incl_tax")
    @classmethod
    def _incl_not_below_excl(cls, incl: float, info) -> float:  # noqa: ANN001 - pydantic ValidationInfo
        excl = info.data.get("price_excl_tax")
        if excl is not None and incl < excl - 1e-6:
            raise ValueError("price_incl_tax cannot be lower than price_excl_tax")
        return incl

    @property
    def fingerprint_fields(self) -> dict:
        """The subset of fields whose change should trigger a change-log entry."""
        return {
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "price_excl_tax": round(self.price_excl_tax, 2),
            "price_incl_tax": round(self.price_incl_tax, 2),
            "available_count": self.available_count,
            "in_stock": self.in_stock,
            "num_reviews": self.num_reviews,
            "rating": self.rating,
        }


class BookRecord(BaseModel):
    """Canonical MongoDB document for a book.

    ``id`` doubles as the Mongo ``_id`` (deterministic hash of source_url),
    giving us natural deduplication: re-crawling the same book always
    upserts the same document instead of creating duplicates.
    """

    model_config = ConfigDict(populate_by_name=True)
    id: str = Field(..., alias="_id")
    title: str
    description: str
    category: str
    price_excl_tax: float
    price_incl_tax: float
    tax: float
    availability_raw: str
    available_count: int
    in_stock: bool
    num_reviews: int
    rating: int
    image_url: str
    source_url: str
    upc: Optional[str] = None

    content_hash: str
    status: CrawlStatus = CrawlStatus.OK
    raw_html_path: Optional[str] = None

    first_crawled_at: datetime
    last_crawled_at: datetime
    last_changed_at: datetime

    model_config = ConfigDict(populate_by_name=True)

    @classmethod
    def from_raw(
        cls,
        raw: RawBookPage,
        *,
        now: Optional[datetime] = None,
        raw_html_path: Optional[str] = None,
        first_crawled_at: Optional[datetime] = None,
        last_changed_at: Optional[datetime] = None,
        status: CrawlStatus = CrawlStatus.OK,
    ) -> "BookRecord":
        """Build a ``BookRecord`` from a freshly parsed page.

        This is the single place a new/refreshed persisted record gets
        constructed, keeping id-derivation and hashing logic in one spot.
        """
        now = now or datetime.now(timezone.utc)
        return cls(
            _id=stable_id(raw.source_url),
            content_hash=content_fingerprint(raw.fingerprint_fields),
            status=status,
            raw_html_path=raw_html_path,
            first_crawled_at=first_crawled_at or now,
            last_crawled_at=now,
            last_changed_at=last_changed_at or now,
            **raw.model_dump(),
        )


class BookOut(BaseModel):
    """Public-facing representation returned by the REST API."""

    id: str
    title: str
    description: str
    category: str
    price_excl_tax: float
    price_incl_tax: float
    tax: float
    availability_raw: str
    available_count: int
    in_stock: bool
    num_reviews: int
    rating: int
    image_url: str
    source_url: str
    last_crawled_at: datetime
    last_changed_at: datetime

    @classmethod
    def from_record(cls, record: "BookRecord | dict") -> "BookOut":
        data = record.model_dump() if isinstance(record, BookRecord) else dict(record)
        data.setdefault("id", data.get("_id"))
        return cls(**data)


class PaginatedBooks(BaseModel):
    """Envelope returned by ``GET /books``."""

    items: list[BookOut]
    total: int
    page: int
    page_size: int
    total_pages: int

    @computed_field  # type: ignore[misc]
    @property
    def has_next(self) -> bool:
        return self.page < self.total_pages
