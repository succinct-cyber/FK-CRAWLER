"""Schemas for the change log collection populated by the scheduler's
change-detection pass (see app/scheduler/change_detector.py).
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Optional

from pydantic import BaseModel, Field


class ChangeType(str, Enum):
    NEW_BOOK = "new_book"
    FIELD_UPDATED = "field_updated"
    REMOVED = "removed"


class ChangeLogEntry(BaseModel):
    id: Annotated[Optional[str], Field(alias="_id")] = None
    book_id: str
    title: str
    change_type: ChangeType
    field: Annotated[Optional[str], Field(description="Field name for FIELD_UPDATED entries")] = None
    old_value: Optional[Any] = None
    new_value: Optional[Any] = None
    detected_at: datetime

    model_config = ConfigDict(populate_by_name=True)


class ChangeReportSummary(BaseModel):
    """Aggregate summary returned/exported at the end of a scheduler run."""

    run_started_at: datetime
    run_finished_at: datetime
    books_scanned: int
    new_books: int
    updated_books: int
    removed_books: int
    errors: int
    report_path: Optional[str] = None
