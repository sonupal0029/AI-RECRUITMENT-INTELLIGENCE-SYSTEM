"""Match result schemas: a score that can always be explained.

Component statuses
    scored          enough data on both sides; contributes ``points``
    unknown         the JOB asks for it but the RESUME gave no usable data; excluded, not scored as 0
    not_applicable  the job does not ask for it (or its weight is 0); excluded
Weights of the scored components are re-normalised to total 100, so unknown data neither helps nor hurts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ComponentStatus(StrEnum):
    SCORED = "scored"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ComponentResult(BaseModel):
    name: str
    status: ComponentStatus
    configured_weight: float
    effective_weight: float | None = None  # after re-normalisation; None unless scored
    score: float | None = Field(default=None, ge=0, le=1)
    points: float | None = None  # effective_weight * score
    explanation: str
    evidence: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    candidate_id: str | None = None
    job_id: str
    job_version: int
    total_score: float | None = Field(default=None, ge=0, le=100)  # None = nothing could be scored
    completeness: float = Field(ge=0, le=1)  # share of the requested weight that had data
    confidence: Confidence
    components: list[ComponentResult]
    matched_mandatory_skills: list[str] = Field(default_factory=list)
    missing_mandatory_skills: list[str] = Field(default_factory=list)
    matched_preferred_skills: list[str] = Field(default_factory=list)
    missing_preferred_skills: list[str] = Field(default_factory=list)
    unknown_components: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    embedder: str
    engine_version: str
    scored_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def component(self, name: str) -> ComponentResult:
        return next(c for c in self.components if c.name == name)
