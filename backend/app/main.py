"""FastAPI application entrypoint.

Middleware stack (outermost first):
- request ID + structured access logging
- security headers
- CORS (configured origins only)
- rate limiting (per-route dependency where meaningful)

Sentry is initialized at startup when SENTRY_DSN is set; without it the app
runs on local structured logging only.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    experiments,
    health,
    incidents,
    investigations,
    metrics,
    reports,
    repositories,
)
from app.config import settings
from app.database.session import dispose_db, init_db
from app.tracing.sentry import init_sentry
from app.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)

DESCRIPTION = """
BUG TIME MACHINE — Autonomous Software Failure Investigation &
Digital Forensics Platform.

Reconstructs the chronology of software failures, correlates events with
code changes, generates evidence-backed hypotheses and validates them
through controlled reproduction experiments.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging(debug=settings.debug)
    init_sentry()
    await init_db()
    logger.info(
        "app_started",
        extra={
            "event": "startup",
            "environment": settings.environment,
            "llm_provider": settings.llm_provider,
        },
    )
    yield
    await dispose_db()
    logger.info("app_stopped", extra={"event": "shutdown"})


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        description=DESCRIPTION,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    # --- uniform error envelope: {"error": {"code", "message"}} --------------
    @app.exception_handler(HTTPException)
    async def http_exception_handler(  # type: ignore[no-untyped-def]
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and {"code", "message"} <= set(detail):
            error = {"code": str(detail["code"]), "message": str(detail["message"])}
        else:
            error = {"code": "http_error", "message": str(detail)}
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": error},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(  # type: ignore[no-untyped-def]
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        messages = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
            msg = err.get("msg", "invalid")
            messages.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "; ".join(messages)[:1000] or "Invalid request",
                }
            },
        )

    # --- CORS (explicit origins only; credentials never allowed with '*') ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
        max_age=600,
    )

    # --- request ID + access log + security headers -------------------------
    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration = (time.perf_counter() - started) * 1000
            logger.exception(
                "request_failed",
                extra={
                    "request_id": request_id,
                    "event": "request",
                    "path": request.url.path,
                    "duration_ms": round(duration, 2),
                },
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": {"code": "internal_error", "message": "Internal server error"}
                },
                headers={"X-Request-ID": request_id},
            )
        duration = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        if request.url.path.startswith("/api"):
            logger.info(
                "request",
                extra={
                    "request_id": request_id,
                    "event": "request",
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(duration, 2),
                },
            )
        return response

    # --- routes -------------------------------------------------------------
    prefix = settings.api_prefix
    app.include_router(health.router, prefix=prefix)
    app.include_router(incidents.router, prefix=prefix)
    app.include_router(investigations.router, prefix=prefix)
    app.include_router(reports.router, prefix=prefix)
    app.include_router(experiments.router, prefix=prefix)
    app.include_router(repositories.router, prefix=prefix)
    app.include_router(metrics.router, prefix=prefix)

    return app


app = create_app()
