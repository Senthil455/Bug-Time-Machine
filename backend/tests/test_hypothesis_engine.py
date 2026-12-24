"""Module 4 — Hypothesis Engine: deterministic generation + experiment updates."""

from __future__ import annotations

from app.tools.hypothesis_engine import HypothesisEngine


def _correlation(top_sha: str = "a" * 40) -> dict:
    return {
        "insufficient_evidence": False,
        "top_candidate": {
            "sha": top_sha,
            "short_sha": top_sha[:12],
            "subject": "fix login regression",
            "score": 0.67,
            "explanation": "diff touches files in failure stack",
            "matched_files": ["acme_auth/middleware.py"],
            "matched_symbols": ["enforce_mfa_policy"],
        },
        "candidates": [
            {"sha": top_sha, "short_sha": top_sha[:12], "score": 0.67, "signals": {}},
            {"sha": "b" * 40, "short_sha": "b" * 12, "score": 0.0, "signals": {}},
        ],
        "conclusion": "candidate found",
    }


def _inputs(**overrides):
    base = dict(
        incident={"title": "login 500s", "description": "boom"},
        log_summary={
            "error_count": 9,
            "distinct_error_fingerprints": 1,
            "failure_window": {"first_error_at": "2026-02-05T14:00:08+00:00"},
        },
        correlation=_correlation(),
        last_known_working={"short_sha": "4a95035ba777"},
        first_failing={"short_sha": "42b89d68143a"},
        repo_available=True,
    )
    base.update(overrides)
    return base


def test_generates_ranked_hypotheses():
    engine = HypothesisEngine()
    hypotheses = engine.generate(**_inputs())

    assert hypotheses
    assert [h["rank"] for h in hypotheses] == list(range(1, len(hypotheses) + 1))
    h1 = hypotheses[0]
    assert h1["hypothesis_id"] == "H1"
    assert h1["suspected_commit"] == "a" * 40
    assert h1["suspected_file"] == "acme_auth/middleware.py"
    assert h1["suspected_function"] == "enforce_mfa_policy"
    assert h1["supporting_evidence"], "must cite evidence"
    assert 0 < h1["confidence"] <= 0.90  # capped until validated
    assert h1["confidence_basis"] == "heuristic"
    assert h1["experiment_result"] is None


def test_keeps_competing_hypotheses():
    engine = HypothesisEngine()
    hypotheses = engine.generate(**_inputs())
    ids = [h["hypothesis_id"] for h in hypotheses]
    assert "H2" in ids  # earlier change
    assert "H3" in ids  # environmental cause


def test_insufficient_evidence_never_names_a_culprit():
    engine = HypothesisEngine()
    hypotheses = engine.generate(
        **_inputs(correlation=None, log_summary=None, repo_available=False)
    )
    assert len(hypotheses) == 1
    h = hypotheses[0]
    assert h["suspected_commit"] is None
    assert h["confidence"] == 0.0
    assert "INSUFFICIENT EVIDENCE" in h["description"]


def test_experiment_validation_promotes_confidence():
    engine = HypothesisEngine()
    h1 = engine.generate(**_inputs())[0]

    validated = engine.apply_experiment_result(
        h1, {"reproduction": "reproduces", "revision_a": "a" * 40, "revision_b": "c" * 40}
    )
    assert validated["status"] == "Validated"
    assert validated["confidence_basis"] == "validated"
    assert validated["confidence"] >= h1["confidence"]

    rejected = engine.apply_experiment_result(h1, {"reproduction": "passes_both"})
    assert rejected["status"] == "Rejected"

    inconclusive = engine.apply_experiment_result(h1, {"reproduction": "inconclusive"})
    assert inconclusive["status"] == "Inconclusive"


def test_mock_llm_provider_does_not_fabricate_narratives():
    """With the default mock provider, descriptions stay deterministic."""
    from app.llm import get_llm

    engine = HypothesisEngine(llm=get_llm())
    hypotheses = engine.generate(**_inputs(mode="optimized"))
    for h in hypotheses:
        assert "MOCK_RESPONSE" not in h["description"]
