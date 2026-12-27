"""Job management API endpoints."""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field

from app.core.security import require_dashboard_token
from app.matching.jd_analysis import analyze_job_text
from app.schemas.job import Job, JobCreate, JobStatus, JobSuggestions, JobUpdate
from app.services.job_service import JobService

router = APIRouter(
    prefix="/jobs",
    tags=["Jobs"],
    dependencies=[Depends(require_dashboard_token)],
)


def _service(request: Request) -> JobService:
    return cast(JobService, request.app.state.job_service)


class JobAnalyzeRequest(BaseModel):
    description: str = Field(min_length=1, max_length=20000)


@router.post("/analyze", response_model=JobSuggestions)
def analyze_job_description(data: JobAnalyzeRequest) -> JobSuggestions:
    """Suggest job requirements from description text for recruiter review."""
    return analyze_job_text(data.description)


@router.post("", response_model=Job, status_code=status.HTTP_201_CREATED)
def create_job(data: JobCreate, request: Request) -> Job:
    """Create a new job description."""
    return _service(request).create(data)


@router.get("", response_model=dict)
def list_jobs(
    request: Request,
    job_status: JobStatus | None = Query(default=JobStatus.ACTIVE, alias="status"),  # noqa: B008
    text: str | None = Query(default=None, max_length=200),
    employment_type: str | None = Query(default=None),
    skill: str | None = Query(default=None, max_length=60),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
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

@router.post("/{job_id}/match", response_model=dict)
def run_matching(job_id: str, request: Request) -> dict[str, object]:
    """Score eligible candidate profiles against the current job version."""
    from fastapi import HTTPException

    from app.matching.embeddings import build_embedder
    from app.matching.engine import ENGINE_VERSION, HybridMatcher
    from app.repositories.sql_candidates import (
        SqlCandidateRepository,
        SqlMatchRepository,
        profile_hash,
    )
    from app.schemas.parsed_resume import ParsedResume

    settings = request.app.state.settings
    session_factory = getattr(request.app.state, "db_session_factory", None)

    if session_factory is None:
        raise HTTPException(
            status_code=503,
            detail="Matching requires configured database persistence.",
        )

    job = _service(request).get(job_id)

    candidate_repository = SqlCandidateRepository(session_factory)
    match_repository = SqlMatchRepository(session_factory)

    embedder = build_embedder(settings.embedding_backend, settings.embedding_model)
    matcher = HybridMatcher(embedder)

    eligible: list[tuple[str, ParsedResume, str]] = []
    offset = 0
    page_size = 200

    while True:
        records, total = candidate_repository.list_candidates(
            offset=offset,
            limit=page_size,
        )

        for record in records:
            if record.status not in {"extracted", "needs_review"}:
                continue

            profile = candidate_repository.get_profile(record.id)
            if profile is None:
                continue

            resume = ParsedResume.model_validate(profile)
            eligible.append((record.id, resume, record.status))

        offset += len(records)
        if not records or offset >= total:
            break

    candidates = [(candidate_id, resume, None) for candidate_id, resume, _ in eligible]
    results = matcher.score_many(job, candidates)

    candidates_needing_review = 0

    for (candidate_id, resume, original_status), result in zip(
        eligible, results, strict=True
    ):
        match_repository.save(
            candidate_id,
            result,
            profile_hash_=profile_hash(resume),
        )

        if (
            original_status == "needs_review"
            or result.confidence.value == "low"
            or result.total_score is None
        ):
            candidates_needing_review += 1

    return {
        "job_id": job.id,
        "job_version": job.version,
        "candidates_scored": len(results),
        "candidates_needing_review": candidates_needing_review,
        "embedder": matcher.embedder.name,
        "engine_version": ENGINE_VERSION,
    }



@router.get("/{job_id}/analysis", response_model=dict)
def get_job_analysis(
    job_id: str,
    request: Request,
    limit: int = Query(default=10, ge=1, le=200),
) -> dict[str, object]:
    """Return ranked candidate scores for the current job version."""
    from fastapi import HTTPException
    from sqlalchemy import func, select

    from app.db.models import CandidateRecord, MatchRecord

    session_factory = getattr(request.app.state, "db_session_factory", None)

    if session_factory is None:
        raise HTTPException(
            status_code=503,
            detail="Analysis requires configured database persistence.",
        )

    job = _service(request).get(job_id)

    filters = (
        MatchRecord.job_id == job.id,
        MatchRecord.job_version == job.version,
        CandidateRecord.status.in_(("extracted", "needs_review")),
        CandidateRecord.profile_json.is_not(None),
    )

    with session_factory() as session:
        total = session.execute(
            select(func.count())
            .select_from(MatchRecord)
            .join(
                CandidateRecord,
                CandidateRecord.id == MatchRecord.candidate_id,
            )
            .where(*filters)
        ).scalar_one()

        records = session.execute(
            select(MatchRecord, CandidateRecord.status)
            .join(
                CandidateRecord,
                CandidateRecord.id == MatchRecord.candidate_id,
            )
            .where(*filters)
            .order_by(
                MatchRecord.score.desc().nulls_last(),
                MatchRecord.scored_at.desc(),
            )
            .limit(limit)
        ).all()

    items = [
        {
            "candidate_id": match.candidate_id,
            "match_percentage": match.score,
            "confidence": match.confidence,
            "candidate_status": candidate_status,
            "scored_at": match.scored_at,
            "job_version": match.job_version,
        }
        for match, candidate_status in records
    ]

    return {
        "job_id": job.id,
        "job_version": job.version,
        "total": total,
        "limit": limit,
        "items": items,
    }
