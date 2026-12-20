"""Analytics outputs. Aggregates only: no names, e-mail, phone or free text ever appear here."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Engine = Literal["pandas", "spark"]


class CountItem(BaseModel):
    label: str
    count: int = Field(ge=0)
    share: float | None = Field(default=None, description="count / total candidates; None when there are none")


class NumericSummary(BaseModel):
    """Over candidates whose value is KNOWN only; unknowns are counted separately, never treated as zero."""

    n: int
    mean: float | None = None
    median: float | None = None
    minimum: float | None = None
    maximum: float | None = None


class Distribution(BaseModel):
    buckets: list[CountItem]
    unknown: int = Field(ge=0, description="candidates with no value (not included in the numeric summary)")
    summary: NumericSummary


class RequirementCoverage(BaseModel):
    skill: str
    kind: Literal["mandatory", "preferred"]
    candidates: int
    share: float | None
    # NOTE: a candidate whose resume does not list the skill is "not shown", not "lacks the skill".


class CandidateAnalytics(BaseModel):
    engine: Engine
    total_candidates: int
    top_skills: list[CountItem]
    experience_years: Distribution
    education: list[CountItem]
    status: list[CountItem]
    warnings: list[str] = []


class JobAnalytics(BaseModel):
    engine: Engine
    job_id: str
    job_version: int
    pool_size: int
    scored: int
    unscored: int = Field(description="candidates with too little data to score (no score, not a zero score)")
    score_distribution: Distribution
    confidence: list[CountItem]
    requirement_coverage: list[RequirementCoverage]
    warnings: list[str] = []
