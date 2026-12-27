"""Typed inputs/outputs of the recruitment workflow.

Every agent returns one of these models; nothing flows between agents as free text. ``FinalReport`` always
carries ``human_review_required=True``: the workflow produces decision SUPPORT, never a decision.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.job import Job, JobSuggestions
from app.schemas.matching import MatchResult
from app.schemas.parsed_resume import ParsedResume
from app.schemas.ranking import RankedCandidate

RunStatus = Literal["completed", "blocked_by_validation", "invalid_input", "failed"]
EventStatus = Literal["ok", "skipped", "failed"]

NOTICE = (
    "Decision support only. No candidate has been rejected or selected by this system; "
    "a human recruiter makes every hiring decision."
)


@dataclass(frozen=True)
class CandidateInput:
    candidate_id: str
    resume: ParsedResume
    text: str | None = None  # extracted resume text (used for semantic matching and for suggestions)


@dataclass
class WorkflowInput:
    job: Job
    candidates: list[CandidateInput]
    shortlist_size: int = 10
    narrative_limit: int = 10
    enrichment_limit: int = 20  # max candidates sent to the LLM for profile suggestions
    notes: list[str] = field(default_factory=list)


class AgentEvent(BaseModel):
    """One line of the audit trail. Never contains names, contact details or resume text."""

    agent: str
    status: EventStatus
    duration_ms: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class IntakeOutput(BaseModel):
    accepted_ids: list[str]
    duplicate_ids_dropped: list[str] = Field(default_factory=list)
    resumes_without_text: int = 0


class SkillSuggestion(BaseModel):
    """An LLM proposal. It is NEVER merged into the parsed profile and never affects a score."""

    candidate_id: str
    skill: str  # canonical taxonomy name
    evidence: str  # quote that was verified to occur in the (sanitised) resume text
    status: Literal["suggested"] = "suggested"


class ProfileSuggestionsOutput(BaseModel):
    llm_used: bool
    candidates_examined: int = 0
    suggestions: list[SkillSuggestion] = Field(default_factory=list)
    dropped_ungrounded: int = 0
    llm_errors: int = 0


class JobReviewOutput(BaseModel):
    suggestions: JobSuggestions
    skills_in_description_not_in_job: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class MatchOutput(BaseModel):
    results: list[MatchResult]
    scored: int
    unscorable_ids: list[str]
    embedder: str | None = None
    engine_version: str | None = None


class RankingOutput(BaseModel):
    pool: list[RankedCandidate]  # whole pool, best rank first, unscored last


class ExplanationOutput(BaseModel):
    narratives_used: int = 0
    narratives_unavailable: int = 0
    narratives_rejected_by_guard: int = 0
    llm_used: bool = False


class FairnessCheck(BaseModel):
    name: str
    passed: bool
    detail: str


class FairnessOutput(BaseModel):
    checks: list[FairnessCheck]

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def failures(self) -> list[FairnessCheck]:
        return [c for c in self.checks if not c.passed]


class ShortlistEntry(BaseModel):
    rank: int
    candidate_id: str
    name: str | None
    total_score: float
    confidence: str
    summary: str


class FinalReport(BaseModel):
    status: Literal["complete", "blocked"]
    job_id: str
    job_version: int
    total_candidates: int
    scored: int
    unscored: int
    suggested_for_review: list[ShortlistEntry] = Field(default_factory=list)
    needs_manual_review: list[str] = Field(default_factory=list)  # candidate ids: low confidence or unscorable
    caveats: list[str] = Field(default_factory=list)
    narrative: str | None = None
    human_review_required: Literal[True] = True
    notice: str = NOTICE


class WorkflowResult(BaseModel):
    status: RunStatus
    error: str | None = None
    trace: list[AgentEvent] = Field(default_factory=list)
    intake: IntakeOutput | None = None
    profile_suggestions: ProfileSuggestionsOutput | None = None
    job_review: JobReviewOutput | None = None
    matching: MatchOutput | None = None
    ranking: RankingOutput | None = None
    explanations: ExplanationOutput | None = None
    fairness: FairnessOutput | None = None
    report: FinalReport | None = None
