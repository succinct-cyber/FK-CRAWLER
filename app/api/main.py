"""FastAPI application entry point.

Run locally with::

    uvicorn app.api.main:app --reload

Interactive docs (Swagger UI) are available at ``/docs`` once running; every
protected endpoint requires an ``X-API-Key`` header, which Swagger's
"Authorize" button lets you supply once for the whole session.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.routers import books, changes
from app.config import get_settings
from app.db.mongodb import close_client, ensure_indexes
from app.logging_config import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    await ensure_indexes()
    logger.info("API startup complete")
    yield
    await close_client()
    logger.info("API shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        description=(
            "Read-only REST API serving book data crawled from "
            "https://books.toscrape.com, with filtering, pagination and a "
            "change-history feed. All endpoints require an `X-API-Key` header."
        ),
        version="1.0.0",
        lifespan=lifespan,
        dependencies=[],  # per-router auth (see routers) rather than global, so /health stays public
    )

    app.include_router(books.router)
    app.include_router(changes.router)

    @app.get("/health", tags=["meta"], summary="Liveness probe (no auth required)")
    async def health() -> dict:
        return {"status": "ok"}

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled exception while serving request: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

    return app


app = create_app()

__all__ = ["app", "create_app"]
