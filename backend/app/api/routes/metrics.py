"""Dashboard metrics and benchmark results."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import AuthDep, SessionDep
from app.models import (
    BenchmarkRun,
    Hypothesis,
    HypothesisStatus,
    Incident,
    Investigation,
    InvestigationStatus,
)
from app.schemas import BenchmarkRunOut, MetricsOut

router = APIRouter(tags=["metrics"])


@router.get("/metrics", response_model=MetricsOut)
async def metrics(session: SessionDep, _auth: AuthDep) -> MetricsOut:
    total = (await session.execute(select(func.count(Investigation.id)))).scalar_one()
    active = (
        await session.execute(
            select(func.count(Investigation.id)).where(
                Investigation.status == InvestigationStatus.RUNNING
            )
        )
    ).scalar_one()
    validated = (
        await session.execute(
            select(func.count(Hypothesis.id)).where(Hypothesis.status == HypothesisStatus.VALIDATED)
        )
    ).scalar_one()
    inconclusive = (
        await session.execute(
            select(func.count(Investigation.id)).where(
                Investigation.status == InvestigationStatus.FAILED
            )
        )
    ).scalar_one()

    avg_duration = (
        await session.execute(
            select(func.avg(Investigation.duration_seconds)).where(
                Investigation.duration_seconds.is_not(None)
            )
        )
    ).scalar_one()

    completed = (
        await session.execute(
            select(func.count(Investigation.id)).where(
                Investigation.status == InvestigationStatus.COMPLETED
            )
        )
    ).scalar_one()
    finished = (
        await session.execute(
            select(func.count(Investigation.id)).where(
                Investigation.status.in_(
                    [InvestigationStatus.COMPLETED, InvestigationStatus.FAILED]
                )
            )
        )
    ).scalar_one()
    success_rate = round(completed / finished, 3) if finished else None

    incidents = (
        (await session.execute(select(Incident).order_by(Incident.created_at.desc()).limit(5)))
        .scalars()
        .all()
    )
    recent = (
        (
            await session.execute(
                select(Investigation)
                .order_by(Investigation.updated_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )

    return MetricsOut(
        total_investigations=total,
        active_investigations=active,
        validated_hypotheses=validated,
        inconclusive_investigations=inconclusive,
        avg_duration_seconds=round(float(avg_duration), 2) if avg_duration else None,
        recent_incidents=list(incidents),
        recent_activity=[
            {
                "investigation_id": i.id,
                "stage": i.current_stage,
                "status": i.status.value
                if isinstance(i.status, InvestigationStatus)
                else str(i.status),
                "created_at": i.created_at,
                "duration_seconds": i.duration_seconds,
            }
            for i in recent
        ],
        success_rate=success_rate,
    )


@router.get("/benchmarks")
async def benchmarks(session: SessionDep, _auth: AuthDep) -> dict:
    """Real benchmark runs only — never fabricated data.

    `demo` is true only when no real runs exist yet (the UI must then show
    an empty state, not invented numbers).
    """
    runs = (
        (
            await session.execute(
                select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(500)
            )
        )
        .scalars()
        .all()
    )
    real = [r for r in runs if not r.is_demo_data]

    def _stats(rows, key):
        values = [getattr(r, key) for r in rows if getattr(r, key) is not None]
        if not values:
            return None
        values.sort()
        p95 = values[min(len(values) - 1, int(len(values) * 0.95))]
        return {
            "mean": round(sum(values) / len(values), 2),
            "median": round(values[len(values) // 2], 2),
            "p95": round(p95, 2),
            "count": len(values),
        }

    summary: dict = {}
    for mode in ("baseline", "optimized"):
        rows = [r for r in real if r.mode == mode]
        summary[mode] = {
            "runs": len(rows),
            "latency_ms": _stats(rows, "latency_ms"),
            "input_tokens_total": sum(r.input_tokens or 0 for r in rows),
            "output_tokens_total": sum(r.output_tokens or 0 for r in rows),
            "tool_invocations_total": sum(r.tool_invocations for r in rows),
            "failed_tool_invocations_total": sum(r.failed_tool_invocations for r in rows),
            "repeated_tool_invocations_total": sum(r.repeated_tool_invocations for r in rows),
            "root_cause_accuracy": (
                round(
                    sum(1 for r in rows if r.correct_root_cause) / len(rows), 3
                )
                if rows and any(r.correct_root_cause is not None for r in rows)
                else None
            ),
            "reproduction_success_rate": (
                round(sum(1 for r in rows if r.reproduction_success) / len(rows), 3)
                if rows and any(r.reproduction_success is not None for r in rows)
                else None
            ),
        }

    return {
        "items": [
            BenchmarkRunOut.model_validate(r, from_attributes=True).model_dump(mode="json")
            for r in runs
        ],
        "summary": summary,
        "demo": not real,
        "note": (
            None
            if real
            else "No real benchmark data yet — run scripts/run_benchmark.py to generate results."
        ),
    }


@router.get("/metrics/benchmark-raw")
async def benchmark_raw(session: SessionDep, _auth: AuthDep) -> list[dict]:
    """Machine-readable raw benchmark rows (for analysis scripts)."""
    runs = (
        (await session.execute(select(BenchmarkRun).order_by(BenchmarkRun.created_at)))
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "dataset": r.dataset,
            "mode": r.mode,
            "iteration": r.iteration,
            "is_demo_data": r.is_demo_data,
            "latency_ms": r.latency_ms,
            "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens,
            "tool_invocations": r.tool_invocations,
            "failed_tool_invocations": r.failed_tool_invocations,
            "repeated_tool_invocations": r.repeated_tool_invocations,
            "model_calls": r.model_calls,
            "correct_root_cause": r.correct_root_cause,
            "reproduction_success": r.reproduction_success,
            "details": r.details,
            "created_at": r.created_at,
        }
        for r in runs
    ]
