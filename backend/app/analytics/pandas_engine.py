"""Exact in-memory aggregation with pandas (used below ``spark_row_threshold``)."""

from __future__ import annotations

import pandas as pd

from app.analytics.common import (
    EXPERIENCE_BUCKETS,
    SCORE_BUCKETS,
    UNKNOWN,
    AnalyticsRow,
    CandidateAgg,
    JobAgg,
    Stats,
)

ENGINE = "pandas"


def _frame(rows: list[AnalyticsRow]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "skills": [sorted(set(r.skills)) for r in rows],
            "months": pd.array([r.experience_months for r in rows], dtype="Float64"),
            "education": [r.education_level for r in rows],
            "status": [r.status for r in rows],
            "score": pd.array([r.score for r in rows], dtype="Float64"),
            "confidence": [r.confidence for r in rows],
        }
    )


def _stats(series: pd.Series) -> Stats:
    known = series.dropna().astype("float64")
    if known.empty:
        return Stats()
    return Stats(
        n=int(known.size),
        mean=float(known.mean()),
        median=float(known.median()),
        minimum=float(known.min()),
        maximum=float(known.max()),
    )


def _bucket(
    value: float | None, table: list[tuple[str, float, float | None]] | list[tuple[str, int, int | None]]
) -> str:
    if value is None or pd.isna(value):
        return UNKNOWN
    for label, lo, hi in table:
        if value >= lo and (hi is None or value < hi):
            return label
    return UNKNOWN  # negative or otherwise out of range: not silently bucketed


def _counts(values: pd.Series) -> dict[str, int]:
    return {str(k): int(v) for k, v in values.fillna(UNKNOWN).value_counts().items()}


def candidate_aggregates(rows: list[AnalyticsRow]) -> CandidateAgg:
    df = _frame(rows)
    skill_counts = _counts(df["skills"].explode().dropna()) if len(df) else {}
    months = df["months"]
    exp_buckets = _counts(months.map(lambda m: _bucket(None if pd.isna(m) else float(m), EXPERIENCE_BUCKETS)))
    stats = _stats(months / 12.0)
    return CandidateAgg(
        total=len(df),
        skill_counts=skill_counts,
        experience_buckets=exp_buckets,
        experience_stats=stats,
        education_counts=_counts(df["education"]),
        status_counts=_counts(df["status"]),
    )


def job_aggregates(rows: list[AnalyticsRow], requirements: list[tuple[str, str]]) -> JobAgg:
    df = _frame(rows)
    score_buckets = _counts(df["score"].map(lambda v: _bucket(None if pd.isna(v) else float(v), SCORE_BUCKETS)))
    req = {
        (skill, kind): int(df["skills"].map(lambda sk, s=skill: s in sk).sum()) if len(df) else 0
        for skill, kind in requirements
    }
    return JobAgg(
        pool=len(df),
        score_buckets=score_buckets,
        score_stats=_stats(df["score"]),
        confidence_counts=_counts(df["confidence"]),
        requirement_counts=req,
    )
