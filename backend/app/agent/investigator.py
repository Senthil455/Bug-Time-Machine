"""Investigation runner: executes the LangGraph workflow with limits,
cancellation, timeouts and progress events.

The runner is framework-agnostic (it takes plain dicts and an emit
callback); DB persistence is handled by the investigation service.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from app.agent.graph import build_graph
from app.agent.nodes import BudgetExceeded, InvestigationCancelled, NodeContext
from app.agent.state import InvestigationState, initial_state
from app.config import settings
from app.llm import get_llm
from app.tracing.sentry import (
    add_breadcrumb,
    capture_exception,
    remove_conversation_id,
    sentry_span,
    set_conversation_id,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)

EmitCallback = Callable[[str, str, str, dict], None]  # stage, message, kind, data

# Active runs by investigation id (single-process registry for cancellation).
_active_runs: dict[str, InvestigationRunner] = {}


def get_active_run(investigation_id: str) -> InvestigationRunner | None:
    return _active_runs.get(investigation_id)


def cancel_run(investigation_id: str) -> bool:
    run = _active_runs.get(investigation_id)
    if run is None:
        return False
    run.cancel()
    return True


class InvestigationRunner:
    """Runs one investigation to completion (or cancellation/timeout)."""

    def __init__(
        self,
        investigation_id: str,
        incident: dict[str, Any],
        config: dict[str, Any],
        emit: EmitCallback,
    ) -> None:
        self.investigation_id = investigation_id
        self.incident = incident
        self.config = config
        self.emit = emit
        self._cancelled = False
        self._llm = get_llm()

    def cancel(self) -> None:
        self._cancelled = True
        logger.info(
            "investigation_cancel_requested",
            extra={"investigation_id": self.investigation_id},
        )

    def _check_cancel(self) -> None:
        if self._cancelled:
            raise InvestigationCancelled("investigation cancelled by user")

    # -- emission helper ---------------------------------------------------
    def _emit(self, stage: str, message: str, kind: str = "info", data: dict | None = None) -> None:
        try:
            self.emit(stage, message, kind, data or {})
        except Exception as exc:  # noqa: BLE001 - never fail the run on telemetry
            logger.debug("emit_failed: %s", exc)

    # -- main entry --------------------------------------------------------
    async def run(self) -> dict[str, Any]:
        """Execute the investigation; returns the final state dict."""
        started = time.perf_counter()
        mode = self.config.get("mode", "optimized")
        ctx = NodeContext(
            emit=self._emit,
            llm=self._llm,
            mode=mode,
            authorize_experiments=bool(self.config.get("authorize_experiments")),
            max_model_calls=settings.agent_max_model_calls,
            max_tool_calls=settings.agent_max_tool_calls,
            cancel_check=self._check_cancel,
        )
        state = initial_state(self.incident, {**self.config, "mode": mode})
        graph = build_graph(ctx)
        _active_runs[self.investigation_id] = self

        self._emit("start", f"Investigation started (mode={mode})", "info", {"mode": mode})
        add_breadcrumb(f"investigation started mode={mode}", investigation_id=self.investigation_id)
        # Bind this investigation to the active scope: every gen_ai span
        # (chat/tool + the auto LangGraph invoke_agent span) is stamped with
        # gen_ai.conversation.id so Sentry's Conversations view groups them.
        set_conversation_id(self.investigation_id)

        try:
            with sentry_span(
                "investigation.run", f"investigation {self.investigation_id}",
                investigation_id=self.investigation_id, mode=mode,
            ):
                final_state = await asyncio.wait_for(
                    self._invoke(graph, state),
                    timeout=settings.agent_max_duration_seconds,
                )
        except TimeoutError:
            state["error"] = (
                f"Investigation exceeded the {settings.agent_max_duration_seconds}s "
                "duration limit and was stopped."
            )
            self._emit("timeout", state["error"], "error")
            final_state = {**state, **{"stage": "timeout"}}
        except InvestigationCancelled:
            state["error"] = "Investigation cancelled by user."
            state["cancelled"] = True
            self._emit("cancelled", state["error"], "cancelled")
            final_state = {**state, **{"stage": "cancelled"}}
        except BudgetExceeded as exc:
            state["error"] = f"Agent budget exhausted: {exc}"
            self._emit("budget", state["error"], "error")
            final_state = {**state, **{"stage": "budget_exceeded"}}
        except Exception as exc:
            logger.exception("investigation_failed")
            capture_exception(exc, {"investigation_id": self.investigation_id})
            state["error"] = f"Investigation failed: {exc}"
            self._emit("error", state["error"], "error")
            final_state = {**state, **{"stage": "failed"}}
        finally:
            remove_conversation_id()
            _active_runs.pop(self.investigation_id, None)

        duration = time.perf_counter() - started
        counters = dict(final_state.get("counters") or {})
        tool_log = list(ctx.tool_log)
        counters.update(
            {
                "model_calls": ctx.model_calls,
                "tool_calls": ctx.tool_calls,
                "failed_tool_calls": ctx.failed_tool_calls,
                "repeated_tool_calls": len(tool_log) - len(set(tool_log)),
                "tool_names": tool_log[:300],
                "wall_seconds": round(duration, 3),
            }
        )
        final_state["counters"] = counters
        self._emit(
            "done",
            f"Investigation finished in {duration:.1f}s "
            f"({ctx.model_calls} model calls, {ctx.tool_calls} tool calls)",
            "info",
            counters,
        )
        logger.info(
            "investigation_finished",
            extra={
                "investigation_id": self.investigation_id,
                "event": "investigation_finished",
                **counters,
            },
        )
        return final_state

    async def _invoke(self, graph: Any, state: InvestigationState) -> InvestigationState:
        config = {
            "recursion_limit": settings.agent_max_iterations,
            "configurable": {"thread_id": self.investigation_id},
        }
        return await graph.ainvoke(state, config=config)  # type: ignore[no-any-return]


def run_sync_for_tests(
    incident: dict[str, Any], config: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Synchronous helper used by tests and benchmarks."""
    events: list[tuple] = []

    def emit(stage: str, message: str, kind: str, data: dict) -> None:
        events.append((stage, message, kind, data))

    runner = InvestigationRunner("test-run", incident, config or {}, emit)
    result = asyncio.run(runner.run())
    result["_events"] = events
    return result
