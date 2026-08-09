"""Shared FastAPI dependencies used across routers."""
from __future__ import annotations

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongodb import get_database


def get_db() -> AsyncIOMotorDatabase:
    """FastAPI dependency yielding the shared Motor database handle."""
    return get_database()
