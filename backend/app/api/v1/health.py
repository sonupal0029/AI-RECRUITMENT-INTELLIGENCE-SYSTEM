"""Health endpoints.

/health/live  - process is up (no dependencies checked).
/health/ready - reports each backing service. Dependencies that are not wired yet
                (added in Phase 8) are reported as "not_configured", never as "ok".
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings

router = APIRouter(prefix="/health", tags=["health"])


class LiveResponse(BaseModel):
    status: str
    version: str
    environment: str


class ReadyResponse(LiveResponse):
    services: dict[str, str]


@router.get("/live", response_model=LiveResponse)
def live() -> LiveResponse:
    s = get_settings()
    return LiveResponse(status="ok", version=s.app_version, environment=s.environment.value)


@router.get("/ready", response_model=ReadyResponse)
def ready() -> ReadyResponse:
    s = get_settings()
    # Real connectivity probes are added with the database layer in Phase 8.
    services = {"postgres": "not_configured", "mongodb": "not_configured", "qdrant": "not_configured"}
    return ReadyResponse(status="ok", version=s.app_version, environment=s.environment.value, services=services)
