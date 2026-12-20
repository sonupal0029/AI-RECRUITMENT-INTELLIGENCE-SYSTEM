"""Definitions shared by both engines so they cannot drift apart."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.analytics import CountItem, Distribution, NumericSummary

# Experience buckets in MONTHS: [lo, hi). Labels are what the API/dashboard show.
EXPERIENCE_BUCKETS: list[tuple[str, int, int | None]] = [
    ("<1y", 0, 12),
    ("1-3y", 12, 36),
    ("3-5y", 36, 60),
    ("5-8y", 60, 96),
    ("8-12y", 96, 144),
    ("12y+", 144, None),
]
# Score buckets: [lo, hi) except the last, which includes 100.
SCORE_BUCKETS: list[tuple[str, float, float | None]] = [
    (f"{lo}-{lo + 10}", float(lo), float(lo + 10) if lo < 90 else None) for lo in range(0, 100, 10)
]
UNKNOWN = "unknown"


@dataclass(frozen=True)
class AnalyticsRow:
    """One candidate, reduced to non-identifying facts. ``score``/``confidence`` only matter for job analytics."""

    candidate_id: str
    skills: tuple[str, ...]
    experience_months: int | None
    education_level: str | None
    status: str
    score: float | None = None
    confidence: str | None = None


@dataclass
class Stats:
    n: int = 0
    mean: float | None = None
    median: float | None = None
    minimum: float | None = None
    maximum: float | None = None


@dataclass
class CandidateAgg:
    total: int
    skill_counts: dict[str, int]
    experience_buckets: dict[str, int]  # includes UNKNOWN
    experience_stats: Stats  # in YEARS
    education_counts: dict[str, int]  # includes UNKNOWN
    status_counts: dict[str, int]


@dataclass
class JobAgg:
    pool: int
    score_buckets: dict[str, int]  # includes UNKNOWN (= unscored)
    score_stats: Stats
    confidence_counts: dict[str, int]  # includes UNKNOWN
    requirement_counts: dict[tuple[str, str], int]  # (skill, kind) -> candidates listing it


def share(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


def sorted_items(counts: dict[str, int], total: int, *, top: int | None = None) -> list[CountItem]:
    """Deterministic order: count desc, then label asc."""
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [CountItem(label=k, count=v, share=share(v, total)) for k, v in items[:top] if v > 0]


def ordered_buckets(counts: dict[str, int], labels: list[str], total: int) -> list[CountItem]:
    return [CountItem(label=lb, count=counts.get(lb, 0), share=share(counts.get(lb, 0), total)) for lb in labels]


def _r(v: float | None) -> float | None:
    return None if v is None else round(float(v), 2)


def summary(s: Stats) -> NumericSummary:
    return NumericSummary(n=s.n, mean=_r(s.mean), median=_r(s.median), minimum=_r(s.minimum), maximum=_r(s.maximum))


def distribution(counts: dict[str, int], labels: list[str], total: int, stats: Stats) -> Distribution:
    return Distribution(
        buckets=ordered_buckets(counts, labels, total), unknown=counts.get(UNKNOWN, 0), summary=summary(stats)
    )
