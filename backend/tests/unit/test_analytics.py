"""Analytics: hand-computed numbers, pandas/Spark parity, engine selection, privacy."""

import random
from collections.abc import Iterator
from typing import Any, Literal

import pytest

from app.analytics import spark_engine
from app.analytics.common import AnalyticsRow
from app.analytics.service import AnalyticsService
from app.core.config import Settings
from tests.fixtures.matching import make_job

ok, why = spark_engine.spark_available()
needs_spark = pytest.mark.skipif(not ok, reason=f"Spark unavailable: {why}")
Mode = Literal["auto", "pandas", "spark"]


@pytest.fixture(scope="module", autouse=True)
def _stop_spark_at_end() -> Iterator[None]:
    yield
    spark_engine.stop_spark()


def svc(**kw: Any) -> AnalyticsService:
    return AnalyticsService(Settings(_env_file=None, environment="test", **kw))


def R(
    i: int,
    skills: list[str],
    months: int | None,
    edu: str | None,
    status: str,
    score: float | None = None,
    conf: str | None = None,
) -> AnalyticsRow:
    return AnalyticsRow(f"c{i}", tuple(skills), months, edu, status, score, conf)


HAND = [
    R(1, ["python", "sql"], 30, "bachelors", "extracted", 85.5, "high"),
    R(2, ["python"], 12, "masters", "extracted", 40.0, "medium"),
    R(3, [], None, None, "needs_review", None, None),
    R(4, ["python", "python", "java"], 144, "bachelors", "extracted", 100.0, "high"),
    R(5, ["sql"], 0, "bachelors", "extracted", 9.99, "low"),
    R(6, ["java"], 59, "masters", "extracted", 10.0, "low"),
]
ENGINES = ["pandas", pytest.param("spark", marks=needs_spark)]


def labels(items: Any) -> dict[str, int]:
    return {i.label: i.count for i in items}


@pytest.mark.parametrize("mode", ENGINES)
def test_candidate_analytics_match_hand_calculation(mode: Mode) -> None:
    r = svc().candidates(HAND, mode=mode)
    assert r.engine == mode and r.total_candidates == 6
    assert [(i.label, i.count) for i in r.top_skills] == [
        ("python", 3),
        ("java", 2),
        ("sql", 2),
    ]  # dup skill counted once
    assert r.top_skills[0].share == 0.5
    exp = r.experience_years
    assert labels(exp.buckets) == {
        "<1y": 1,
        "1-3y": 2,
        "3-5y": 1,
        "5-8y": 0,
        "8-12y": 0,
        "12y+": 1,
    }
    assert exp.unknown == 1
    # unknown experience is excluded from the statistics, not counted as 0 years
    assert (
        exp.summary.n,
        exp.summary.mean,
        exp.summary.median,
        exp.summary.minimum,
        exp.summary.maximum,
    ) == (
        5,
        4.08,
        2.5,
        0.0,
        12.0,
    )
    assert labels(r.education) == {"bachelors": 3, "masters": 2, "unknown": 1}
    assert labels(r.status) == {"extracted": 5, "needs_review": 1}


@pytest.mark.parametrize("mode", ENGINES)
def test_job_analytics_match_hand_calculation(mode: Mode) -> None:
    job = make_job(mandatory_skills=["python"], preferred_skills=["sql"])
    r = svc().job(job, HAND, mode=mode)
    assert (r.pool_size, r.scored, r.unscored) == (6, 5, 1)
    d = r.score_distribution
    assert labels(d.buckets) == {
        "0-10": 1,
        "10-20": 1,
        "20-30": 0,
        "30-40": 0,
        "40-50": 1,
        "50-60": 0,
        "60-70": 0,
        "70-80": 0,
        "80-90": 1,
        "90-100": 1,
    }
    assert d.unknown == 1  # the unscorable candidate is reported, never bucketed as 0
    assert (
        d.summary.n,
        d.summary.mean,
        d.summary.median,
        d.summary.minimum,
        d.summary.maximum,
    ) == (
        5,
        49.1,
        40.0,
        9.99,
        100.0,
    )
    assert labels(r.confidence) == {"high": 2, "low": 2, "medium": 1, "unknown": 1}
    cov = {(c.skill, c.kind): (c.candidates, c.share) for c in r.requirement_coverage}
    assert cov == {("python", "mandatory"): (3, 0.5), ("sql", "preferred"): (2, 0.3333)}
    assert r.job_id == job.id and r.job_version == job.version


@pytest.mark.parametrize("mode", ENGINES)
def test_empty_input(mode: Mode) -> None:
    r = svc().candidates([], mode=mode)
    assert (
        r.total_candidates == 0
        and r.top_skills == []
        and r.experience_years.summary.mean is None
    )
    assert all(b.count == 0 and b.share is None for b in r.experience_years.buckets)
    j = svc().job(make_job(mandatory_skills=["python"]), [], mode=mode)
    assert j.pool_size == 0 and j.scored == 0 and j.requirement_coverage[0].share is None


def random_rows(n: int, seed: int = 7) -> list[AnalyticsRow]:
    rnd = random.Random(seed)  # noqa: S311 - deterministic test data
    pool = [
        "python",
        "sql",
        "java",
        "spark",
        "aws",
        "docker",
        "airflow",
        "git",
        "c++",
        "react",
    ]
    edges_m = [0, 11, 12, 35, 36, 59, 60, 95, 96, 143, 144, 400]
    edges_s = [0.0, 9.99, 10.0, 49.99, 50.0, 89.99, 90.0, 99.99, 100.0]
    rows: list[AnalyticsRow] = []
    for i in range(n):
        months = (
            None
            if rnd.random() < 0.15
            else (
                rnd.choice(edges_m)
                if rnd.random() < 0.3
                else rnd.randint(0, 300)
            )
        )
        score = (
            None
            if rnd.random() < 0.1
            else (
                rnd.choice(edges_s)
                if rnd.random() < 0.3
                else round(rnd.uniform(0, 100), 2)
            )
        )
        rows.append(
            AnalyticsRow(
                f"c{i}",
                tuple(rnd.choices(pool, k=rnd.randint(0, 6))),
                months,
                rnd.choice([None, "high_school", "bachelors", "masters", "doctorate"]),
                rnd.choice(["extracted", "needs_review"]),
                score,
                None if score is None else rnd.choice(["low", "medium", "high"]),
            )
        )  # fmt: skip
    return rows


@needs_spark
@pytest.mark.slow
def test_pandas_and_spark_give_identical_results_on_random_data() -> None:
    rows = random_rows(1500)
    s = svc()
    a, b = s.candidates(rows, mode="pandas"), s.candidates(rows, mode="spark")
    assert a.engine == "pandas" and b.engine == "spark"
    assert a.model_dump(exclude={"engine"}) == b.model_dump(exclude={"engine"})
    job = make_job(mandatory_skills=["python", "sql"], preferred_skills=["docker", "c++"])
    ja, jb = s.job(job, rows, mode="pandas"), s.job(job, rows, mode="spark")
    assert ja.model_dump(exclude={"engine"}) == jb.model_dump(exclude={"engine"})
    assert ja.scored > 1000 and ja.unscored > 50 and any(
        c.candidates > 0 for c in ja.requirement_coverage
    )


# ------------------------------------------------------------------ engine selection
def test_auto_uses_pandas_below_threshold_and_spark_at_it() -> None:
    s = svc(SPARK_ROW_THRESHOLD=10)
    assert s._choose(9, "auto") == ("pandas", [])
    if ok:
        assert s._choose(10, "auto") == ("spark", [])


def test_auto_falls_back_to_pandas_with_visible_warning_when_spark_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        spark_engine, "spark_available", lambda: (False, "Java (17+) was not found")
    )
    s = svc(SPARK_ROW_THRESHOLD=2)
    r = s.candidates(HAND, mode="auto")
    assert (
        r.engine == "pandas"
        and "unavailable" in r.warnings[0]
        and "Java" in r.warnings[0]
    )
    assert r.total_candidates == 6  # same answer, just not Spark


def test_forced_spark_never_falls_back_silently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(spark_engine, "spark_available", lambda: (False, "no java"))
    monkeypatch.setattr(spark_engine, "_session", None)
    with pytest.raises(spark_engine.SparkUnavailableError, match="no java"):
        svc().candidates(HAND, mode="spark")


# ------------------------------------------------------------------ privacy / fairness
def test_rows_and_reports_have_no_personal_or_protected_fields() -> None:
    assert set(AnalyticsRow.__dataclass_fields__) == {
        "candidate_id",
        "skills",
        "experience_months",
        "education_level",
        "status",
        "score",
        "confidence",
    }  # fmt: skip
    report = (
        svc()
        .job(make_job(mandatory_skills=["python"]), HAND, mode="pandas")
        .model_dump(mode="json")
    )
    keys: set[str] = set()

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            keys.update(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(report)  # compare whole key names (a substring test would trip on "coverage" containing "age")
    assert not keys & {
        "candidate_id",
        "name",
        "email",
        "phone",
        "gender",
        "age",
        "dob",
        "nationality",
    }
    assert "c1" not in str(report)  # no candidate ids either


def test_out_of_range_values_are_unknown_not_misbucketed() -> None:
    r = svc().candidates(
        [R(1, [], -5, None, "extracted"), R(2, [], 24, None, "extracted")],
        mode="pandas",
    )
    assert (
        r.experience_years.unknown == 1
        and labels(r.experience_years.buckets)["1-3y"] == 1
    )
