"""PySpark aggregation (used at or above ``spark_row_threshold``, or when forced).

Replaces the legacy analyser, which started a Spark session inside a UI button click and counted skills on a
handful of resumes. Here the session is created once, lazily, and reused; it needs a JVM (Java 17+) on PATH.

Scope note: rows are handed over from the application (already de-identified and loaded from PostgreSQL), so the
*aggregation* runs on Spark but there is no JDBC/Mongo read connector in this phase.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
from typing import TYPE_CHECKING, Any

from app.analytics.common import (
    EXPERIENCE_BUCKETS,
    SCORE_BUCKETS,
    UNKNOWN,
    AnalyticsRow,
    CandidateAgg,
    JobAgg,
    Stats,
)
from app.core.errors import AppError

if TYPE_CHECKING:
    from pyspark.sql import Column, DataFrame, SparkSession

ENGINE = "spark"
_lock = threading.Lock()
_session: SparkSession | None = None


class SparkUnavailableError(AppError):
    status_code = 503
    code = "spark_unavailable"


def spark_available() -> tuple[bool, str]:
    """Cheap pre-check (no session started): pyspark importable and a JVM present."""
    try:
        import pyspark  # noqa: F401
    except ImportError:
        return False, "pyspark is not installed"
    if not (shutil.which("java") or os.environ.get("JAVA_HOME")):
        return False, "Java (17+) was not found on PATH or JAVA_HOME"
    return True, ""


def get_spark(master: str = "local[2]") -> SparkSession:
    global _session
    with _lock:
        if _session is not None:
            return _session
        ok, why = spark_available()
        if not ok:
            raise SparkUnavailableError(f"Spark is unavailable: {why}")
        # Workers must run the SAME interpreter as the driver (a classic cause of PYTHON_VERSION_MISMATCH on
        # machines with several Pythons, e.g. Windows with the py launcher).
        os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
        os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
        from pyspark.sql import SparkSession

        try:
            _session = (
                SparkSession.builder.appName("RecruitmentAnalytics")
                .master(master)
                .config("spark.ui.enabled", "false")
                .config("spark.sql.shuffle.partitions", "4")
                .config("spark.driver.bindAddress", "127.0.0.1")
                .config("spark.sql.session.timeZone", "UTC")
                .getOrCreate()
            )
        except Exception as exc:  # JVM failed to start, bad master URL, ...
            raise SparkUnavailableError(f"Spark could not start: {type(exc).__name__}") from exc
        _session.sparkContext.setLogLevel("ERROR")
        return _session


def stop_spark() -> None:
    global _session
    with _lock:
        if _session is not None:
            _session.stop()
            _session = None


def _frame(spark: SparkSession, rows: list[AnalyticsRow]) -> DataFrame:
    from pyspark.sql.types import ArrayType, DoubleType, IntegerType, StringType, StructField, StructType

    schema = StructType(
        [
            StructField("skills", ArrayType(StringType()), False),
            StructField("months", IntegerType(), True),
            StructField("education", StringType(), True),
            StructField("status", StringType(), True),
            StructField("score", DoubleType(), True),
            StructField("confidence", StringType(), True),
        ]
    )
    data = [
        (sorted(set(r.skills)), r.experience_months, r.education_level, r.status, r.score, r.confidence) for r in rows
    ]
    return spark.createDataFrame(data, schema)


def _bucket_col(col: Column, table: list[Any]) -> Column:
    from pyspark.sql import functions as F

    expr = F.when(col.isNull(), F.lit(UNKNOWN))
    for label, lo, hi in table:
        cond = col >= F.lit(lo)
        if hi is not None:
            cond = cond & (col < F.lit(hi))
        expr = expr.when(cond, F.lit(label))
    return expr.otherwise(F.lit(UNKNOWN))


def _counts(df: DataFrame, column: str) -> dict[str, int]:
    from pyspark.sql import functions as F

    out = df.select(F.coalesce(F.col(column), F.lit(UNKNOWN)).alias("k")).groupBy("k").count().collect()
    return {str(r["k"]): int(r["count"]) for r in out}


def _stats(df: DataFrame, column: str) -> Stats:
    from pyspark.sql import functions as F

    row = df.agg(
        F.count(column).alias("n"),
        F.avg(column).alias("mean"),
        F.expr(f"percentile({column}, 0.5)").alias("median"),  # exact, linear interpolation (same as numpy)
        F.min(column).alias("mn"),
        F.max(column).alias("mx"),
    ).collect()[0]
    if not row["n"]:
        return Stats()
    return Stats(n=int(row["n"]), mean=row["mean"], median=row["median"], minimum=row["mn"], maximum=row["mx"])


def candidate_aggregates(rows: list[AnalyticsRow], master: str = "local[2]") -> CandidateAgg:
    from pyspark.sql import functions as F

    spark = get_spark(master)
    df = _frame(spark, rows).cache()
    try:
        skills = df.select(F.explode("skills").alias("s")).groupBy("s").count().collect()
        enriched = df.withColumn("years", F.col("months") / F.lit(12.0)).withColumn(
            "exp_bucket", _bucket_col(F.col("months"), EXPERIENCE_BUCKETS)
        )
        return CandidateAgg(
            total=df.count(),
            skill_counts={str(r["s"]): int(r["count"]) for r in skills},
            experience_buckets=_counts(enriched, "exp_bucket"),
            experience_stats=_stats(enriched, "years"),
            education_counts=_counts(df, "education"),
            status_counts=_counts(df, "status"),
        )
    finally:
        df.unpersist()


def job_aggregates(rows: list[AnalyticsRow], requirements: list[tuple[str, str]], master: str = "local[2]") -> JobAgg:
    from pyspark.sql import functions as F

    spark = get_spark(master)
    df = _frame(spark, rows).cache()
    try:
        enriched = df.withColumn("score_bucket", _bucket_col(F.col("score"), SCORE_BUCKETS))
        req: dict[tuple[str, str], int] = {}
        if requirements:
            aggs = [
                F.sum(F.when(F.array_contains("skills", skill), 1).otherwise(0)).alias(f"r{i}")
                for i, (skill, _) in enumerate(requirements)
            ]
            row = df.agg(*aggs).collect()[0]
            req = {key: int(row[f"r{i}"] or 0) for i, key in enumerate(requirements)}
        return JobAgg(
            pool=df.count(),
            score_buckets=_counts(enriched, "score_bucket"),
            score_stats=_stats(df, "score"),
            confidence_counts=_counts(df, "confidence"),
            requirement_counts=req,
        )
    finally:
        df.unpersist()
