"""Reports API endpoints."""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.security import require_dashboard_token
from app.reports.service import ReportService

router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    dependencies=[Depends(require_dashboard_token)],
)


class ReportCreateRequest(BaseModel):
    report_type: str = Field(
        pattern="^(candidate_overview|job_matching)$"
    )
    job_id: str | None = Field(default=None, min_length=1, max_length=36)


def _service(request: Request) -> ReportService:
    session_factory = getattr(request.app.state, "db_session_factory", None)

    if session_factory is None:
        raise HTTPException(
            status_code=503,
            detail="Reports require configured database persistence.",
        )

    settings = request.app.state.settings
    report_dir = settings.upload_dir.parent / "reports"

    return ReportService(session_factory, report_dir)


@router.get("")
def list_reports(
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
    """List report history."""
    return _service(request).list_reports(offset=offset, limit=limit)


@router.post("", status_code=201)
def create_report(
    data: ReportCreateRequest,
    request: Request,
) -> dict[str, object]:
    """Generate a CSV report."""
    if data.report_type == "job_matching" and not data.job_id:
        raise HTTPException(
            status_code=400,
            detail="A job ID is required for a job matching report.",
        )

    try:
        return _service(request).generate(
            data.report_type,
            job_id=data.job_id,
        )
    except ValueError as exc:
        message = str(exc)
        status_code = 404 if message == "Job not found." else 400
        raise HTTPException(status_code=status_code, detail=message) from exc


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    request: Request,
) -> FileResponse:
    """Download a generated report file."""
    service = _service(request)

    try:
        path = service.get_file_path(report_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if path is None:
        raise HTTPException(status_code=404, detail="Report or file not found.")

    report = service.get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    return FileResponse(
        path=path,
        media_type="text/csv",
        filename=report.filename,
    )
