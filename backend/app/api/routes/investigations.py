"""Investigation endpoints: lifecycle, live SSE, results, experiments."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.deps import AuthDep, SessionDep
from app.models import InvestigationStatus
from app.schemas import (
    CommitOut,
    EvidenceOut,
    ExperimentIn,
    ExperimentOut,
    HypothesisOut,
)
from app.services.event_bus import recent_events, subscribe, unsubscribe
from app.services.experiment_service import ExperimentService, ExperimentServiceError
from app.services.incident_service import IncidentService
from app.services.investigation_service import InvestigationService, InvestigationServiceError

router = APIRouter(prefix="/investigations", tags=["investigations"])


# --- lifecycle -----------------------------------------------------------------

@router.post("", status_code=201)
async def create_investigation(payload: dict, session: SessionDep, _auth: AuthDep) -> dict:
    incident_id = payload.get("incident_id")
    config = payload.get("config") or {}
    if not incident_id:
        raise HTTPException(
            status_code=400, detail={"code": "invalid", "message": "incident_id is required"}
        )
    try:
        investigation = await InvestigationService(session).create(incident_id, config)
    except InvestigationServiceError as exc:
        raise HTTPException(
            status_code=404 if exc.code == "not_found" else 400,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return _inv_out(investigation)


@router.get("")
async def list_investigations(
    session: SessionDep,
    _auth: AuthDep,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
) -> dict:
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    items, total = await InvestigationService(session).list(
        page=page, page_size=page_size, status=status
    )
    return {
        "items": [_inv_out(i) for i in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{investigation_id}")
async def get_investigation(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    investigation = await InvestigationService(session).get(investigation_id)
    if investigation is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Investigation not found"}
        )
    return _inv_out(investigation)


@router.post("/{investigation_id}/start", status_code=202)
async def start_investigation(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    try:
        investigation = await InvestigationService(session).start(investigation_id)
    except InvestigationServiceError as exc:
        status = 404 if exc.code == "not_found" else 409
        raise HTTPException(
            status_code=status, detail={"code": exc.code, "message": exc.message}
        ) from exc
    return _inv_out(investigation)


@router.post("/{investigation_id}/cancel")
async def cancel_investigation(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    try:
        investigation = await InvestigationService(session).cancel(investigation_id)
    except InvestigationServiceError as exc:
        status = 404 if exc.code == "not_found" else 409
        raise HTTPException(
            status_code=status, detail={"code": exc.code, "message": exc.message}
        ) from exc
    return _inv_out(investigation)


# --- live updates (SSE) -----------------------------------------------------------

@router.get("/{investigation_id}/events")
async def stream_events(
    investigation_id: str, session: SessionDep, _auth: AuthDep
) -> StreamingResponse:
    investigation = await InvestigationService(session).get(investigation_id)
    if investigation is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Investigation not found"}
        )

    async def event_gen():
        # Replay history first (from DB events + in-memory bus).
        for event in recent_events(investigation_id):
            yield f"event: progress\ndata: {json.dumps(event, default=str)}\n\n"
        queue = await subscribe(investigation_id)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: progress\ndata: {json.dumps(event, default=str)}\n\n"
                if event.get("stage") in {"done", "cancelled", "timeout", "error"}:
                    yield (
                        "event: status\ndata: "
                        + json.dumps({"status": _status_for(event["stage"])})
                        + "\n\n"
                    )
                    break
        finally:
            unsubscribe(investigation_id, queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- results -----------------------------------------------------------------------

@router.get("/{investigation_id}/timeline")
async def get_timeline(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    await _require_inv(session, investigation_id)
    service = InvestigationService(session)
    events = [
        {
            "seq": e.seq,
            "stage": e.stage,
            "kind": e.kind,
            "message": e.message,
            "data": e.data,
            "created_at": e.created_at,
        }
        for e in await service.timeline(investigation_id)
        if e.kind != "report"
    ]
    # Include the derived timeline from the report when available.
    report = await service.report(investigation_id)
    derived = (report or {}).get("timeline") or []
    return {"items": events, "timeline": derived}


@router.get("/{investigation_id}/hypotheses")
async def get_hypotheses(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    await _require_inv(session, investigation_id)
    hypotheses = await InvestigationService(session).hypotheses(investigation_id)
    return {"items": [_dump(HypothesisOut, h) for h in hypotheses]}


@router.get("/{investigation_id}/evidence")
async def get_evidence(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    await _require_inv(session, investigation_id)
    evidence = await InvestigationService(session).evidence(investigation_id)
    return {"items": [_dump(EvidenceOut, e) for e in evidence]}


@router.get("/{investigation_id}/commits")
async def get_commits(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    await _require_inv(session, investigation_id)
    commits = await InvestigationService(session).commits(investigation_id)
    return {"items": [_dump(CommitOut, c) for c in commits]}


@router.get("/{investigation_id}/experiments")
async def list_experiments(investigation_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    await _require_inv(session, investigation_id)
    experiments = await ExperimentService(session).list_for_investigation(investigation_id)
    return {"items": [_dump(ExperimentOut, e) for e in experiments]}


@router.post("/{investigation_id}/experiments", status_code=201)
async def create_experiment(
    investigation_id: str, payload: ExperimentIn, session: SessionDep, _auth: AuthDep
) -> dict:
    await _require_inv(session, investigation_id)
    try:
        experiment = await ExperimentService(session).create_and_run(
            investigation_id,
            revision_a=payload.revision_a,
            revision_b=payload.revision_b,
            test_command=payload.test_command,
            hypothesis_id=payload.hypothesis_id,
            authorized_by=payload.authorized_by or "unspecified",
            confirm=payload.confirm,
        )
    except ExperimentServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}
        ) from exc
    return _dump(ExperimentOut, experiment)


# --- helpers -------------------------------------------------------------------

async def _require_inv(session, investigation_id: str):
    service = InvestigationService(session)
    investigation = await service.get(investigation_id)
    if investigation is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Investigation not found"}
        )
    return investigation


def _dump(model_cls, obj):  # type: ignore[no-untyped-def]
    """Serialize an ORM row through its Pydantic response schema."""
    return model_cls.model_validate(obj, from_attributes=True).model_dump(mode="json")


def _inv_out(investigation) -> dict:
    return {
        "id": investigation.id,
        "incident_id": investigation.incident_id,
        "status": investigation.status.value
        if isinstance(investigation.status, InvestigationStatus)
        else str(investigation.status),
        "current_stage": investigation.current_stage,
        "started_at": investigation.started_at,
        "completed_at": investigation.completed_at,
        "duration_seconds": investigation.duration_seconds,
        "error": investigation.error,
        "created_at": investigation.created_at,
        "config": investigation.config or {},
    }


def _status_for(stage: str) -> str:
    return {
        "done": "completed",
        "cancelled": "cancelled",
        "timeout": "failed",
        "error": "failed",
    }.get(stage, "running")


def _incident_service(session) -> IncidentService:
    return IncidentService(session)
