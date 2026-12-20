"""Build analytics rows from the database (de-identified: ids, skills, numbers only)."""

from __future__ import annotations

from app.analytics.common import AnalyticsRow
from app.repositories.sql_candidates import SqlCandidateRepository, SqlMatchRepository
from app.schemas.job import Job


def candidate_rows(candidates: SqlCandidateRepository) -> list[AnalyticsRow]:
    return [
        AnalyticsRow(cid, tuple(skills), months, edu, status)
        for cid, skills, months, edu, status in candidates.analytics_rows()
    ]


def job_rows(job: Job, candidates: SqlCandidateRepository, matches: SqlMatchRepository) -> list[AnalyticsRow]:
    """The pool is the candidates scored against THIS job version; unscorable ones stay in with score=None."""
    scores = matches.latest_scores(job.id, job.version)
    return [
        AnalyticsRow(cid, tuple(skills), months, edu, status, *scores[cid])
        for cid, skills, months, edu, status in candidates.analytics_rows()
        if cid in scores
    ]
