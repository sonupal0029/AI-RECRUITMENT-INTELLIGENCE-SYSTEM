

"""Version 1 API router."""

from fastapi import APIRouter

from app.api.v1 import analytics, auth, candidates, health, jobs, reports, resumes

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(jobs.router)
api_router.include_router(candidates.router)
api_router.include_router(resumes.router)
api_router.include_router(analytics.router)

api_router.include_router(reports.router)
