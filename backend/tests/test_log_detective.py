"""Module 2 — Log Detective: parsing, fingerprinting, failure window."""

from __future__ import annotations

from app.tools.change_correlator import extract_stack_locations, failure_keywords
from app.tools.log_detective import LogDetective


def test_ingest_after_log_finds_errors(after_log):
    detective = LogDetective()
    detective.ingest_file(after_log)
    summary = detective.error_summary()

    assert summary["total_lines"] > 20
    assert summary["error_count"] >= 4
    assert summary["distinct_error_fingerprints"] >= 1
    window = summary["failure_window"]
    assert window["first_error_at"] is not None
    assert window["first_error_at"] <= window["last_error_at"]


def test_tracebacks_grouped_into_fingerprints(after_log):
    """Multi-line tracebacks merge into one fingerprint, not one error each."""
    detective = LogDetective()
    detective.ingest_file(after_log)
    summary = detective.error_summary()

    fingerprints = {g["fingerprint"] for g in summary["error_groups"]}
    assert len(fingerprints) == summary["distinct_error_fingerprints"]
    # All repeated failures share a single fingerprint group.
    assert summary["distinct_error_fingerprints"] == 1
    assert summary["error_groups"][0]["count"] == summary["error_count"]


def test_keyerror_detected_with_context(after_log):
    detective = LogDetective()
    detective.ingest_file(after_log)
    summary = detective.error_summary()
    types = {g.get("exception_type") for g in summary["error_groups"]}
    assert "KeyError" in types

    earliest = detective.earliest_error()
    assert earliest is not None
    assert earliest.exception_type == "KeyError"
    assert "mfa_enrolled" in (earliest.message or earliest.exception_message or "")


def test_stack_frames_feed_correlation(after_log):
    detective = LogDetective()
    detective.ingest_file(after_log)
    summary = detective.error_summary()

    locations = extract_stack_locations(summary)
    files = {loc["file"] for loc in locations}
    funcs = {loc["func"] for loc in locations}
    assert "acme_auth/middleware.py" in files
    assert "enforce_mfa_policy" in funcs

    keywords = failure_keywords(summary)
    assert "KeyError" in keywords
    assert "enforce_mfa_policy" in keywords


def test_before_log_has_no_errors(before_log):
    detective = LogDetective()
    detective.ingest_file(before_log)
    summary = detective.error_summary()
    assert summary["error_count"] == 0
    assert summary["distinct_error_fingerprints"] == 0


def test_context_retrieval_is_bounded(after_log):
    detective = LogDetective()
    detective.ingest_file(after_log)
    groups = detective.error_summary()["error_groups"]
    ctx = detective.context_for_fingerprint(groups[0]["fingerprint"], max_chars=500)
    assert isinstance(ctx, str)
    assert len(ctx) <= 500
