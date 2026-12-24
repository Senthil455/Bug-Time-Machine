"""Repository inspection endpoint (read-only)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import AuthDep
from app.schemas import RepositoryInspectIn
from app.services.repository_service import RepositoryServiceError, inspect_repository

router = APIRouter(prefix="/repositories", tags=["repositories"])


@router.post("/inspect")
async def inspect(payload: RepositoryInspectIn, _auth: AuthDep) -> dict:
    try:
        return inspect_repository(payload.location)
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
