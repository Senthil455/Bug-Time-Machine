"""Investigation service: lifecycle, background execution, persistence.

Long-running investigations execute as asyncio background tasks (no Redis
required; with Redis configured, coordination still works through the
event bus). HTTP endpoints return immediately.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.investigator import InvestigationRunner, cancel_run
from app.database.base import utcnow
from app.models import (
    CommitRecord,
    Evidence,
    ExperimentReproduction,
    ExperimentStatus,
    Hypothesis,
    HypothesisStatus,
    Incident,
    Investigation,
    InvestigationEvent,
    InvestigationStatus,
    ReproductionExperiment,
)
from app.services.event_bus import publish
from app.utils.logging import get_logger

logger = get_logger(__name__)

# In-flight tasks by investigation id (single process).
_tasks: dict[str, asyncio.Task] = {}
_aux_tasks: set[asyncio.Task] = set()  # keep refs so follow-up tasks aren't GC'd


def _spawn(coro, *, name: str) -> asyncio.Task:
    task = asyncio.create_task(coro, name=name)
    _aux_tasks.add(task)
    task.add_done_callback(_aux_tasks.discard)
    return task


def _on_task_done(task: asyncio.Task) -> None:
    """Never let a background investigation die silently."""
    inv_id = task.get_name()
    _tasks.pop(inv_id, None)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error(
            "investigation_task_failed",
            exc_info=exc,
            extra={"investigation_id": inv_id, "event": "task_failed"},
        )
        _spawn(_mark_failed(inv_id, str(exc)), name=f"mark-failed:{inv_id}")


async def _mark_failed(investigation_id: str, message: str) -> None:
    from app.database.session import get_session_factory

    try:
        async with get_session_factory()() as session:
            investigation = await session.get(Investigation, investigation_id)
            if investigation is None or investigation.status != InvestigationStatus.RUNNING:
                return
            investigation.status = InvestigationStatus.FAILED
            investigation.current_stage = "failed"
            investigation.error = f"Background task failed: {message}"
            investigation.completed_at = utcnow()
            await session.commit()
    except Exception:  # last-resort logging only
        logger.exception("mark_failed_failed", extra={"investigation_id": investigation_id})


class InvestigationServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class InvestigationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # -- CRUD ---------------------------------------------------------------
    async def create(self, incident_id: str, config: dict[str, Any] | None = None) -> Investigation:
        incident = await self.session.get(Incident, incident_id)
        if incident is None:
            raise InvestigationServiceError("not_found", f"Incident {incident_id} not found")
        investigation = Investigation(
            id=str(uuid.uuid4()),
            incident_id=incident_id,
            status=InvestigationStatus.DRAFT,
            current_stage="draft",
            config=config or {},
        )
        self.session.add(investigation)
        await self.session.commit()
        await self.session.refresh(investigation)
        return investigation

    async def get(self, investigation_id: str) -> Investigation | None:
        return await self.session.get(Investigation, investigation_id)

    async def list(
        self, *, page: int = 1, page_size: int = 20, status: str | None = None
    ) -> tuple[list[Investigation], int]:
        stmt = select(Investigation)
        count_stmt = select(func.count(Investigation.id))
        if status:
            stmt = stmt.where(Investigation.status == status)
            count_stmt = count_stmt.where(Investigation.status == status)
        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(
            stmt.order_by(Investigation.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result.scalars()), total

    # -- lifecycle ------------------------------------------------------------
    async def start(self, investigation_id: str) -> Investigation:
        investigation = await self.get(investigation_id)
        if investigation is None:
            raise InvestigationServiceError("not_found", "Investigation not found")
        if investigation.status == InvestigationStatus.RUNNING:
            raise InvestigationServiceError("already_running", "Investigation is already running")
        if investigation.status == InvestigationStatus.COMPLETED:
            raise InvestigationServiceError("already_completed", "Investigation already completed")

        incident = await self.session.get(Incident, investigation.incident_id)
        if incident is None:
            raise InvestigationServiceError("not_found", "Incident not found")

        investigation.status = InvestigationStatus.RUNNING
        investigation.current_stage = "starting"
        investigation.started_at = utcnow()
        investigation.error = None
        await self.session.commit()
        await self.session.refresh(investigation)

        # Capture plain data for the background task (session won't be shared).
        incident_data = _incident_data(incident)
        config = {**(investigation.config or {}), "investigation_id": investigation.id}

        task = asyncio.create_task(
            self._run_in_background(investigation.id, incident_data, config),
            name=investigation.id,
        )
        _tasks[investigation.id] = task
        task.add_done_callback(_on_task_done)
        return investigation

    async def cancel(self, investigation_id: str) -> Investigation:
        investigation = await self.get(investigation_id)
        if investigation is None:
            raise InvestigationServiceError("not_found", "Investigation not found")
        if investigation.status not in {InvestigationStatus.RUNNING, InvestigationStatus.DRAFT}:
            raise InvestigationServiceError(
                "not_cancellable", f"Cannot cancel investigation in status {investigation.status}"
            )
        found = cancel_run(investigation_id)
        if not found and investigation.status == InvestigationStatus.DRAFT:
            investigation.status = InvestigationStatus.CANCELLED
            investigation.current_stage = "cancelled"
            investigation.completed_at = utcnow()
            await self.session.commit()
            await self.session.refresh(investigation)
        elif found:
            publish(
                investigation_id,
                {"stage": "cancel", "message": "Cancellation requested", "kind": "cancelled"},
            )
        return investigation

    # -- background execution -------------------------------------------------
    async def _run_in_background(
        self, investigation_id: str, incident: dict[str, Any], config: dict[str, Any]
    ) -> None:
        """Execute the agent and persist all results (own DB session)."""
        from app.database.session import get_session_factory

        seq = 0

        def make_emit(inv_id: str):
            def emit(stage: str, message: str, kind: str, data: dict) -> None:
                nonlocal seq
                seq += 1
                publish(
                    inv_id,
                    {
                        "seq": seq,
                        "stage": stage,
                        "message": message,
                        "kind": kind,
                        "data": data,
                        "at": datetime.now(UTC).isoformat(),
                    },
                )

            return emit

        runner = InvestigationRunner(
            investigation_id, incident, config, make_emit(investigation_id)
        )
        try:
            final_state = await runner.run()
        except Exception as exc:
            logger.exception("background_investigation_crashed")
            final_state = {"error": str(exc), "stage": "failed"}

        async with get_session_factory()() as session:
            await self._persist(session, investigation_id, final_state)

    async def _persist(
        self, session: AsyncSession, investigation_id: str, state: dict[str, Any]
    ) -> None:
        investigation = await session.get(Investigation, investigation_id)
        if investigation is None:  # pragma: no cover
            return

        error = state.get("error")
        cancelled = bool(state.get("cancelled"))
        if cancelled:
            investigation.status = InvestigationStatus.CANCELLED
            investigation.current_stage = "cancelled"
        elif error and state.get("stage") in {"failed", "timeout", "budget_exceeded"}:
            investigation.status = InvestigationStatus.FAILED
            investigation.current_stage = state.get("stage", "failed")
            investigation.error = error
        else:
            investigation.status = InvestigationStatus.COMPLETED
            investigation.current_stage = "completed"
            if error:
                investigation.error = error

        investigation.completed_at = utcnow()
        started = investigation.started_at
        if started is not None:
            # SQLite returns naive datetimes; normalize to aware UTC before math.
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            investigation.duration_seconds = (
                investigation.completed_at - started
            ).total_seconds()

        # Evidence
        for ev in state.get("evidence", []):
            session.add(
                Evidence(
                    id=str(uuid.uuid4()),
                    investigation_id=investigation_id,
                    kind=ev["kind"],
                    source=ev["source"],
                    summary=ev["summary"],
                    origin=ev.get("origin") or {},
                    excerpt=ev.get("excerpt") or "",
                    occurred_at=_parse_dt(ev.get("occurred_at")),
                )
            )

        # Hypotheses
        hyp_row_ids: dict[str, str] = {}
        for h in state.get("hypotheses", []):
            row_id = str(uuid.uuid4())
            hyp_row_ids[h["hypothesis_id"]] = row_id
            session.add(
                Hypothesis(
                    id=row_id,
                    investigation_id=investigation_id,
                    hypothesis_id=h["hypothesis_id"],
                    description=h["description"],
                    suspected_commit=h.get("suspected_commit"),
                    suspected_file=h.get("suspected_file"),
                    suspected_function=h.get("suspected_function"),
                    supporting_evidence=h.get("supporting_evidence") or [],
                    contradicting_evidence=h.get("contradicting_evidence") or [],
                    confidence=h.get("confidence", 0.0),
                    confidence_basis=h.get("confidence_basis", "heuristic"),
                    confidence_explanation=h.get("confidence_explanation", ""),
                    recommended_experiment=h.get("recommended_experiment", ""),
                    experiment_result=h.get("experiment_result"),
                    status=HypothesisStatus(h.get("status", "Proposed")),
                    rank=h.get("rank", 0),
                )
            )

        # Commits (relevant candidates + boundary markers)
        wk = state.get("last_known_working") or {}
        fl = state.get("first_failing") or {}
        seen: set[str] = set()
        corr = state.get("correlation") or {}
        for cand in corr.get("candidates", []):
            sha = cand.get("sha")
            if not sha or sha in seen:
                continue
            seen.add(sha)
            session.add(
                CommitRecord(
                    id=str(uuid.uuid4()),
                    investigation_id=investigation_id,
                    sha=sha,
                    short_sha=cand.get("short_sha", sha[:12]),
                    subject=cand.get("subject", ""),
                    authored_at=_parse_dt(cand.get("authored_at")),
                    is_last_known_working=sha == wk.get("sha"),
                    is_first_known_failing=sha == fl.get("sha"),
                )
            )
        for boundary in (wk, fl):
            sha = boundary.get("sha")
            if sha and sha not in seen:
                seen.add(sha)
                session.add(
                    CommitRecord(
                        id=str(uuid.uuid4()),
                        investigation_id=investigation_id,
                        sha=sha,
                        short_sha=boundary.get("short_sha", sha[:12]),
                        author=boundary.get("author", ""),
                        authored_at=_parse_dt(boundary.get("authored_at")),
                        subject=boundary.get("subject", ""),
                        files_changed=boundary.get("files_changed") or [],
                        is_last_known_working=sha == wk.get("sha"),
                        is_first_known_failing=sha == fl.get("sha"),
                    )
                )

        # Agent execution metrics
        counters = state.get("counters") or {}
        session.add(
            _execution_record(investigation_id, state, counters)
        )

        # Reproduction experiments executed by the agent during this run.
        for exp in state.get("experiment_results", []):
            run_a = exp.get("run_a") or {}
            run_b = exp.get("run_b")
            if run_a.get("error") and run_a.get("exit_code") is None:
                status = ExperimentStatus.BLOCKED
            elif run_a.get("timed_out"):
                status = ExperimentStatus.TIMEOUT
            elif run_a.get("exit_code") not in (0, None) or (run_b or {}).get("error"):
                status = ExperimentStatus.FAILED
            else:
                status = ExperimentStatus.SUCCEEDED
            hypothesis_id = exp.get("hypothesis_id")
            session.add(
                ReproductionExperiment(
                    id=str(uuid.uuid4()),
                    investigation_id=investigation_id,
                    hypothesis_id=hyp_row_ids.get(hypothesis_id),
                    revision_a=exp.get("revision_a", ""),
                    revision_b=exp.get("revision_b"),
                    test_command=exp.get("test_command", ""),
                    status=status,
                    reproduction=_reproduction_enum(exp.get("reproduction")),
                    authorized_by=(state.get("config") or {}).get(
                        "authorized_by", "agent-run"
                    ),
                    authorized_at=utcnow(),
                    output_excerpt=(run_a.get("stdout") or "")[:8_000],
                    stderr_excerpt=(run_a.get("stderr") or "")[:8_000],
                    exit_code=run_a.get("exit_code"),
                    duration_seconds=run_a.get("duration_seconds"),
                    environment={
                        **(run_a.get("environment") or {}),
                        "baseline": run_b,
                        "source_repository_untouched": exp.get(
                            "repository_untouched", True
                        ),
                    },
                )
            )

        # Store the report as an event (bounded) for retrieval.
        report = state.get("report")
        if report:
            session.add(
                InvestigationEvent(
                    investigation_id=investigation_id,
                    seq=0,
                    stage="report",
                    kind="report",
                    message="final_report",
                    data={"report": report},
                )
            )

        await session.commit()
        logger.info(
            "investigation_persisted",
            extra={"investigation_id": investigation_id, "event": "persisted"},
        )

    # -- reads -----------------------------------------------------------------
    async def timeline(self, investigation_id: str) -> list[InvestigationEvent]:
        result = await self.session.execute(
            select(InvestigationEvent)
            .where(InvestigationEvent.investigation_id == investigation_id)
            .order_by(InvestigationEvent.seq)
        )
        return list(result.scalars())

    async def hypotheses(self, investigation_id: str) -> list[Hypothesis]:
        result = await self.session.execute(
            select(Hypothesis)
            .where(Hypothesis.investigation_id == investigation_id)
            .order_by(Hypothesis.rank)
        )
        return list(result.scalars())

    async def evidence(self, investigation_id: str) -> list[Evidence]:
        result = await self.session.execute(
            select(Evidence)
            .where(Evidence.investigation_id == investigation_id)
            .order_by(Evidence.created_at)
        )
        return list(result.scalars())

    async def commits(self, investigation_id: str) -> list[CommitRecord]:
        result = await self.session.execute(
            select(CommitRecord)
            .where(CommitRecord.investigation_id == investigation_id)
            .order_by(CommitRecord.created_at)
        )
        return list(result.scalars())

    async def report(self, investigation_id: str) -> dict[str, Any] | None:
        result = await self.session.execute(
            select(InvestigationEvent)
            .where(
                InvestigationEvent.investigation_id == investigation_id,
                InvestigationEvent.kind == "report",
            )
            .order_by(InvestigationEvent.id.desc())
            .limit(1)
        )
        event = result.scalar_one_or_none()
        if event is None:
            return None
        return (event.data or {}).get("report")


# -- helpers -----------------------------------------------------------------

def _incident_data(incident: Incident) -> dict[str, Any]:
    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "severity": incident.severity,
        "reporter": incident.reporter,
        "repository_location": incident.repository_location,
        "known_working_revision": incident.known_working_revision,
        "known_failing_revision": incident.known_failing_revision,
        "occurred_at": incident.occurred_at.isoformat() if incident.occurred_at else None,
        "log_artifact_path": incident.log_artifact_path,
        "options": incident.options or {},
    }


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(str(value))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _reproduction_enum(value: Any) -> ExperimentReproduction:
    try:
        return ExperimentReproduction(str(value))
    except ValueError:
        return ExperimentReproduction.INCONCLUSIVE


def _execution_record(investigation_id: str, state: dict[str, Any], counters: dict) -> Any:
    from app.models import AgentExecution

    return AgentExecution(
        id=str(uuid.uuid4()),
        investigation_id=investigation_id,
        node="graph_run",
        mode=str(state.get("config", {}).get("mode", "optimized")),
        duration_seconds=counters.get("wall_seconds"),
        success=not bool(state.get("error")),
        error=state.get("error"),
        metrics={
            "model_calls": counters.get("model_calls", 0),
            "tool_calls": counters.get("tool_calls", 0),
            "stage": state.get("stage"),
            "limitations": state.get("limitations", []),
        },
    )
