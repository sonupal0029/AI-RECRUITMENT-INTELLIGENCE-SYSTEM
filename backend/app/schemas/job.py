"""Job description schemas.

Scoring weights are per job and must total 100. Matching (Phase 6) reads them; when a candidate datum is
unknown, the matcher drops that component and re-normalises the remaining weights instead of scoring 0.
There is deliberately no "auto-reject" threshold anywhere in this model.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.parsed_resume import EducationLevel


class EmploymentType(StrEnum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    INTERNSHIP = "internship"
    FREELANCE = "freelance"


class JobStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETED = "deleted"  # soft delete: hidden everywhere, rows kept so historical evaluations stay valid


class ScoringWeights(BaseModel):
    """Relative importance of each matching component, in points out of 100."""

    skills: float = Field(default=40, ge=0, le=100)
    semantic: float = Field(default=25, ge=0, le=100)
    experience: float = Field(default=20, ge=0, le=100)
    education: float = Field(default=10, ge=0, le=100)
    certifications: float = Field(default=5, ge=0, le=100)
    title: float = Field(default=0, ge=0, le=100)

    @model_validator(mode="after")
    def _sum_to_100(self) -> ScoringWeights:
        total = sum(self.as_dict().values())
        if abs(total - 100) > 0.01:
            raise ValueError(
                f"Scoring weights must total 100 (got {round(total, 2)})"
            )
        return self

    def as_dict(self) -> dict[str, float]:
        return self.model_dump()


class JobUpdate(BaseModel):
    """Partial update: only fields sent are changed."""

    title: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=20_000)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=120)
    remote_allowed: bool | None = None
    employment_type: EmploymentType | None = None
    mandatory_skills: list[str] | None = Field(default=None, max_length=50)
    preferred_skills: list[str] | None = Field(default=None, max_length=50)
    min_experience_years: float | None = Field(default=None, ge=0, le=50)
    max_experience_years: float | None = Field(default=None, ge=0, le=50)
    min_education: EducationLevel | None = None
    preferred_certifications: list[str] | None = Field(default=None, max_length=30)
    weights: ScoringWeights | None = None
    expected_version: int | None = Field(default=None, ge=1)

    @field_validator("title", mode="before")
    @classmethod
    def _normalise_title(cls, v: str | None) -> str | None:
        if v is None:
            return v
        cleaned = " ".join(v.split())
        if not cleaned:
            raise ValueError("title cannot be blank")
        return cleaned

    @field_validator("department", "location", mode="before")
    @classmethod
    def _normalise_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return v
        cleaned = " ".join(v.split())
        return cleaned or None

    @field_validator("mandatory_skills", "preferred_skills")
    @classmethod
    def _normalise_skills(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        return _clean_skill_list(v)

    @field_validator("preferred_certifications")
    @classmethod
    def _clean_certs(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        seen: dict[str, str] = {}
        for cert in v:
            cert = " ".join(cert.split())
            if cert:
                seen.setdefault(cert.lower(), cert)
        return list(seen.values())


def _clean_skill_list(values: list[str]) -> list[str]:
    """Canonicalise via the taxonomy (so 'Postgres' == 'postgresql'); keep unknown skills lower-cased."""
    from app.nlp.taxonomy import get_taxonomy

    tax = get_taxonomy()
    out: list[str] = []
    for raw in values:
        name = " ".join(raw.split())
        if not name:
            continue
        if len(name) > 60:
            raise ValueError(f"Skill name too long: '{name[:20]}...'")
        canon = tax.canonical(name) or name.lower()
        if canon not in out:
            out.append(canon)
    return out


class JobBase(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=20_000)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=120)
    remote_allowed: bool = False
    employment_type: EmploymentType = EmploymentType.FULL_TIME
    mandatory_skills: list[str] = Field(default_factory=list, max_length=50)
    preferred_skills: list[str] = Field(default_factory=list, max_length=50)
    min_experience_years: float | None = Field(default=None, ge=0, le=50)
    max_experience_years: float | None = Field(default=None, ge=0, le=50)
    min_education: EducationLevel | None = None
    preferred_certifications: list[str] = Field(default_factory=list, max_length=30)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)

    @field_validator("title", "department", "location")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = " ".join(v.split())
        return v or None

    @field_validator("mandatory_skills", "preferred_skills")
    @classmethod
    def _normalise_skills(cls, v: list[str]) -> list[str]:
        return _clean_skill_list(v)

    @field_validator("preferred_certifications")
    @classmethod
    def _clean_certs(cls, v: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for c in v:
            c = " ".join(c.split())
            if c:
                seen.setdefault(c.lower(), c)
        return list(seen.values())

    @model_validator(mode="after")
    def _cross_checks(self) -> JobBase:
        overlap = set(self.mandatory_skills) & set(self.preferred_skills)
        if overlap:
            raise ValueError(f"Skills cannot be both mandatory and preferred: {sorted(overlap)}")
        lo, hi = self.min_experience_years, self.max_experience_years
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("min_experience_years cannot exceed max_experience_years")
        return self


class JobCreate(JobBase):
    pass


class Job(JobBase):
    id: str
    version: int = Field(default=1, ge=1)
    status: JobStatus = JobStatus.ACTIVE
    created_by: str | None = None
    updated_by: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class JobSuggestions(BaseModel):
    """Output of description analysis. Nothing here is applied automatically; a recruiter reviews it."""

    mandatory_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    unclassified_skills: list[str] = Field(default_factory=list)  # mentioned, but required-vs-nice-to-have unclear
    min_experience_years: float | None = None
    max_experience_years: float | None = None
    min_education: EducationLevel | None = None
    employment_type: EmploymentType | None = None
    remote_allowed: bool | None = None
    notes: list[str] = Field(default_factory=list)
