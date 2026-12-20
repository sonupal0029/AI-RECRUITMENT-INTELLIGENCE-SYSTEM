"""Ranking, explanation and comparison schemas.

Rank is the position among ALL scored candidates of the job (standard competition ranking: ties share a
rank). Filters and sorting only change which rows are shown; they never change a candidate's rank and
never remove anyone from the pool (``total_candidates`` = ``matching_filters`` + ``hidden_by_filters``).
Candidates that could not be scored have ``rank=None`` and ``needs_review=True``; they are not rejected.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.matching import ComponentResult, Confidence
from app.schemas.parsed_resume import EducationLevel


class SortField(StrEnum):
    SCORE = "score"
    NAME = "name"
    EXPERIENCE = "experience"
    COMPLETENESS = "completeness"
    MANDATORY_COVERAGE = "mandatory_coverage"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class RankingFilters(BaseModel):
    min_score: float | None = Field(default=None, ge=0, le=100)
    max_score: float | None = Field(default=None, ge=0, le=100)
    skills_all: list[str] = Field(default_factory=list, max_length=30)  # candidate must have every one
    skills_any: list[str] = Field(default_factory=list, max_length=30)  # candidate must have at least one
    min_experience_years: float | None = Field(default=None, ge=0, le=60)
    min_education: EducationLevel | None = None
    confidence: list[Confidence] | None = None
    has_all_mandatory: bool | None = None
    include_unscored: bool = True  # unscored ("needs review") candidates bypass score/confidence filters
    include_unknown_values: bool = True  # unknown experience/education passes those filters (unknown != negative)
    text: str | None = Field(default=None, max_length=100)  # name / skill / job-title search


class RankingRequest(BaseModel):
    filters: RankingFilters = Field(default_factory=RankingFilters)
    sort_by: SortField = SortField.SCORE
    order: SortOrder = SortOrder.DESC
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)


class Explanation(BaseModel):
    summary: str
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    caution: str | None = None
    narrative: str | None = None  # optional LLM rewrite of the facts above; never changes any number
    narrative_source: Literal["template", "llm"] = "template"
    llm_status: Literal["disabled", "used", "unavailable", "rejected_by_guard"] = "disabled"

    def facts(self) -> list[str]:
        return [self.summary, *self.strengths, *self.gaps, *self.unknowns]


class RankedCandidate(BaseModel):
    rank: int | None
    candidate_id: str
    name: str | None
    email: str | None = None
    total_score: float | None
    completeness: float
    confidence: Confidence
    needs_review: bool
    matched_mandatory_skills: list[str]
    missing_mandatory_skills: list[str]
    matched_preferred_skills: list[str]
    missing_preferred_skills: list[str]
    experience_years: float | None
    highest_education: EducationLevel | None
    unknown_components: list[str]
    components: list[ComponentResult]
    explanation: Explanation


class RankingPage(BaseModel):
    job_id: str
    job_version: int
    total_candidates: int
    scored_candidates: int
    unscored_candidates: int
    matching_filters: int
    hidden_by_filters: int
    offset: int
    limit: int
    items: list[RankedCandidate]
    embedder: str | None = None
    engine_version: str | None = None
    notes: list[str] = Field(default_factory=list)


class ComparisonRow(BaseModel):
    label: str
    values: list[str]
    best: list[int] = Field(default_factory=list)  # indexes of the best value(s); empty if not comparable


class ComparisonResult(BaseModel):
    job_id: str
    candidate_ids: list[str]
    names: list[str | None]
    ranks: list[int | None]
    rows: list[ComparisonRow]
    skill_matrix: dict[str, list[str]]  # skill -> per candidate: "yes" | "no" | "unknown"
    differences: list[str]
