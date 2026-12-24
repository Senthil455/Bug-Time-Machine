"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    """Liveness + configuration summary (no secrets exposed)."""
    db_status = "unknown"
    try:
        from sqlalchemy import text

        from app.database.session import get_engine

        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:  # noqa: BLE001
        db_status = "error"

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "version": "0.1.0",
        "environment": settings.environment,
        "database": db_status,
        "llm_provider": settings.llm_provider,
        "execution_backend": settings.execution_backend,
        "sentry_enabled": settings.sentry_enabled,
    }
