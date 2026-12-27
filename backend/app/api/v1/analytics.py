
"""Candidate analytics API."""

from fastapi import APIRouter, Depends, HTTPException, Request

from app.analytics.service import AnalyticsService
from app.core.security import require_dashboard_token
from app.schemas.analytics import CandidateAnalytics

router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    dependencies=[Depends(require_dashboard_token)],
)


@router.get("/candidates")
def candidate_analytics(request: Request) -> CandidateAnalytics:
    candidate_service = getattr(
        request.app.state,
        "candidate_service",
        None,
    )

    if candidate_service is None:
        raise HTTPException(
            status_code=503,
            detail="Candidate service is not configured",
        )

    settings = request.app.state.settings
    analytics_service = AnalyticsService(settings)

    rows = candidate_service.analytics_rows()

    return analytics_service.candidates(rows)
