"""Shared API dependencies: sessions, auth, rate limiting, request IDs."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]

# --- authentication -----------------------------------------------------------

async def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> str:
    """API-key auth. Disabled when AUTH_ENABLED=false (local development)."""
    if not settings.auth_enabled:
        return "anonymous"
    valid = settings.api_key_list
    if not valid:
        # Auth enabled but no keys configured => deny all (fail closed).
        raise HTTPException(
            status_code=403,
            detail={"code": "auth_misconfigured", "message": "No API keys configured"},
        )
    if not x_api_key or not any(secrets.compare_digest(x_api_key, k) for k in valid):
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "Invalid or missing API key"},
        )
    return "api-key-user"


AuthDep = Annotated[str, Depends(require_api_key)]

# --- rate limiting (per-process sliding window) --------------------------------

_buckets: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(request: Request) -> None:
    """Sliding-window rate limiter keyed by client IP."""
    limit = settings.rate_limit_per_minute
    if limit <= 0:
        return
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = _buckets[client]
    while window and now - window[0] > 60.0:
        window.popleft()
    if len(window) >= limit:
        raise HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "message": f"Limit {limit}/minute exceeded"},
        )
    window.append(now)
