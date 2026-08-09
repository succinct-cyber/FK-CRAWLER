"""API key authentication.

Keys are provided out-of-band via the ``X-API-Key`` header and checked
against ``settings.api_keys`` (loaded from the environment - never
hardcoded, never logged). Comparison uses ``secrets.compare_digest`` to
avoid leaking key validity via timing side-channels.
"""
from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import Settings, get_settings

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _is_valid_key(candidate: str, valid_keys: list[str]) -> bool:
    return any(secrets.compare_digest(candidate, valid) for valid in valid_keys)


async def require_api_key(
    api_key: str | None = Security(_api_key_header),
    settings: Settings = Depends(get_settings),
) -> str:
    """FastAPI dependency enforcing API-key auth on protected routes.

    Returns the validated key (used downstream as the rate-limiter's
    partition key) or raises ``401``.
    """
    if not settings.api_keys:
        # Fail closed: an empty key list means auth is mis-configured, not
        # that auth is disabled.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured on this server",
        )

    if not api_key or not _is_valid_key(api_key, settings.api_keys):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key",
            headers={"WWW-Authenticate": "API-Key"},
        )
    return api_key
