"""Engine selection and report assembly.

``auto``  : pandas below ``spark_row_threshold`` rows, Spark at/above it. If Spark is needed but unavailable the
            pandas result is returned with an explicit warning (the answer is the same, only slower).
``pandas``: always pandas.   ``spark``: always Spark; raises ``SparkUnavailableError`` if it cannot run.
"""

from __future__ import annotations

import logging
from typing import Literal

from app.analytics import pandas_engine, spark_engine
from app.analytics.common import (
    EXPERIENCE_BUCKETS,
    SCORE_BUCKETS,
    AnalyticsRow,
    CandidateAgg,
    JobAgg,
    distribution,
    share,
    sorted_items,
)
from app.core.config import Settings
from app.schemas.analytics import CandidateAnalytics, Engine, JobAnalytics, RequirementCoverage
from app.schemas.job import Job

logger = logging.getLogger(__name__)
Mode = Literal["auto", "pandas", "spark"]


class AnalyticsService:
    def __init__(self, settings: Settings) -> None:
        self.threshold = settings.spark_row_threshold
        self.master = settings.spark_master
        self.top_skills = settings.analytics_top_skills

    def _choose(self, n: int, mode: Mode) -> tuple[Engine, list[str]]:
        if mode == "pandas":
            return "pandas", []
        if mode == "spark":
            return "spark", []
        if n < self.threshold:
            return "pandas", []
        ok, why = spark_engine.spark_available()
        if ok:
            return "spark", []
        logger.warning("analytics.spark_unavailable_fallback", extra={"reason": why})
        return "pandas", [f"Spark was selected for {n} rows but is unavailable ({why}); pandas was used instead."]

    def candidates(self, rows: list[AnalyticsRow], *, mode: Mode = "auto") -> CandidateAnalytics:
        engine, warnings = self._choose(len(rows), mode)
        agg: CandidateAgg = (
            spark_engine.candidate_aggregates(rows, self.master)
            if engine == "spark"
            else pandas_engine.candidate_aggregates(rows)
        )
        total = agg.total
        return CandidateAnalytics(
            engine=engine,
            total_candidates=total,
            top_skills=sorted_items(agg.skill_counts, total, top=self.top_skills),
            experience_years=distribution(
                agg.experience_buckets, [b[0] for b in EXPERIENCE_BUCKETS], total, agg.experience_stats
            ),
            education=sorted_items(agg.education_counts, total),
            status=sorted_items(agg.status_counts, total),
            warnings=warnings,
        )

    def job(self, job: Job, rows: list[AnalyticsRow], *, mode: Mode = "auto") -> JobAnalytics:
        """``rows`` = the candidates that were scored for this job (with ``score``/``confidence`` filled in)."""
        engine, warnings = self._choose(len(rows), mode)
        reqs = [(s, "mandatory") for s in job.mandatory_skills] + [(s, "preferred") for s in job.preferred_skills]
        agg: JobAgg = (
            spark_engine.job_aggregates(rows, reqs, self.master)
            if engine == "spark"
            else pandas_engine.job_aggregates(rows, reqs)
        )
        scored = agg.score_stats.n
        total = agg.pool
        return JobAnalytics(
            engine=engine,
            job_id=job.id,
            job_version=job.version,
            pool_size=total,
            scored=scored,
            unscored=total - scored,
            score_distribution=distribution(agg.score_buckets, [b[0] for b in SCORE_BUCKETS], total, agg.score_stats),
            confidence=sorted_items(agg.confidence_counts, total),
            requirement_coverage=[
                RequirementCoverage(
                    skill=s,
                    kind=k,
                    candidates=agg.requirement_counts[(s, k)],
                    share=share(agg.requirement_counts[(s, k)], total),
                )
                for s, k in reqs
            ],
            warnings=warnings,
        )
