"""Candidate listing, profile retrieval and administrator erasure API."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.security import (
    require_dashboard_token,
    require_erasure_admin_token,
)

router = APIRouter(
    prefix="/candidates",
    tags=["Candidates"],
)


def _service(request: Request) -> Any:
    service = getattr(request.app.state, "candidate_service", None)
    if service is None:
        raise HTTPException(
            status_code=503,
            detail="Candidate service is not configured",
        )
    return service


@router.get("", dependencies=[Depends(require_dashboard_token)])
def list_candidates(
    request: Request,
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    include_contact: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    service = _service(request)

    candidates, total = service.list_candidates(
        status=status,
        q=q,
        include_contact=include_contact,
        offset=offset,
        limit=limit,
    )

    return {
        "items": candidates,
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get(
    "/{candidate_id}",
    dependencies=[Depends(require_dashboard_token)],
)
def get_candidate(
    candidate_id: str,
    request: Request,
    include_contact: bool = Query(default=False),
) -> Any:
    result = _service(request).get_candidate(
        candidate_id,
        include_contact=include_contact,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Candidate not found")

    return result


@router.get(
    "/{candidate_id}/profile",
    dependencies=[Depends(require_dashboard_token)],
)
def get_candidate_profile(
    candidate_id: str,
    request: Request,
    include_contact: bool = Query(default=False),
) -> Any:
    result = _service(request).get_profile(
        candidate_id,
        include_contact=include_contact,
    )

    if result is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found")

    return result


@router.delete("/{candidate_id}")
def erase_candidate(
    candidate_id: str,
    request: Request,
    actor: str = Depends(require_erasure_admin_token),
) -> dict[str, Any]:
    erased = _service(request).delete_candidate(candidate_id)

    if not erased:
        raise HTTPException(
            status_code=404,
            detail="Candidate not found or already erased",
        )

    return {
        "candidate_id": candidate_id,
        "status": "erased",
        "actor": actor,
        "message": "Candidate erasure completed.",
    }
