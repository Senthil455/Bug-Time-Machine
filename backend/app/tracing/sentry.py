"""Sentry initialization and instrumentation helpers.

Works only when SENTRY_DSN is configured; otherwise all helpers are no-ops
and the application relies on local structured logging.

Sensitive data rules:
- Never capture API keys, tokens, passwords or full raw logs.
- Attach bounded, sanitized context only.

Agent Tracing (Sentry AI Agents dashboard):
- `set_conversation_id` binds the investigation id to the active scope;
  the SDK then stamps `gen_ai.conversation.id` on every gen_ai span it
  records (manual spans AND the auto LangGraph integration's span), so the
  Conversations view groups one investigation's turns together.
- `chat_span`  -> gen_ai.chat span per model call, with token usage.
- `tool_span`  -> gen_ai.execute_tool span per forensic tool call.
The auto LangGraph integration supplies the gen_ai.invoke_agent span for
the graph run itself.
"""

from __future__ import annotations

import json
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

# Bound span payloads so traces stay small and readable.
_MAX_MESSAGE_CHARS = 4_000
_MAX_ATTRIBUTE_CHARS = 8_000


def _bounded(text: str, limit: int = _MAX_ATTRIBUTE_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"...[truncated {len(text) - limit} chars]"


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

        # NOTE: sentry-sdk 3.x removed `enable_tracing`, `send_default_pii`
        # and `profiles_sample_rate`; passing them raises TypeError and the
        # SDK would silently never initialize. Tracing is controlled by
        # traces_sample_rate alone, and PII is off unless send_default_pii
        # semantics are explicitly requested via data_collection.
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.effective_sentry_environment,
            traces_sample_rate=settings.sentry_traces_sample_rate,
            # Collect gen_ai request/response messages for AI agent views.
            data_collection={"gen_ai": {"inputs": True, "outputs": True}},
            # Scrub common sensitive headers/bodies.
            before_send=_before_send,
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

    Yields nothing; spans nest automatically under the active span.
    sentry-sdk 3.x: spans take `name` + `attributes` (no op=/description=
    kwargs, no set_tag); the op lives in the `sentry.op` attribute.
    """
    if not settings.sentry_enabled:
        yield
        return
    # Only guard span creation: a caller exception must propagate through
    # the span (closing it) instead of being caught here.
    try:
        import sentry_sdk

        attributes: dict[str, Any] = {"sentry.op": op}
        for k, v in tags.items():
            if str(k).lower() not in _FORBIDDEN_KEYS:
                attributes[str(k)] = str(v)
        cm = sentry_sdk.start_span(name=description or op, attributes=attributes)
    except Exception:  # noqa: BLE001 - never break the workflow for telemetry
        yield
        return
    with cm:
        yield


class _NullSpan:
    """Stand-in returned when tracing is disabled (safe to set attrs on)."""

    def set_attribute(self, _key: str, _value: Any) -> None:
        return None

    def __enter__(self) -> _NullSpan:
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False


_NULL_SPAN = _NullSpan()


def set_conversation_id(conversation_id: str) -> None:
    """Bind the investigation id to the active scope.

    Every gen_ai span recorded from this context (manual spans and the
    auto LangGraph integration's invoke_agent span) receives
    `gen_ai.conversation.id`, which the Sentry Conversations view groups by.
    """
    if not settings.sentry_enabled:
        return
    try:
        from sentry_sdk.ai.utils import set_conversation_id as _sdk_set

        _sdk_set(conversation_id)
    except Exception as exc:  # noqa: BLE001
        logger.debug("set_conversation_id_failed: %s", exc)


def remove_conversation_id() -> None:
    if not settings.sentry_enabled:
        return
    try:
        import sentry_sdk

        sentry_sdk.get_current_scope().remove_conversation_id()
    except Exception as exc:  # noqa: BLE001
        logger.debug("remove_conversation_id_failed: %s", exc)


@contextmanager
def chat_span(
    model: str,
    provider: str,
    *,
    json_mode: bool = False,
    messages: list[dict[str, str]] | None = None,
) -> Iterator[Any]:
    """gen_ai.chat span around one model call.

    Yields a span (or a null stand-in) so the caller can attach the real
    token usage from the provider response — token counts are never
    fabricated when the provider does not report them.
    """
    if not settings.sentry_enabled:
        yield _NULL_SPAN
        return
    try:
        import sentry_sdk

        attributes: dict[str, Any] = {
            "sentry.op": "gen_ai.chat",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": provider,
            # `gen_ai.model.name` is what Sentry's Models/Agent-Tracing
            # dashboards group and cost-break by; request/response.model
            # alone shows up as "unknown model" there.
            "gen_ai.model.name": model,
            "gen_ai.request.model": model,
        }
        if json_mode:
            attributes["gen_ai.request.response_format"] = "json_object"
        if messages:
            payload = [
                {
                    "role": m.get("role", ""),
                    "content": _bounded(str(m.get("content", "")), _MAX_MESSAGE_CHARS),
                }
                for m in messages[:20]
            ]
            attributes["gen_ai.input.messages"] = json.dumps(payload, ensure_ascii=False)
        cm = sentry_sdk.start_span(name=f"chat {model}", attributes=attributes)
    except Exception:  # noqa: BLE001 - telemetry must never break the app
        yield _NULL_SPAN
        return
    with cm as span:
        yield span


@contextmanager
def tool_span(tool_name: str) -> Iterator[Any]:
    """gen_ai.execute_tool span around one forensic tool invocation."""
    if not settings.sentry_enabled:
        yield _NULL_SPAN
        return
    try:
        import sentry_sdk

        cm = sentry_sdk.start_span(
            name=f"execute_tool {tool_name}",
            attributes={
                "sentry.op": "gen_ai.execute_tool",
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": tool_name,
            },
        )
    except Exception:  # noqa: BLE001
        yield _NULL_SPAN
        return
    with cm as span:
        yield span


def record_chat_response(
    span: Any,
    *,
    model: str,
    content: str,
    input_tokens: int | None,
    output_tokens: int | None,
    total_tokens: int | None,
) -> None:
    """Attach provider-reported usage and output to a chat span.

    Missing usage (None) stays missing — never fabricated.
    """
    try:
        span.set_attribute("gen_ai.response.model", model)
        if input_tokens is not None:
            span.set_attribute("gen_ai.usage.input_tokens", int(input_tokens))
        if output_tokens is not None:
            span.set_attribute("gen_ai.usage.output_tokens", int(output_tokens))
        if total_tokens is not None:
            span.set_attribute("gen_ai.usage.total_tokens", int(total_tokens))
        output = [{"role": "assistant", "content": _bounded(content, _MAX_MESSAGE_CHARS)}]
        span.set_attribute("gen_ai.output.messages", json.dumps(output, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        logger.debug("record_chat_response_failed: %s", exc)


def add_breadcrumb(message: str, category: str = "investigation", **data: Any) -> None:
    if not settings.sentry_enabled:
        return
    try:
        import sentry_sdk

        safe = {k: v for k, v in data.items() if str(k).lower() not in _FORBIDDEN_KEYS}
        sentry_sdk.add_breadcrumb(message=message[:500], category=category, data=safe)
    except Exception as exc:  # noqa: BLE001
        logger.debug("sentry_breadcrumb_failed: %s", exc)
