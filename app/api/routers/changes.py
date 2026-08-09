"""``/changes`` endpoint: recent change-log entries (new books, price/availability updates, removals)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.api.deps import get_db
from app.api.rate_limiter import enforce_rate_limit
from app.config import Settings, get_settings
from app.db.repository import ChangeLogRepository
from app.models.change import ChangeLogEntry, ChangeType

router = APIRouter(prefix="/changes", tags=["changes"], dependencies=[Depends(enforce_rate_limit)])


class PaginatedChanges(BaseModel):
    items: list[ChangeLogEntry]
    total: int
    page: int
    page_size: int
    total_pages: int


@router.get("", response_model=PaginatedChanges, summary="View recent detected changes")
async def list_changes(
    since: Optional[datetime] = Query(None, description="Only include changes detected at/after this ISO timestamp"),
    change_type: Optional[ChangeType] = Query(None, description="Filter by change type"),
    page: int = Query(1, ge=1),
    page_size: Optional[int] = Query(None, ge=1),
    db: AsyncIOMotorDatabase = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedChanges:
    effective_page_size = min(page_size or settings.api_default_page_size, settings.api_max_page_size)
    repo = ChangeLogRepository(db)
    docs, total = await repo.recent(
        since=since,
        change_type=change_type.value if change_type else None,
        skip=(page - 1) * effective_page_size,
        limit=effective_page_size,
    )
    total_pages = max(1, -(-total // effective_page_size)) if total else 1
    return PaginatedChanges(
        items=[ChangeLogEntry(**{**doc, "_id": str(doc["_id"])}) for doc in docs],
        total=total,
        page=page,
        page_size=effective_page_size,
        total_pages=total_pages,
    )
