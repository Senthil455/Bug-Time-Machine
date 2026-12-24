"""Incident endpoints: create, list, get, log upload."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.api.deps import AuthDep, SessionDep
from app.schemas import IncidentIn, Paginated
from app.services.incident_service import (
    IncidentService,
    IncidentServiceError,
    incident_to_dict,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("", status_code=201)
async def create_incident(payload: IncidentIn, session: SessionDep, _auth: AuthDep) -> dict:
    try:
        incident = await IncidentService(session).create(payload)
    except IncidentServiceError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    return incident_to_dict(incident)


@router.get("")
async def list_incidents(
    session: SessionDep, _auth: AuthDep, page: int = 1, page_size: int = 20
) -> Paginated:
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    items, total = await IncidentService(session).list(page=page, page_size=page_size)
    return Paginated(
        items=[incident_to_dict(i) for i in items], total=total, page=page, page_size=page_size
    )


@router.get("/{incident_id}")
async def get_incident(incident_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    service = IncidentService(session)
    incident = await service.get(incident_id)
    if incident is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Incident not found"}
        )
    latest = await service.latest_investigation_id(incident_id)
    return incident_to_dict(incident, latest)


@router.post("/{incident_id}/logs", status_code=201)
async def upload_log(
    incident_id: str, session: SessionDep, _auth: AuthDep, file: UploadFile = File(...)
) -> dict:
    service = IncidentService(session)
    incident = await service.get(incident_id)
    if incident is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Incident not found"}
        )
    data = await file.read()
    try:
        await service.attach_log(incident, file.filename or "log.txt", data)
    except IncidentServiceError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    return {"log_artifact_path": incident.log_artifact_path, "bytes": len(data)}
