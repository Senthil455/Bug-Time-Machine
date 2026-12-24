"""LangGraph investigation state.

The state is a plain, JSON-serializable TypedDict so it can be checkpointed
and persisted. Nodes are deterministic tools where possible; the LLM is
used only for interpretation and narrative.
"""

from __future__ import annotations

from typing import Any, NotRequired, TypedDict


class InvestigationState(TypedDict, total=False):
    # Input
    incident: dict[str, Any]
    config: dict[str, Any]  # mode: baseline|optimized, authorize_experiments, test_command...

    # Repository inspection
    repo_path: NotRequired[str | None]
    repo_meta: NotRequired[dict[str, Any] | None]
    history: NotRequired[list[dict[str, Any]]]
    last_known_working: NotRequired[dict[str, Any] | None]
    first_failing: NotRequired[dict[str, Any] | None]

    # Log investigation
    log_summary: NotRequired[dict[str, Any] | None]

    # Analysis
    timeline: NotRequired[list[dict[str, Any]]]
    correlation: NotRequired[dict[str, Any] | None]
    hypotheses: NotRequired[list[dict[str, Any]]]
    experiment_plans: NotRequired[list[dict[str, Any]]]
    experiment_results: NotRequired[list[dict[str, Any]]]
    evidence: NotRequired[list[dict[str, Any]]]

    # Output
    report: NotRequired[dict[str, Any] | None]
    limitations: NotRequired[list[str]]
    error: NotRequired[str | None]

    # Runtime bookkeeping
    stage: NotRequired[str]
    cancelled: NotRequired[bool]
    counters: NotRequired[dict[str, int]]  # model_calls, tool_calls, iterations


def initial_state(incident: dict[str, Any], config: dict[str, Any]) -> InvestigationState:
    return {
        "incident": incident,
        "config": config,
        "repo_path": None,
        "repo_meta": None,
        "history": [],
        "last_known_working": None,
        "first_failing": None,
        "log_summary": None,
        "timeline": [],
        "correlation": None,
        "hypotheses": [],
        "experiment_plans": [],
        "experiment_results": [],
        "evidence": [],
        "report": None,
        "limitations": [],
        "error": None,
        "stage": "start",
        "cancelled": False,
        "counters": {"model_calls": 0, "tool_calls": 0, "iterations": 0},
    }
