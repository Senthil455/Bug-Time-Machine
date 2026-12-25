"""LangGraph investigation nodes.

Design rules:
- Deterministic tools do the evidence collection; the LLM (when configured)
  only interprets and narrates. With the default mock provider everything
  runs offline and deterministically.
- Every node emits progress events through the shared NodeContext and
  records evidence with pointers back to its origin.
- Nodes enforce shared budgets (model calls / tool calls) and honour the
  cancellation flag by raising InvestigationCancelled.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agent import prompts
from app.agent.state import InvestigationState
from app.llm import LLMClient, LLMError
from app.security.sanitization import prepare_untrusted_for_prompt, scrub_artifact, truncate
from app.tools.change_correlator import (
    ChangeCorrelator,
    extract_stack_locations,
    failure_keywords,
)
from app.tools.git_archaeologist import (
    GitArchaeologist,
    extract_symbols_from_diff,
)
from app.tools.hypothesis_engine import HypothesisEngine
from app.tools.log_detective import LogDetective
from app.tools.reproduction_lab import ReproductionLab
from app.tracing.sentry import tool_span
from app.utils.logging import get_logger

logger = get_logger(__name__)

EmitFn = Callable[..., None]


class InvestigationCancelled(Exception):
    """Raised inside a node when the user cancels the investigation."""


class BudgetExceeded(Exception):
    """Raised when a configured agent budget is exhausted."""


@dataclass
class NodeContext:
    """Shared runtime context injected into every node."""

    emit: EmitFn
    llm: LLMClient
    mode: str = "optimized"  # baseline | optimized
    authorize_experiments: bool = False
    max_model_calls: int = 25
    max_tool_calls: int = 120
    cancel_check: Callable[[], None] = lambda: None  # raises if cancelled
    model_calls: int = 0
    tool_calls: int = 0
    tool_log: list[str] = field(default_factory=list)
    failed_tool_calls: int = 0
    started_at: float = field(default_factory=lambda: datetime.now().timestamp())

    @contextmanager
    def tool(self, name: str) -> Iterator[None]:
        """Account for a tool call and span its execution.

        Must be used as `with ctx.tool("name"):` — the gen_ai.execute_tool
        span then covers exactly the tool work (including early returns).
        """
        self.cancel_check()
        self.tool_calls += 1
        self.tool_log.append(name)
        if self.tool_calls > self.max_tool_calls:
            raise BudgetExceeded(f"tool call budget exceeded ({self.max_tool_calls})")
        self.emit(stage="tool", message=f"tool:{name}", kind="tool", data={"tool": name})
        with tool_span(name):
            yield

    def tool_failed(self, name: str) -> None:
        """Record a tool invocation that could not complete."""
        self.failed_tool_calls += 1
        self.emit(
            stage="tool_error", message=f"tool_failed:{name}", kind="error",
            data={"tool": name},
        )

    def model(self) -> LLMClient:
        self.cancel_check()
        self.model_calls += 1
        if self.model_calls > self.max_model_calls:
            raise BudgetExceeded(f"model call budget exceeded ({self.max_model_calls})")
        return self.llm

    def note_limitation(self, state: InvestigationState, text: str) -> None:
        limitations = state.setdefault("limitations", [])
        if text not in limitations:
            limitations.append(text)
        self.emit(stage=state.get("stage", "note"), message=text, kind="limitation")


def _evidence(
    state: InvestigationState,
    *,
    kind: str,
    source: str,
    summary: str,
    origin: dict[str, Any] | None = None,
    excerpt: str = "",
    occurred_at: str | None = None,
) -> None:
    evidence = state.setdefault("evidence", [])
    evidence.append(
        {
            "kind": kind,
            "source": source,
            "summary": truncate(summary, 1_000),
            "origin": origin or {},
            "excerpt": scrub_artifact(excerpt, 4_000),
            "occurred_at": occurred_at,
        }
    )


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def make_nodes(ctx: NodeContext) -> dict[str, Callable[[InvestigationState], InvestigationState]]:
    """Build the node callables bound to a runtime context."""

    def intake(state: InvestigationState) -> InvestigationState:
        state["stage"] = "incident_intake"
        incident = state["incident"]
        repo = (incident.get("repository_location") or "").strip()
        logs = incident.get("log_artifact_path")
        ctx.emit(stage="incident_intake", message=f"Incident: {incident.get('title', '')}")
        if not repo and not logs:
            state["error"] = (
                "No repository location and no logs provided — there is no evidence "
                "to investigate."
            )
            ctx.emit(stage="incident_intake", message=state["error"], kind="error")
            return state
        if not repo:
            ctx.note_limitation(
                state, "No repository provided — analysis will be log-only; "
                "no commit correlation is possible."
            )
        if not logs:
            ctx.note_limitation(
                state, "No logs provided — failure timing must come from user-provided "
                "revision information."
            )
        _evidence(
            state,
            kind="verified_fact",
            source="incident",
            summary=f"Incident reported: {incident.get('title', '')}",
            origin={"incident_id": incident.get("id")},
            excerpt=incident.get("description", ""),
            occurred_at=incident.get("occurred_at"),
        )
        return state

    def inspect_repository(state: InvestigationState) -> InvestigationState:
        state["stage"] = "repository_inspection"
        repo = (state["incident"].get("repository_location") or "").strip()
        if not repo:
            return state
        with ctx.tool("git_archaeologist"):
            try:
                # Baseline mode disables the query cache deliberately (measured
                # inefficiency, still safe); optimized mode uses it.
                ga = GitArchaeologist(repo, use_cache=(ctx.mode == "optimized"))
                meta = ga.repo_metadata()
                state["repo_path"] = str(ga.path)
                state["repo_meta"] = meta
                history = ga.commit_history(limit=300)
                state["history"] = history
                ctx.emit(
                    stage="repository_inspection",
                    message=(
                        f"Repository: {meta['commit_count']} commits "
                        f"on {meta['current_branch']}"
                    ),
                    data={"commit_count": meta["commit_count"]},
                )
                _evidence(
                    state,
                    kind="verified_fact",
                    source="git",
                    summary=(
                        f"Repository inspected at {ga.path.name}: {meta['commit_count']} commits, "
                        f"HEAD {meta['head_sha'][:12]}"
                    ),
                    origin={"head_sha": meta["head_sha"], "path": str(ga.path)},
                )
            except Exception as exc:  # noqa: BLE001
                state["repo_path"] = None
                ctx.tool_failed("git_archaeologist")
                ctx.note_limitation(state, f"Repository unavailable: {exc}")
                ctx.emit(stage="repository_inspection", message=str(exc), kind="error")
        return state

    def investigate_logs(state: InvestigationState) -> InvestigationState:
        state["stage"] = "log_investigation"
        log_path = state["incident"].get("log_artifact_path")
        if not log_path or not Path(log_path).exists():
            if log_path:
                ctx.note_limitation(state, f"Log file not found: {log_path}")
            return state
        with ctx.tool("log_detective"):
            detective = LogDetective()
            try:
                detective.ingest_file(log_path)
            except OSError as exc:
                ctx.tool_failed("log_detective")
                ctx.note_limitation(state, f"Log file unreadable: {exc}")
                return state
            summary = detective.error_summary()
            state["log_summary"] = summary
            ctx.emit(
                stage="log_investigation",
                message=(
                    f"Parsed {summary['total_lines']} lines; {summary['error_count']} errors, "
                    f"{summary['distinct_error_fingerprints']} distinct fingerprints"
                ),
                data=summary["failure_window"],
            )
            if summary["error_count"] == 0:
                ctx.note_limitation(state, "No errors found in the provided logs.")
            _evidence(
                state,
                kind="observed_event",
                source="log",
                summary=(
                    f"Log analysis: {summary['error_count']} error event(s), earliest at "
                    f"{(summary.get('failure_window') or {}).get('first_error_at')}"
                ),
                origin={
                    "log_path": str(log_path),
                    "fingerprint_groups": summary["distinct_error_fingerprints"],
                },
                excerpt=truncate(str(summary.get("error_groups", [])[:2]), 3_000),
                occurred_at=(summary.get("failure_window") or {}).get("first_error_at"),
            )
        return state

    def reconstruct_timeline(state: InvestigationState) -> InvestigationState:
        state["stage"] = "timeline_reconstruction"
        incident = state["incident"]
        timeline: list[dict[str, Any]] = []

        # 1. User-provided revision boundaries (observed input, not proof).
        known_working = incident.get("known_working_revision")
        known_failing = incident.get("known_failing_revision")
        history = state.get("history") or []
        by_sha = {c["sha"]: c for c in history}
        by_short = {c["short_sha"]: c for c in history}

        def find_commit(rev: str | None) -> dict[str, Any] | None:
            if not rev:
                return None
            for coll in (by_sha, by_short):
                if rev in coll:
                    return coll[rev]
            for c in history:
                if c["sha"].startswith(rev):
                    return c
            return None

        wk = find_commit(known_working) if known_working else None
        fl = find_commit(known_failing) if known_failing else None
        if known_working and not wk:
            ctx.note_limitation(state, f"Known working revision not found: {known_working}")
        if known_failing and not fl:
            ctx.note_limitation(state, f"Known failing revision not found: {known_failing}")

        # 2. Commits as timeline events.
        for c in history:
            timeline.append(
                {
                    "at": c["authored_at"],
                    "kind": "commit",
                    "marker": "observed_event",
                    "title": f"{c['short_sha']} {c['subject'][:80]}",
                    "origin": {"sha": c["sha"], "author": c["author"]},
                }
            )

        # 3. Errors from logs.
        log_summary = state.get("log_summary")
        if log_summary:
            for group in (log_summary.get("error_groups") or [])[:20]:
                timeline.append(
                    {
                        "at": group.get("first_seen"),
                        "kind": "error",
                        "marker": "observed_event",
                        "title": (
                            f"{group.get('exception_type') or 'ERROR'} x{group['count']} "
                            f"({group['fingerprint']})"
                        ),
                        "origin": {"fingerprint": group["fingerprint"]},
                    }
                )

        # 4. Boundaries.
        if wk:
            timeline.append(
                {
                    "at": wk["authored_at"],
                    "kind": "last_known_working",
                    "marker": "verified_fact",
                    "title": f"Last known working revision {wk['short_sha']} (user-provided)",
                    "origin": {"sha": wk["sha"], "provided_by": "user"},
                }
            )
            state["last_known_working"] = wk
        if fl:
            timeline.append(
                {
                    "at": fl["authored_at"],
                    "kind": "first_failing",
                    "marker": "observed_event",
                    "title": f"Known failing revision {fl['short_sha']} (user-provided)",
                    "origin": {"sha": fl["sha"], "provided_by": "user"},
                }
            )
            state["first_failing"] = fl

        # 5. Derive boundary from log timing when the user did not provide it.
        if not wk and not fl and log_summary and history:
            window = log_summary.get("failure_window") or {}
            first_err = window.get("first_error_at")
            if first_err:
                try:
                    err_dt = datetime.fromisoformat(first_err)
                    parsed = datetime.fromisoformat
                    before = [c for c in history if parsed(c["authored_at"]) < err_dt]
                    after = [c for c in history if parsed(c["authored_at"]) > err_dt]
                    if before:
                        state["last_known_working"] = before[0]  # newest commit before error
                    if after:
                        state["first_failing"] = after[-1]  # oldest commit after error
                    ctx.note_limitation(
                        state,
                        "Revision boundary derived from commit timestamps vs. first error "
                        "(heuristic): commits between them were live when the failure "
                        "started, but timestamp ordering alone does not prove which "
                        "revision introduced the failure.",
                    )
                except ValueError:
                    pass

        timeline.sort(key=lambda e: e.get("at") or "")
        state["timeline"] = timeline
        ctx.emit(
            stage="timeline_reconstruction",
            message=f"Timeline: {len(timeline)} events",
            data={"events": len(timeline)},
        )
        return state

    def correlate_changes(state: InvestigationState) -> InvestigationState:
        state["stage"] = "change_correlation"
        history = state.get("history") or []
        log_summary = state.get("log_summary")
        wk, fl = state.get("last_known_working"), state.get("first_failing")

        if not history:
            ctx.note_limitation(state, "No commit history — correlation impossible.")
            state["correlation"] = None
            return state
        if not log_summary and not fl:
            ctx.note_limitation(
                state,
                "No failure evidence (logs or failing revision) — correlation impossible; "
                "not inventing a timeframe.",
            )
            state["correlation"] = None
            return state

        with ctx.tool("change_correlator"):
            # Candidate window: commits between known boundaries (the change set
            # between working and failing states), else full history.
            candidates = history
            if wk and fl:
                try:
                    ga = GitArchaeologist(state["repo_path"], use_cache=(ctx.mode == "optimized"))
                    between = ga.commits_between(wk["sha"], fl["sha"])
                    if between:
                        candidates = between
                        ctx.emit(
                            stage="change_correlation",
                            message=(
                                f"Restricted analysis to {len(between)} commit(s) between "
                                f"{wk['short_sha']} and {fl['short_sha']}"
                            ),
                        )
                except Exception as exc:  # noqa: BLE001
                    ctx.tool_failed("git_archaeologist")
                    ctx.note_limitation(state, f"Boundary range query failed: {exc}")

            # Failure timing from logs.
            first_seen = None
            stack_locations: list[dict[str, Any]] = []
            keywords: list[str] = []
            if log_summary:
                window = log_summary.get("failure_window") or {}
                if window.get("first_error_at"):
                    first_seen = datetime.fromisoformat(window["first_error_at"])
                stack_locations = extract_stack_locations(log_summary)
                keywords = failure_keywords(log_summary)

            # Symbol extraction: optimized mode only diffs the boundary candidates;
            # baseline mode diffs every commit (deliberately less efficient).
            if ctx.mode == "baseline":
                to_diff = history
            else:
                to_diff = candidates[:12]
            by_sha: dict[str, dict[str, set[str]]] = {}
            for c in to_diff:
                try:
                    diff = _diff_for(state, c["sha"], ctx)
                    syms = extract_symbols_from_diff(diff)
                    by_sha[c["sha"]] = {"symbols": syms["functions"] | syms["classes"]}
                except Exception as exc:  # noqa: BLE001
                    logger.debug("symbol_extraction_failed for %s: %s", c["sha"][:8], exc)
                    continue

            correlator = ChangeCorrelator(
                candidates,
                failure_first_seen=first_seen,
                stack_locations=stack_locations,
                error_keywords=keywords,
                failing_files=[s.get("file", "") for s in stack_locations if s.get("file")],
                changed_functions_by_sha=by_sha,
            )
            result = correlator.correlate(limit=10)
            state["correlation"] = result
            ctx.emit(
                stage="change_correlation",
                message=result.get("conclusion", ""),
                data={
                    "insufficient_evidence": result.get("insufficient_evidence"),
                    "top": (result.get("top_candidate") or {}).get("short_sha"),
                },
            )
            _evidence(
                state,
                kind="correlation",
                source="correlation",
                summary=result.get("conclusion", ""),
                origin={
                    "candidates": [c["short_sha"] for c in result.get("candidates", [])][:10],
                    "methodology": result.get("methodology", {}),
                },
            )
        return state

    def generate_hypotheses(state: InvestigationState) -> InvestigationState:
        state["stage"] = "hypothesis_generation"
        engine = HypothesisEngine(llm=ctx.llm if ctx.mode == "optimized" else None)
        if ctx.mode == "optimized" and ctx.llm.provider != "mock":
            ctx.model()  # budget accounting for the enrichment call
        hypotheses = engine.generate(
            incident=state["incident"],
            log_summary=state.get("log_summary"),
            correlation=state.get("correlation"),
            last_known_working=state.get("last_known_working"),
            first_failing=state.get("first_failing"),
            repo_available=bool(state.get("repo_path")),
            mode=ctx.mode,
        )
        state["hypotheses"] = hypotheses
        ctx.emit(
            stage="hypothesis_generation",
            message=f"{len(hypotheses)} hypothesis(es) generated",
            data={"count": len(hypotheses)},
        )
        for h in hypotheses:
            _evidence(
                state,
                kind="hypothesis",
                source="hypothesis_engine",
                summary=f"{h['hypothesis_id']}: {truncate(h['description'], 300)}",
                origin={
                    "hypothesis_id": h["hypothesis_id"],
                    "suspected_commit": h["suspected_commit"],
                },
            )
        return state

    def rank_hypotheses(state: InvestigationState) -> InvestigationState:
        state["stage"] = "hypothesis_ranking"
        hypotheses = sorted(
            state.get("hypotheses") or [], key=lambda h: h.get("confidence", 0.0), reverse=True
        )
        for i, h in enumerate(hypotheses, start=1):
            h["rank"] = i
        state["hypotheses"] = hypotheses
        top = hypotheses[0] if hypotheses else None
        ctx.emit(
            stage="hypothesis_ranking",
            message=(
                f"Top hypothesis {top['hypothesis_id']} "
                f"(confidence {top['confidence']:.2f}, {top['confidence_basis']})"
                if top
                else "No hypotheses"
            ),
            data={"top": top["hypothesis_id"] if top else None},
        )
        return state

    def plan_experiments(state: InvestigationState) -> InvestigationState:
        state["stage"] = "experiment_planning"
        from app.tools.reproduction_lab import plan_experiment

        plans: list[dict[str, Any]] = []
        hypotheses = state.get("hypotheses") or []
        baseline = None
        wk = state.get("last_known_working")
        if wk:
            baseline = wk["sha"]
        for h in hypotheses:
            if h.get("suspected_commit") and h["suspected_commit"] != baseline:
                cmd = state["config"].get("test_command") or _detect_test_command(state)
                plan = plan_experiment(h["suspected_commit"], baseline, cmd)
                plan["hypothesis_id"] = h["hypothesis_id"]
                plans.append(plan)
        state["experiment_plans"] = plans
        if plans:
            ctx.emit(
                stage="experiment_planning",
                message=(
                    f"{len(plans)} experiment(s) planned"
                    + ("" if ctx.authorize_experiments else " — awaiting explicit authorization")
                ),
                data={"plans": len(plans), "authorized": ctx.authorize_experiments},
            )
        else:
            ctx.emit(stage="experiment_planning", message="No experiment could be planned")
        return state

    def run_reproduction(state: InvestigationState) -> InvestigationState:
        state["stage"] = "controlled_reproduction"
        plans = state.get("experiment_plans") or []
        if not plans:
            return state
        if not ctx.authorize_experiments:
            ctx.note_limitation(
                state,
                "Reproduction experiments were planned but NOT executed: explicit "
                "authorization is required to run code from the investigated repository.",
            )
            ctx.emit(
                stage="controlled_reproduction",
                message="Skipped — authorization required (POST /experiments with confirm:true)",
                kind="authorization",
            )
            return state
        with ctx.tool("reproduction_lab"):
            plan = plans[0]  # bound cost: validate the strongest hypothesis first
            try:
                lab = ReproductionLab(state["repo_path"])
                result = lab.compare(
                    revision_a=plan["revision_a"],
                    revision_b=plan.get("revision_b"),
                    test_command=plan["test_command"],
                    investigation_id=str(state["incident"].get("id", "adhoc")),
                )
                payload = result.to_dict()
                payload["hypothesis_id"] = plan.get("hypothesis_id")
                state["experiment_results"] = [payload]
                ctx.emit(
                    stage="controlled_reproduction",
                    message=(
                        f"Reproduction result: {result.reproduction} "
                        f"(exit A={result.run_a.exit_code}, "
                        f"B={result.run_b.exit_code if result.run_b else 'n/a'}, "
                        f"repo untouched={result.repository_untouched})"
                    ),
                    data={"reproduction": result.reproduction},
                )
                _evidence(
                    state,
                    kind="validated" if result.reproduction == "reproduces" else "observed_event",
                    source="experiment",
                    summary=(
                        f"Experiment: tests at {plan['revision_a'][:12]} vs "
                        f"{str(plan.get('revision_b'))[:12]} => {result.reproduction}"
                    ),
                    origin={
                        "test_command": plan["test_command"],
                        "reproduction": result.reproduction,
                    },
                    excerpt=scrub_artifact(result.run_a.stdout + result.run_a.stderr, 3_000),
                )
            except Exception as exc:  # noqa: BLE001 - experiment must not kill the run
                ctx.tool_failed("reproduction_lab")
                ctx.note_limitation(state, f"Experiment failed to run: {exc}")
                ctx.emit(stage="controlled_reproduction", message=str(exc), kind="error")
        return state

    def evaluate_evidence(state: InvestigationState) -> InvestigationState:
        state["stage"] = "evidence_evaluation"
        results = state.get("experiment_results") or []
        if not results:
            # No experiments: strongest hypotheses stay Proposed/Inconclusive.
            for h in state.get("hypotheses") or []:
                if h["status"] == "Proposed":
                    h["status"] = (
                        "Under Investigation" if h.get("suspected_commit") else "Inconclusive"
                    )
            ctx.emit(
                stage="evidence_evaluation",
                message="No experimental evidence — hypotheses not validated",
            )
            return state
        engine = HypothesisEngine()
        result = results[0]
        updated: list[dict[str, Any]] = []
        for h in state.get("hypotheses") or []:
            if h["hypothesis_id"] == result.get("hypothesis_id"):
                updated.append(engine.apply_experiment_result(h, result))
            else:
                h = dict(h)
                if h["status"] == "Proposed":
                    h["status"] = "Under Investigation"
                updated.append(h)
        state["hypotheses"] = updated
        ctx.emit(
            stage="evidence_evaluation",
            message=f"Hypotheses updated from experiment: {result.get('reproduction')}",
            data={"reproduction": result.get("reproduction")},
        )
        return state

    def final_report(state: InvestigationState) -> InvestigationState:
        state["stage"] = "final_report"
        incident = state["incident"]
        hypotheses = state.get("hypotheses") or []
        top = hypotheses[0] if hypotheses else None

        executive = _deterministic_summary(state, top)
        if ctx.mode == "optimized" and ctx.llm.provider != "mock":
            # One bounded model call for narrative polish (mock provider keeps
            # the deterministic summary — never fabricated narration).
            try:
                client = ctx.model()
                resp = client.chat(
                    [
                        {"role": "system", "content": prompts.REPORT_SYSTEM},
                        {
                            "role": "user",
                            "content": prompts.wrap_evidence(
                                "investigation_state",
                                prepare_untrusted_for_prompt(
                                    str(
                                        {
                                            "incident": incident.get("title"),
                                            "top_hypothesis": top,
                                            "limitations": state.get("limitations"),
                                            "experiment": (
                                                (state.get("experiment_results") or [None])[0]
                                                if state.get("experiment_results")
                                                else None
                                            ),
                                        }
                                    ),
                                    8_000,
                                ),
                            ),
                        },
                    ]
                )
                if resp.content.strip():
                    executive = truncate(resp.content.strip(), 1_500)
            except LLMError as exc:
                ctx.note_limitation(state, f"Model unavailable for narrative: {exc}")

        report = {
            "executive_summary": executive,
            "incident": {
                "title": incident.get("title"),
                "description": incident.get("description"),
                "severity": incident.get("severity"),
                "occurred_at": incident.get("occurred_at"),
                "repository": incident.get("repository_location"),
            },
            "scope": {
                "commits_analyzed": len(state.get("history") or []),
                "log_errors": (state.get("log_summary") or {}).get("error_count"),
                "mode": ctx.mode,
                "experiments_authorized": ctx.authorize_experiments,
            },
            "timeline": state.get("timeline") or [],
            "relevant_commits": _relevant_commits(state),
            "log_findings": state.get("log_summary"),
            "correlation": state.get("correlation"),
            "ranked_hypotheses": hypotheses,
            "supporting_evidence": [
                e
                for e in state.get("evidence", [])
                if e["kind"] in {"verified_fact", "observed_event", "correlation"}
            ],
            "contradicting_evidence": _contradictions(state),
            "reproduction_experiments": state.get("experiment_results") or [],
            "experiment_plans_not_run": (
                state.get("experiment_plans") or [] if not state.get("experiment_results") else []
            ),
            "final_conclusion": _conclusion(top, state),
            "remaining_uncertainty": state.get("limitations") or [],
            "recommended_next_steps": _next_steps(state, top),
            "generated_at": datetime.now(UTC).isoformat(),
            "counters": dict(state.get("counters") or {}),
        }
        state["report"] = report
        ctx.emit(
            stage="final_report",
            message="Investigation report generated",
            data={"hypotheses": len(hypotheses)},
        )
        return state

    # -- helpers bound to ctx ----------------------------------------------
    def _diff_for(state: InvestigationState, sha: str, _ctx: NodeContext) -> str:
        ga = GitArchaeologist(state["repo_path"], use_cache=(_ctx.mode == "optimized"))
        return ga.commit_diff(sha, max_chars=8_000)["raw_diff"]

    return {
        "intake": intake,
        "inspect_repository": inspect_repository,
        "investigate_logs": investigate_logs,
        "reconstruct_timeline": reconstruct_timeline,
        "correlate_changes": correlate_changes,
        "generate_hypotheses": generate_hypotheses,
        "rank_hypotheses": rank_hypotheses,
        "plan_experiments": plan_experiments,
        "run_reproduction": run_reproduction,
        "evaluate_evidence": evaluate_evidence,
        "final_report": final_report,
    }


# ---------------------------------------------------------------------------
# Pure helpers (no context needed)
# ---------------------------------------------------------------------------

def _detect_test_command(state: InvestigationState) -> str:
    """Deterministic test-profile detection from repo layout."""
    repo = state.get("repo_path")
    if repo:
        root = Path(repo)
        if (root / "tests").exists() or any(root.glob("test_*.py")):
            return "python -m pytest -q tests/"
        if (root / "package.json").exists():
            return "npm test"
        if (root / "pytest.ini").exists() or (root / "pyproject.toml").exists():
            return "python -m pytest -q"
    return "python -m pytest -q tests/"


def _relevant_commits(state: InvestigationState) -> list[dict[str, Any]]:
    corr = state.get("correlation") or {}
    return [c for c in corr.get("candidates", []) if c.get("evidence_sufficient")][:10]


def _contradictions(state: InvestigationState) -> list[str]:
    out: list[str] = []
    corr = state.get("correlation") or {}
    if corr.get("insufficient_evidence"):
        out.append("Correlation analysis found no commit with sufficient technical linkage.")
    for h in state.get("hypotheses") or []:
        out.extend(h.get("contradicting_evidence") or [])
    return out


def _conclusion(top: dict[str, Any] | None, state: InvestigationState) -> str:
    results = state.get("experiment_results") or []
    if results:
        r = results[0]
        if r.get("reproduction") == "reproduces":
            sha = top["suspected_commit"][:12] if top and top.get("suspected_commit") else "?"
            return (
                f"Experimentally supported: {sha} reproduces the failure while the "
                f"baseline passes. This is strong evidence but not proof of exclusivity."
            )
        return f"Experiments produced '{r.get('reproduction')}' — root cause not confirmed."
    if top and top.get("suspected_commit"):
        return (
            f"Strongest candidate is {top['suspected_commit'][:12]} "
            f"(heuristic confidence {top['confidence']:.2f}) — NOT yet validated by "
            f"reproduction experiments."
        )
    return "Insufficient evidence to identify a responsible change."


def _next_steps(state: InvestigationState, top: dict[str, Any] | None) -> list[str]:
    steps: list[str] = []
    if not state.get("experiment_results") and top and top.get("suspected_commit"):
        steps.append(
            "Authorize and run the planned reproduction experiment "
            "(POST /investigations/{id}/experiments with confirm:true)."
        )
    if not state.get("log_summary"):
        steps.append("Provide application logs with stack traces to strengthen correlation.")
    if not state.get("repo_path"):
        steps.append("Provide the affected repository to enable commit analysis.")
    if top and top.get("suspected_commit"):
        steps.append(
            f"Review the diff of {top['suspected_commit'][:12]} and the implicated code "
            f"({top.get('suspected_file') or 'n/a'})."
        )
    return steps or ["Provide more evidence (logs or repository) to advance the investigation."]


def _deterministic_summary(state: InvestigationState, top: dict[str, Any] | None) -> str:
    incident = state["incident"]
    parts = [f"{incident.get('title', 'Incident')}."]
    if top and top.get("suspected_commit"):
        basis = top.get("confidence_basis", "heuristic")
        parts.append(
            f"Strongest candidate: {top['suspected_commit'][:12]} "
            f"({top['confidence']:.2f} confidence, {basis})."
        )
    else:
        parts.append("No candidate change with sufficient evidence was found.")
    results = state.get("experiment_results") or []
    if results:
        parts.append(f"Reproduction experiment: {results[0].get('reproduction')}.")
    else:
        parts.append("No reproduction experiment has been run yet.")
    limitations = state.get("limitations") or []
    if limitations:
        parts.append(f"Limitations: {limitations[0]}")
    return " ".join(parts)
