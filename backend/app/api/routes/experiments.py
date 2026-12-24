"""Single-experiment retrieval."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import AuthDep, SessionDep
from app.schemas import ExperimentOut
from app.services.experiment_service import ExperimentService

router = APIRouter(prefix="/experiments", tags=["experiments"])


@router.get("/{experiment_id}")
async def get_experiment(experiment_id: str, session: SessionDep, _auth: AuthDep) -> dict:
    experiment = await ExperimentService(session).get(experiment_id)
    if experiment is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Experiment not found"}
        )
    return ExperimentOut.model_validate(experiment, from_attributes=True).model_dump(
        mode="json"
    )
