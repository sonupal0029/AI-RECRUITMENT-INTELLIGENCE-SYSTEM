"""Structured resume profile.

Conventions:
* A field that could not be found is ``None`` / empty and listed in ``unknown_fields``.
  Unknown is never converted into 0, "Unknown" or any other value that looks like evidence.
* Nothing here is used for protected characteristics: no age, gender, photo, nationality, etc.
* Every skill keeps the evidence it was found in so recommendations can be explained later.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field, computed_field


class SkillCategory(StrEnum):
    LANGUAGE = "language"
    FRAMEWORK = "framework"
    DATABASE = "database"
    CLOUD = "cloud"
    DEVOPS = "devops"
    DATA = "data"
    ML = "ml"
    TOOL = "tool"
    SOFT = "soft"


class EducationLevel(StrEnum):
    DOCTORATE = "doctorate"
    MASTERS = "masters"
    BACHELORS = "bachelors"
    DIPLOMA = "diploma"


# Ordering used when comparing levels.
EDUCATION_RANK: dict[EducationLevel, int] = {
    EducationLevel.DIPLOMA: 1,
    EducationLevel.BACHELORS: 2,
    EducationLevel.MASTERS: 3,
    EducationLevel.DOCTORATE: 4,
}


class NameSource(StrEnum):
    HEADER = "header"  # rule-based, top of the document
    NER = "ner"  # spaCy PERSON entity (lower confidence)


class Contact(BaseModel):
    name: str | None = None
    name_source: NameSource | None = None
    email: str | None = None
    other_emails: list[str] = Field(default_factory=list)
    phone: str | None = None  # E.164 when it can be validated
    phone_raw: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None


class SkillEvidence(BaseModel):
    name: str  # canonical name, e.g. "c++"
    category: SkillCategory
    mentions: int = Field(ge=1)
    in_skills_section: bool = False
    evidence: str  # first line the skill was found in (truncated)


class Education(BaseModel):
    level: EducationLevel | None = None
    degree: str | None = None  # as written, e.g. "B.Tech in Computer Science"
    field: str | None = None
    institution: str | None = None
    end_year: int | None = Field(default=None, ge=1950, le=2100)
    evidence: str


class Employment(BaseModel):
    title: str | None = None
    company: str | None = None
    start: date | None = None
    end: date | None = None  # None with is_current=True means "present"
    is_current: bool = False
    months: int | None = Field(default=None, ge=0)
    evidence: str


class Certification(BaseModel):
    name: str
    evidence: str


class Project(BaseModel):
    name: str
    description: str | None = None
    technologies: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    contact: Contact = Field(default_factory=Contact)
    summary: str | None = None
    skills: list[SkillEvidence] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    employment: list[Employment] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)  # human languages only
    total_experience_months: int | None = None  # union of dated jobs; None if no dated job was found
    stated_experience_years: float | None = None  # what the candidate claims ("5+ years"), kept separate
    warnings: list[str] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_experience_years(self) -> float | None:
        if self.total_experience_months is None:
            return None
        return round(self.total_experience_months / 12, 1)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def highest_education(self) -> EducationLevel | None:
        levels = [e.level for e in self.education if e.level]
        return max(levels, key=lambda lv: EDUCATION_RANK[lv]) if levels else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def unknown_fields(self) -> list[str]:
        c = self.contact
        checks = {
            "name": c.name,
            "email": c.email,
            "phone": c.phone or c.phone_raw,
            "location": c.location,
            "skills": self.skills,
            "education": self.education,
            "employment": self.employment,
            "total_experience": self.total_experience_months,
            "certifications": self.certifications,
            "projects": self.projects,
            "languages": self.languages,
        }
        return [k for k, v in checks.items() if v is None or v == []]

    def skill_names(self) -> set[str]:
        return {s.name for s in self.skills}
