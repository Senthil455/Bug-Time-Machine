"""Experiment service: user-authorized reproduction runs.

Security invariants:
- `confirm: true` is REQUIRED (the route returns 403 without it).
- The test command is validated against the allow-list.
- Execution happens through the ReproductionLab (isolated, read-only
  source, bounded output) — never in the API process itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.base import utcnow
from app.models import (
    Evidence,
    ExperimentReproduction,
    ExperimentStatus,
    Hypothesis,
    HypothesisStatus,
    Incident,
    Investigation,
    InvestigationStatus,
    ReproductionExperiment,
)
from app.security.execution_security import ExecutionSecurityError, validate_test_command
from app.services.event_bus import publish
from app.tools.hypothesis_engine import HypothesisEngine
from app.tools.reproduction_lab import ReproductionLab, ReproductionLabError
from app.utils.logging import get_logger

logger = get_logger(__name__)

_STATUS_MAP = {
    "succeeded": ExperimentStatus.SUCCEEDED,
    "failed": ExperimentStatus.FAILED,
    "timeout": ExperimentStatus.TIMEOUT,
}


class ExperimentServiceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class ExperimentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_and_run(
        self,
        investigation_id: str,
        *,
        revision_a: str,
        revision_b: str | None,
        test_command: str,
        hypothesis_id: str | None,
        authorized_by: str,
        confirm: bool,
    ) -> ReproductionExperiment:
        if not confirm:
            raise ExperimentServiceError(
                "confirmation_required",
                "Explicit confirmation is required to execute code from the "
                "investigated repository (set confirm: true).",
                status_code=403,
            )
        # Reject unsafe commands before any state checks (fail fast on input).
        try:
            validate_test_command(test_command)
        except ExecutionSecurityError as exc:
            raise ExperimentServiceError("invalid_command", str(exc), 400) from exc

        investigation = await self.session.get(Investigation, investigation_id)
        if investigation is None:
            raise ExperimentServiceError("not_found", "Investigation not found", 404)
        if investigation.status == InvestigationStatus.DRAFT:
            raise ExperimentServiceError(
                "not_started", "Start the investigation before running experiments", 409
            )
        incident = await self.session.get(Incident, investigation.incident_id)
        if incident is None or not incident.repository_location:
            raise ExperimentServiceError(
                "no_repository", "The incident has no repository to test against", 409
            )

        experiment = ReproductionExperiment(
            id=str(uuid.uuid4()),
            investigation_id=investigation_id,
            hypothesis_id=hypothesis_id,
            revision_a=revision_a,
            revision_b=revision_b,
            test_command=test_command,
            status=ExperimentStatus.RUNNING,
            authorized_by=authorized_by,
            authorized_at=utcnow(),
        )
        self.session.add(experiment)
        await self.session.commit()
        await self.session.refresh(experiment)

        publish(
            investigation_id,
            {
                "stage": "experiment",
                "message": f"Experiment {experiment.id[:8]} started at {revision_a[:12]}",
                "kind": "experiment",
            },
        )

        # Execution happens off the event loop in a worker thread (it is a
        # blocking subprocess workflow with its own timeouts).
        import asyncio

        try:
            result = await asyncio.to_thread(
                _run_experiment,
                incident.repository_location,
                revision_a,
                revision_b,
                test_command,
                investigation_id,
            )
        except (ReproductionLabError, ExecutionSecurityError) as exc:
            experiment.status = ExperimentStatus.BLOCKED
            experiment.error = str(exc)
            await self.session.commit()
            await self.session.refresh(experiment)
            return experiment

        experiment.status = _STATUS_MAP.get(
            "timeout"
            if result.run_a.timed_out
            else ("failed" if result.run_a.failed else "succeeded"),
            ExperimentStatus.SUCCEEDED,
        )
        experiment.reproduction = ExperimentReproduction(result.reproduction)
        experiment.output_excerpt = result.run_a.stdout
        experiment.stderr_excerpt = result.run_a.stderr
        experiment.exit_code = result.run_a.exit_code
        experiment.duration_seconds = result.run_a.duration_seconds
        experiment.environment = result.to_dict()["run_a"]["environment"] | {
            "source_repository_untouched": result.repository_untouched
        }
        if not result.repository_untouched:  # pragma: no cover - critical
            experiment.error = "CRITICAL: source repository was modified during the run"

        # Evidence + hypothesis status update
        experiment_dict = result.to_dict()
        experiment_dict["hypothesis_id"] = hypothesis_id
        session = self.session
        if hypothesis_id:
            hyp = await session.get(Hypothesis, hypothesis_id)
            if hyp is not None:
                updated = HypothesisEngine().apply_experiment_result(
                    _hyp_as_dict(hyp), experiment_dict
                )
                hyp.status = HypothesisStatus(updated["status"])
                hyp.confidence = updated["confidence"]
                hyp.confidence_basis = updated["confidence_basis"]
                hyp.confidence_explanation = updated["confidence_explanation"]
                hyp.experiment_result = updated["experiment_result"]

        session.add(
            Evidence(
                id=str(uuid.uuid4()),
                investigation_id=investigation_id,
                kind="validated" if result.reproduction == "reproduces" else "observed_event",
                source="experiment",
                summary=(
                    f"Experiment: {test_command} at {revision_a[:12]}"
                    + (f" vs {revision_b[:12]}" if revision_b else "")
                    + f" => {result.reproduction}"
                ),
                origin={
                    "experiment_id": experiment.id,
                    "reproduction": result.reproduction,
                    "exit_code_a": result.run_a.exit_code,
                    "exit_code_b": result.run_b.exit_code if result.run_b else None,
                    "source_repository_untouched": result.repository_untouched,
                },
                excerpt=(result.run_a.stdout + result.run_a.stderr)[:3_000],
            )
        )
        await session.commit()
        await session.refresh(experiment)
        publish(
            investigation_id,
            {
                "stage": "experiment",
                "message": f"Experiment finished: {result.reproduction}",
                "kind": "experiment",
                "data": {"reproduction": result.reproduction, "id": experiment.id},
            },
        )
        logger.info(
            "experiment_finished",
            extra={
                "event": "experiment_finished",
                "investigation_id": investigation_id,
                "reproduction": result.reproduction,
            },
        )
        return experiment

    async def get(self, experiment_id: str) -> ReproductionExperiment | None:
        return await self.session.get(ReproductionExperiment, experiment_id)

    async def list_for_investigation(self, investigation_id: str) -> list[ReproductionExperiment]:
        result = await self.session.execute(
            select(ReproductionExperiment)
            .where(ReproductionExperiment.investigation_id == investigation_id)
            .order_by(ReproductionExperiment.created_at)
        )
        return list(result.scalars())


def _run_experiment(
    repo_location: str, revision_a: str, revision_b: str | None, command: str, inv_id: str
) -> Any:
    lab = ReproductionLab(repo_location)
    return lab.compare(
        revision_a=revision_a,
        revision_b=revision_b,
        test_command=command,
        investigation_id=inv_id,
    )


def _hyp_as_dict(hyp: Hypothesis) -> dict[str, Any]:
    return {
        "hypothesis_id": hyp.hypothesis_id,
        "status": hyp.status.value if isinstance(hyp.status, HypothesisStatus) else str(hyp.status),
        "confidence": hyp.confidence,
        "confidence_basis": hyp.confidence_basis,
        "confidence_explanation": hyp.confidence_explanation,
        "experiment_result": hyp.experiment_result,
    }


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()
