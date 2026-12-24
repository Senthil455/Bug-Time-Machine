"""Incident service: creation, log upload, retrieval."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Incident, Investigation
from app.schemas import IncidentIn
from app.security.repository_security import (
    RepositorySecurityError,
    validate_local_path,
    validate_repo_url,
)
from app.security.sanitization import sanitize_filename
from app.utils.logging import get_logger

logger = get_logger(__name__)

ALLOWED_LOG_EXTENSIONS = {".log", ".txt", ".json", ".out", ".err"}


class IncidentServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_repository_location(location: str) -> str:
    """Validate the repository location (path or URL) before storing it."""
    if not location:
        return ""
    stripped = location.strip()
    if stripped.startswith(("http://", "https://", "file://")):
        try:
            return validate_repo_url(stripped)
        except RepositorySecurityError as exc:
            raise IncidentServiceError("invalid_repository", str(exc)) from exc
    try:
        return str(validate_local_path(stripped))
    except RepositorySecurityError as exc:
        raise IncidentServiceError("invalid_repository", str(exc)) from exc


class IncidentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, payload: IncidentIn) -> Incident:
        location = validate_repository_location(payload.repository_location)
        incident = Incident(
            id=str(uuid.uuid4()),
            title=payload.title,
            description=payload.description,
            severity=payload.severity,
            reporter=payload.reporter,
            repository_location=location,
            known_working_revision=payload.known_working_revision or None,
            known_failing_revision=payload.known_failing_revision or None,
            occurred_at=payload.occurred_at,
            options=payload.options or {},
        )
        self.session.add(incident)
        await self.session.commit()
        await self.session.refresh(incident)
        logger.info(
            "incident_created",
            extra={"event": "incident_created", "incident_id": incident.id},
        )
        return incident

    async def get(self, incident_id: str) -> Incident | None:
        result = await self.session.execute(select(Incident).where(Incident.id == incident_id))
        return result.scalar_one_or_none()

    async def list(self, *, page: int = 1, page_size: int = 20) -> tuple[list[Incident], int]:
        total = (
            await self.session.execute(select(Incident))  # count via len below for simplicity
        ).scalars().all()
        items = sorted(total, key=lambda i: i.created_at, reverse=True)
        start = (page - 1) * page_size
        return items[start : start + page_size], len(items)

    async def attach_log(self, incident: Incident, filename: str, data: bytes) -> Path:
        """Store an uploaded log in the controlled artifact directory."""
        if len(data) > settings.max_upload_bytes:
            raise IncidentServiceError(
                "file_too_large",
                f"Log file exceeds {settings.max_upload_bytes // (1024 * 1024)} MB limit",
            )
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_LOG_EXTENSIONS:
            raise IncidentServiceError(
                "unsupported_file_type",
                f"Allowed log extensions: {sorted(ALLOWED_LOG_EXTENSIONS)}",
            )
        safe_name = sanitize_filename(filename)
        artifacts = Path(settings.work_dir) / "artifacts" / incident.id
        artifacts.mkdir(parents=True, exist_ok=True)
        target = artifacts / f"{safe_name}"
        # Defense: resolved path must stay inside the artifacts directory.
        resolved = target.resolve()
        if artifacts.resolve() not in resolved.parents:
            raise IncidentServiceError("invalid_path", "Resolved path escaped storage root")
        resolved.write_bytes(data)
        incident.log_artifact_path = str(resolved)
        await self.session.commit()
        await self.session.refresh(incident)
        logger.info(
            "log_uploaded",
            extra={"event": "log_uploaded", "incident_id": incident.id, "bytes": len(data)},
        )
        return resolved

    async def latest_investigation_id(self, incident_id: str) -> str | None:
        result = await self.session.execute(
            select(Investigation)
            .where(Investigation.incident_id == incident_id)
            .order_by(Investigation.created_at.desc())
            .limit(1)
        )
        inv = result.scalar_one_or_none()
        return inv.id if inv else None


def incident_to_dict(incident: Incident, latest_inv: str | None = None) -> dict[str, Any]:
    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "severity": incident.severity,
        "reporter": incident.reporter,
        "repository_location": incident.repository_location,
        "known_working_revision": incident.known_working_revision,
        "known_failing_revision": incident.known_failing_revision,
        "occurred_at": incident.occurred_at,
        "created_at": incident.created_at,
        "options": incident.options or {},
        "log_artifact_path": incident.log_artifact_path,
        "latest_investigation_id": latest_inv,
    }
