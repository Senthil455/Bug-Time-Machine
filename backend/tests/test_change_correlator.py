"""Module 3 — Change Correlator: explainable scoring against ground truth."""

from __future__ import annotations

from datetime import datetime

from app.tools.change_correlator import (
    ChangeCorrelator,
    extract_stack_locations,
    failure_keywords,
)
from app.tools.git_archaeologist import GitArchaeologist, extract_symbols_from_diff
from app.tools.log_detective import LogDetective


def _setup(sample_repo, after_log, ground_truth):
    ga = GitArchaeologist(sample_repo, use_cache=False)
    history = ga.commit_history(limit=100)

    detective = LogDetective()
    detective.ingest_file(after_log)
    summary = detective.error_summary()

    # Extract symbols only for the boundary candidates (as the agent does).
    symbols = {}
    for c in history:
        diff = ga.commit_diff(c["sha"], max_chars=8_000)["raw_diff"]
        syms = extract_symbols_from_diff(diff)
        symbols[c["sha"]] = {"symbols": syms["functions"] | syms["classes"]}

    window = summary["failure_window"]
    correlator = ChangeCorrelator(
        history,
        failure_first_seen=datetime.fromisoformat(window["first_error_at"]),
        stack_locations=extract_stack_locations(summary),
        error_keywords=failure_keywords(summary),
        failing_files=[s["file"] for s in extract_stack_locations(summary)],
        changed_functions_by_sha=symbols,
    )
    return correlator, summary


def test_top_candidate_matches_ground_truth(sample_repo, after_log, ground_truth):
    correlator, _ = _setup(sample_repo, after_log, ground_truth)
    result = correlator.correlate(limit=10)

    top = result["top_candidate"]
    assert top is not None
    assert top["sha"] == ground_truth["expected_suspect_sha"]
    assert result["insufficient_evidence"] is False
    # Signals must be present and explainable.
    assert top["signals"]["stack_overlap"] > 0 or top["signals"]["file_overlap"] > 0
    assert top["explanation"]


def test_unrelated_commits_marked_insufficient(sample_repo, after_log, ground_truth):
    correlator, _ = _setup(sample_repo, after_log, ground_truth)
    result = correlator.correlate(limit=10)

    by_sha = {c["sha"]: c for c in result["candidates"]}
    for sha in ground_truth["unrelated_commits"]:
        if sha in by_sha:
            assert by_sha[sha]["evidence_sufficient"] is False
            assert by_sha[sha]["score"] < 0.25


def test_methodology_is_documented(sample_repo, after_log, ground_truth):
    correlator, _ = _setup(sample_repo, after_log, ground_truth)
    result = correlator.correlate(limit=5)
    method = result["methodology"]
    assert isinstance(method, dict) and method
    # Every candidate carries a numeric score and a breakdown of signals.
    for cand in result["candidates"]:
        assert isinstance(cand["score"], (int, float))
        assert isinstance(cand["signals"], dict)


def test_explanation_is_readable_and_deduplicated(sample_repo, after_log, ground_truth):
    """The explanation must not repeat the same file name multiple times."""
    correlator, _ = _setup(sample_repo, after_log, ground_truth)
    result = correlator.correlate(limit=5)
    top = result["top_candidate"]

    assert (
        "diff touches files in the failure stack trace (acme_auth/middleware.py)"
        in top["explanation"]
    )
    # No tripled file names anywhere in the explanation.
    for token in ("acme_auth/middleware.py", "enforce_mfa_policy"):
        assert top["explanation"].count(token) == 1


def test_no_evidence_means_insufficient(sample_repo, ground_truth):
    """Without stack/timing evidence the correlator must not name a culprit."""
    ga = GitArchaeologist(sample_repo, use_cache=False)
    history = ga.commit_history(limit=100)
    result = ChangeCorrelator(history).correlate(limit=10)
    assert result["insufficient_evidence"] is True
    top = result.get("top_candidate")
    if top is not None:
        assert top["score"] < 0.25
