"""LangGraph investigation workflow.

START -> intake -> inspect_repository -> investigate_logs ->
reconstruct_timeline -> correlate_changes -> generate_hypotheses ->
rank_hypotheses -> plan_experiments -> [run_reproduction] ->
evaluate_evidence -> final_report -> END

Conditional transitions:
- `run_reproduction` only when experiments are explicitly authorized.
- Every node tolerates missing evidence by recording a limitation instead
  of failing the whole investigation (see nodes.py).

Limits: recursion_limit is set from configuration; node-level budgets
(model/tool calls) and cancellation are enforced by NodeContext.
"""

from __future__ import annotations

from collections.abc import Callable

from langgraph.graph import END, START, StateGraph

from app.agent.nodes import NodeContext, make_nodes
from app.agent.state import InvestigationState


def build_graph(ctx: NodeContext) -> object:
    """Compile the investigation state machine bound to a runtime context."""
    nodes = make_nodes(ctx)

    graph: StateGraph = StateGraph(InvestigationState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "intake")
    graph.add_edge("intake", "inspect_repository")
    graph.add_edge("inspect_repository", "investigate_logs")
    graph.add_edge("investigate_logs", "reconstruct_timeline")
    graph.add_edge("reconstruct_timeline", "correlate_changes")
    graph.add_edge("correlate_changes", "generate_hypotheses")
    graph.add_edge("generate_hypotheses", "rank_hypotheses")
    graph.add_edge("rank_hypotheses", "plan_experiments")

    def after_planning(state: InvestigationState) -> str:
        # Experiments run only with explicit authorization; otherwise skip
        # straight to evidence evaluation (limitations are recorded there).
        if state.get("config", {}).get("authorize_experiments") and state.get("experiment_plans"):
            return "run_reproduction"
        return "evaluate_evidence"

    graph.add_conditional_edges(
        "plan_experiments",
        after_planning,
        {"run_reproduction": "run_reproduction", "evaluate_evidence": "evaluate_evidence"},
    )
    graph.add_edge("run_reproduction", "evaluate_evidence")
    graph.add_edge("evaluate_evidence", "final_report")
    graph.add_edge("final_report", END)

    return graph.compile(checkpointer=_make_checkpointer())


def _make_checkpointer():
    """Best-effort persistent checkpointer; falls back to in-memory.

    langgraph-checkpoint-sqlite provides durable checkpoints when installed;
    otherwise investigations still run (checkpointing degrades gracefully).
    """
    try:  # pragma: no cover - depends on optional package
        from langgraph.checkpoint.sqlite import SqliteSaver

        from app.config import settings

        conn_str = ":memory:" if settings.is_sqlite else "./.btm_checkpoints.db"
        return SqliteSaver.from_conn_string(conn_str)()
    except Exception:  # noqa: BLE001
        try:
            from langgraph.checkpoint.memory import MemorySaver

            return MemorySaver()
        except Exception:  # noqa: BLE001
            return None


def recursion_limit(default: int = 40) -> Callable[[], dict]:
    def _cfg() -> dict:
        return {"recursion_limit": default}

    return _cfg
