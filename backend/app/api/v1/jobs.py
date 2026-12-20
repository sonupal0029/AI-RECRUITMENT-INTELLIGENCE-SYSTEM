"""Job management API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.schemas.job import Job, JobCreate, JobStatus, JobUpdate
from app.services.job_service import JobService

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _service(request: Request) -> JobService:
    return request.app.state.job_service


@router.post("", response_model=Job, status_code=status.HTTP_201_CREATED)
def create_job(data: JobCreate, request: Request) -> Job:
    """Create a new job description."""
    return _service(request).create(data)


@router.get("", response_model=dict)
def list_jobs(
    request: Request,
    job_status: JobStatus | None = Query(default=JobStatus.ACTIVE, alias="status"),
    text: str | None = Query(default=None, max_length=200),
    employment_type: str | None = Query(default=None),
    skill: str | None = Query(default=None, max_length=60),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    """List jobs with filtering and pagination."""
    jobs, total = _service(request).list_jobs(
        status=job_status,
        text=text,
        employment_type=employment_type,
        skill=skill,
        offset=offset,
        limit=limit,
    )
    return {
        "items": jobs,
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: str, request: Request) -> Job:
    """Get a job by ID."""
    return _service(request).get(job_id)


@router.patch("/{job_id}", response_model=Job)
def update_job(job_id: str, data: JobUpdate, request: Request) -> Job:
    """Partially update a job description."""
    return _service(request).update(job_id, data)


@router.post("/{job_id}/archive", response_model=Job)
def archive_job(job_id: str, request: Request) -> Job:
    """Archive an active job."""
    return _service(request).archive(job_id)


@router.post("/{job_id}/unarchive", response_model=Job)
def unarchive_job(job_id: str, request: Request) -> Job:
    """Restore an archived job."""
    return _service(request).unarchive(job_id)


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str, request: Request) -> Response:
    """Soft-delete a job."""
    _service(request).delete(job_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{job_id}/history", response_model=list[Job])
def get_job_history(job_id: str, request: Request) -> list[Job]:
    """Get previous versions of a job."""
    return _service(request).history(job_id)


@router.get("/{job_id}/versions/{version}", response_model=Job)
def get_job_version(job_id: str, version: int, request: Request) -> Job:
    """Get a specific job version."""
    return _service(request).get_version(job_id, version)
