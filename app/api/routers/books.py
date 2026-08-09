"""``/books`` endpoints: filtered/paginated listing and single-book lookup."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.api.deps import get_db
from app.api.rate_limiter import enforce_rate_limit
from app.config import Settings, get_settings
from app.db.repository import BookRepository
from app.models.book import BookOut, PaginatedBooks

router = APIRouter(prefix="/books", tags=["books"], dependencies=[Depends(enforce_rate_limit)])


@router.get("", response_model=PaginatedBooks, summary="List books with filtering, sorting and pagination")
async def list_books(
    category: Optional[str] = Query(None, description="Filter by category (case-insensitive, exact match)"),
    min_price: Optional[float] = Query(None, ge=0, description="Minimum price (incl. tax)"),
    max_price: Optional[float] = Query(None, ge=0, description="Maximum price (incl. tax)"),
    rating: Optional[int] = Query(None, ge=1, le=5, description="Exact star rating (1-5)"),
    sort_by: Optional[Literal["rating", "price", "reviews"]] = Query(None, description="Sort field"),
    page: int = Query(1, ge=1, description="1-indexed page number"),
    page_size: Optional[int] = Query(None, ge=1, description="Items per page"),
    db: AsyncIOMotorDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedBooks:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="min_price cannot be greater than max_price"
        )

    effective_page_size = min(page_size or settings.api_default_page_size, settings.api_max_page_size)
    repo = BookRepository(db)
    docs, total = await repo.find(
        category=category,
        min_price=min_price,
        max_price=max_price,
        rating=rating,
        sort_by=sort_by,
        skip=(page - 1) * effective_page_size,
        limit=effective_page_size,
    )

    total_pages = max(1, -(-total // effective_page_size)) if total else 1
    return PaginatedBooks(
        items=[BookOut.from_record(doc) for doc in docs],
        total=total,
        page=page,
        page_size=effective_page_size,
        total_pages=total_pages,
    )


@router.get("/{book_id}", response_model=BookOut, summary="Get full details for a single book")
async def get_book(book_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> BookOut:
    repo = BookRepository(db)
    doc = await repo.get_by_id(book_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Book '{book_id}' not found")
    return BookOut.from_record(doc)
