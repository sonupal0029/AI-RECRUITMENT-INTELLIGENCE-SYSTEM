
"""Resume upload API."""

from typing import Any, cast

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile

from app.core.security import require_dashboard_token
from app.services.candidate_service import CandidateService

router = APIRouter(
    prefix="/resumes",
    tags=["Resumes"],
    dependencies=[Depends(require_dashboard_token)],
)


def _service(request: Request) -> CandidateService:
    service = getattr(request.app.state, "candidate_service", None)
    if service is None:
        raise HTTPException(
            status_code=503,
            detail="Candidate service is not configured",
        )
    return cast(CandidateService, service)


@router.post("")
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
) -> dict[str, Any]:
    filename = file.filename or "resume"

    service = _service(request)
    data = await file.read(service.settings.max_upload_bytes + 1)

    if len(data) > service.settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail="Resume file exceeds the upload size limit",
        )

    result = service.upload(filename, data)

    if result.get("status") == "failed":
        raise HTTPException(
            status_code=422,
            detail=result.get("error") or "Resume processing failed",
        )

    return result
