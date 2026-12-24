"""End-to-end: the full LangGraph investigation against the sample dataset.

This is the acceptance test for the whole pipeline: given the incident,
logs and repository, the agent must identify the ground-truth commit,
validate it with a real reproduction experiment, and produce a structured
report that distinguishes facts from hypotheses.
"""

from __future__ import annotations

import pytest

from app.agent.investigator import run_sync_for_tests

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def investigation(sample_incident, ground_truth):
    incident = dict(sample_incident)
    incident["id"] = "inc-e2e"
    incident["log_artifact_path"] = incident["log_files"]["after"]
    config = {
        "mode": "optimized",
        "authorize_experiments": True,
        "test_command": "python -m pytest -q tests/",
    }
    return run_sync_for_tests(incident, config)


def test_investigation_completes_without_error(investigation):
    assert investigation.get("error") is None
    assert investigation["stage"] == "final_report"


def test_identifies_ground_truth_commit(investigation, ground_truth):
    top = investigation["hypotheses"][0]
    assert top["suspected_commit"] == ground_truth["expected_suspect_sha"]
    assert top["suspected_file"] == ground_truth["expected_suspect_file"]
    assert top["suspected_function"] == ground_truth["expected_suspect_function"]


def test_hypothesis_validated_by_experiment(investigation, ground_truth):
    top = investigation["hypotheses"][0]
    assert top["status"] == "Validated"
    assert top["confidence_basis"] == "validated"

    experiments = investigation["experiment_results"]
    assert experiments, "authorized investigation must run an experiment"
    assert experiments[0]["reproduction"] == "reproduces"
    assert experiments[0]["repository_untouched"] is True


def test_competing_hypotheses_retained(investigation):
    ids = [h["hypothesis_id"] for h in investigation["hypotheses"]]
    assert len(ids) >= 2, "multiple hypotheses must be kept"
    # Only the experimentally validated one may be 'Validated'.
    validated = [h for h in investigation["hypotheses"] if h["status"] == "Validated"]
    assert len(validated) == 1
    assert validated[0]["hypothesis_id"] == "H1"


def test_report_structure(investigation):
    report = investigation["report"]
    assert report is not None
    for section in (
        "executive_summary",
        "incident",
        "timeline",
        "ranked_hypotheses",
        "supporting_evidence",
        "reproduction_experiments",
        "final_conclusion",
        "remaining_uncertainty",
        "recommended_next_steps",
    ):
        assert section in report, f"missing report section: {section}"
    assert "MOCK_RESPONSE" not in report["executive_summary"]
    assert report["scope"]["commits_analyzed"] == 6


def test_evidence_has_origins(investigation):
    evidence = investigation["evidence"]
    assert evidence
    for item in evidence:
        assert item["kind"] in {
            "verified_fact",
            "observed_event",
            "correlation",
            "hypothesis",
            "validated",
        }
        assert item["source"]
        assert item["summary"]


def test_progress_events_emitted(investigation):
    stages = [e[0] for e in investigation["_events"]]
    for expected in (
        "incident_intake",
        "repository_inspection",
        "log_investigation",
        "timeline_reconstruction",
        "change_correlation",
        "hypothesis_generation",
        "controlled_reproduction",
        "final_report",
    ):
        assert expected in stages, f"missing stage event: {expected}"


def test_counters_are_bounded(investigation):
    counters = investigation["counters"]
    assert counters["model_calls"] <= 25
    assert counters["tool_calls"] <= 120
    assert counters["wall_seconds"] > 0
