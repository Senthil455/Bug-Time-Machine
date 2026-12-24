"""Report endpoint: JSON / Markdown export of the final report."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.api.deps import AuthDep, SessionDep
from app.services.investigation_service import InvestigationService
from app.services.report_service import render

router = APIRouter(prefix="/investigations", tags=["reports"])


@router.get("/{investigation_id}/report")
async def get_report(
    investigation_id: str,
    session: SessionDep,
    _auth: AuthDep,
    format: str = "json",
) -> Response:
    if format not in {"json", "markdown"}:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_format", "message": "format must be json or markdown"},
        )
    service = InvestigationService(session)
    investigation = await service.get(investigation_id)
    if investigation is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Investigation not found"}
        )
    report = await service.report(investigation_id)
    if report is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "report_not_ready",
                "message": "The investigation has not produced a report yet",
            },
        )
    content, media_type = render(report, format)
    filename = f"bug-time-machine-report.{ 'md' if format == 'markdown' else 'json' }"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
