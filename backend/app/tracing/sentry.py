"""Sentry initialization and instrumentation helpers.

Works only when SENTRY_DSN is configured; otherwise all helpers are no-ops
and the application relies on local structured logging.

Sensitive data rules:
- Never capture API keys, tokens, passwords or full raw logs.
- Attach bounded, sanitized context only.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

_initialized = False

# Fields that must never be attached to telemetry.
_FORBIDDEN_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "password",
    "secret",
    "token",
    "llm_api_key",
    "sentry_dsn",
}


def init_sentry() -> None:
    """Initialize the Sentry SDK if a DSN is configured."""
    global _initialized
    if _initialized or not settings.sentry_enabled:
        if not settings.sentry_enabled:
            logger.info("sentry_disabled_using_local_logging")
        _initialized = True
        return
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.effective_sentry_environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            profiles_sample_rate=settings.sentry_profiles_sample_rate,
            send_default_pii=False,
            # Scrub common sensitive headers/bodies.
            before_send=_before_send,
            enable_tracing=True,
        )
        _initialized = True
        logger.info(
            "sentry_initialized",
            extra={"event": "sentry_init", "environment": settings.effective_sentry_environment},
        )
    except Exception as exc:  # noqa: BLE001 - telemetry must never break the app
        logger.warning("sentry_init_failed: %s", exc)


def _before_send(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    """Strip forbidden keys recursively before an event leaves the process."""
    _scrub(event)
    return event


def _scrub(obj: Any) -> None:
    if isinstance(obj, dict):
        for key in list(obj.keys()):
            if str(key).lower() in _FORBIDDEN_KEYS:
                obj[key] = "[REDACTED]"
            else:
                _scrub(obj[key])
    elif isinstance(obj, list):
        for item in obj:
            _scrub(item)


def capture_exception(exc: BaseException, context: dict[str, Any] | None = None) -> None:
    if not settings.sentry_enabled:
        logger.error("unhandled_exception: %s", exc, exc_info=True)
        return
    try:
        import sentry_sdk

        if context:
            safe = {k: v for k, v in context.items() if str(k).lower() not in _FORBIDDEN_KEYS}
            sentry_sdk.set_context("investigation", safe)
        sentry_sdk.capture_exception(exc)
    except Exception:
        logger.error("sentry_capture_failed: %s", exc, exc_info=True)


@contextmanager
def sentry_span(op: str, description: str = "", **tags: Any) -> Iterator[None]:
    """Context manager creating a Sentry span when tracing is enabled.

    Yields nothing; spans nest automatically under the active transaction.
    """
    if not settings.sentry_enabled:
        yield
        return
    try:
        import sentry_sdk

        with sentry_sdk.start_span(op=op, description=description) as span:
            for k, v in tags.items():
                if str(k).lower() not in _FORBIDDEN_KEYS:
                    span.set_tag(k, str(v))
            yield
    except Exception:  # noqa: BLE001 - never break the workflow for telemetry
        yield


def add_breadcrumb(message: str, category: str = "investigation", **data: Any) -> None:
    if not settings.sentry_enabled:
        return
    try:
        import sentry_sdk

        safe = {k: v for k, v in data.items() if str(k).lower() not in _FORBIDDEN_KEYS}
        sentry_sdk.add_breadcrumb(message=message[:500], category=category, data=safe)
    except Exception as exc:  # noqa: BLE001
        logger.debug("sentry_breadcrumb_failed: %s", exc)
