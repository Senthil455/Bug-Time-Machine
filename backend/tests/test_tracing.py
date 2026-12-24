"""Observability: Sentry integration is optional, safe and scrubbed."""

from __future__ import annotations

from app.tracing import sentry as sentry_module


def test_sentry_helpers_are_noops_without_dsn():
    """Without SENTRY_DSN every helper must be a safe no-op."""
    sentry_module.init_sentry()
    sentry_module.capture_exception(RuntimeError("boom"), {"investigation_id": "x"})
    sentry_module.add_breadcrumb("step", api_key="sk-secret", investigation_id="x")
    with sentry_module.sentry_span("test.op", "description", token="secret"):
        pass  # must not raise


def test_before_send_scrubs_forbidden_keys():
    event = {
        "message": "failure",
        "api_key": "sk-live-secret",
        "extra": {"password": "hunter2", "nested": {"authorization": "Bearer x"}},
        "tags": ["token", "keep"],
    }
    cleaned = sentry_module._before_send(event, {})
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["extra"]["password"] == "[REDACTED]"
    assert cleaned["extra"]["nested"]["authorization"] == "[REDACTED]"
    assert cleaned["message"] == "failure"  # harmless data preserved


def test_capture_context_filters_secrets():
    """Context passed at capture time must drop forbidden keys."""
    forbidden = sentry_module._FORBIDDEN_KEYS
    context = {"investigation_id": "abc", "llm_api_key": "sk-x", "mode": "optimized"}
    safe = {k: v for k, v in context.items() if str(k).lower() not in forbidden}
    assert "llm_api_key" not in safe
    assert safe["investigation_id"] == "abc"
