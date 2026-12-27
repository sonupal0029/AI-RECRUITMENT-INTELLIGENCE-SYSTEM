"""Builders for synthetic jobs, resumes and scored pools (no real data)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.matching.embeddings import LexicalEmbedder
from app.matching.engine import HybridMatcher
from app.ranking.service import CandidateEntry
from app.schemas.job import Job
from app.schemas.parsed_resume import (
    Certification,
    Contact,
    Education,
    EducationLevel,
    Employment,
    ParsedResume,
    SkillCategory,
    SkillEvidence,
)

DESC = "Build Spark and Kafka streaming pipelines on AWS using Python and SQL. Own data quality and orchestration."


def make_job(**kw: Any) -> Job:
    base = dict(
        id="job-1",
        title="Senior Data Engineer",
        description=DESC,
        mandatory_skills=["python", "sql", "spark", "aws"],
        preferred_skills=["airflow", "docker"],
        min_experience_years=5,
        min_education=EducationLevel.BACHELORS,
        preferred_certifications=["AWS Certified Developer"],
    )
    return Job(**{**base, **kw})


def make_resume(
    name: str = "Jane Testwell",
    email: str | None = None,
    skills: tuple[str, ...] = ("python", "sql", "spark", "aws", "docker"),
    months: int | None = 96,
    edu: EducationLevel | None = EducationLevel.BACHELORS,
    certs: tuple[str, ...] = ("AWS Certified Developer - Associate",),
    titles: tuple[str, ...] = ("Data Engineer",),
) -> ParsedResume:
    jobs = [
        Employment(
            title=t,
            company="Acme",
            start=date(2018, 1, 1),
            end=date(2026, 1, 1),
            months=months,
            evidence=f"{t} at Acme",
        )
        for t in titles
    ]
    return ParsedResume(
        contact=Contact(name=name, email=email or (f"{name.split()[0].lower()}@example.test" if name else None)),
        skills=[SkillEvidence(name=s, category=SkillCategory.TOOL, mentions=1, evidence=f"I use {s}") for s in skills],
        education=[Education(level=edu, degree="B.Tech", evidence="B.Tech CS")] if edu else [],
        employment=jobs if months is not None else [],
        certifications=[Certification(name=c, evidence=c) for c in certs],
        total_experience_months=months,
        summary=f"Engineer working with {', '.join(skills)}." if skills else None,
    )


def entries_for(job: Job, resumes: dict[str, ParsedResume]) -> list[CandidateEntry]:
    m = HybridMatcher(LexicalEmbedder())
    return [CandidateEntry(cid, r, m.score(job, r, candidate_id=cid)) for cid, r in resumes.items()]


def sample_pool(job: Job | None = None) -> tuple[Job, list[CandidateEntry]]:
    job = job or make_job()
    resumes = {
        "a": make_resume("Alice Alpha", skills=("python", "sql", "spark", "aws", "airflow", "docker"), months=120),
        "b": make_resume("Bob Beta", skills=("python", "sql"), months=36, edu=EducationLevel.DIPLOMA, certs=()),
        "c": make_resume(
            "Cara Gamma", skills=("python", "sql", "spark", "aws"), months=None, edu=None, certs=(), titles=()
        ),
        "d": make_resume(
            "Dev Delta", skills=("docker",), months=72, edu=EducationLevel.MASTERS, titles=("Data Analyst",)
        ),
        "e": make_resume("Erin Epsilon", skills=(), months=None, edu=None, certs=(), titles=()),  # nothing to score
    }
    return job, entries_for(job, resumes)
