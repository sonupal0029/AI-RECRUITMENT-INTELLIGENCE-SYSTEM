import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, explode, count, avg, split, size
from pyspark.sql.types import StructType, StructField, StringType, IntegerType, ArrayType
import json
from config import MONGO_URI, MONGO_DB, MONGO_COLLECTION

def create_spark_session():
    """Create a Spark session."""
    spark = SparkSession.builder \
        .appName("RecruitmentAnalytics") \
        .config("spark.mongodb.input.uri", f"{MONGO_URI}{MONGO_DB}.{MONGO_COLLECTION}") \
        .getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark

def load_from_mongo_to_spark(resumes_list):
    """
    Load resumes from a Python list into a Spark DataFrame.
    Explicit schema is used so Spark doesn't fail on None/empty values.
    """
    spark = create_spark_session()

    # Explicit schema — Spark won't guess types from None/empty values
    schema = StructType([
        StructField("filename",         StringType(),            True),
        StructField("name",             StringType(),            True),
        StructField("email",            StringType(),            True),
        StructField("skills",           ArrayType(StringType()), True),
        StructField("skill_count",      IntegerType(),           True),
        StructField("experience_years", IntegerType(),           True),
        StructField("education_level",  StringType(),            True),
    ])

    rows = []
    for r in resumes_list:
        rows.append({
            "filename":         r.get("filename", ""),
            "name":             r.get("name", "Unknown"),
            "email":            r.get("email") or "",
            "skills":           r.get("skills") or [],        # None → []
            "skill_count":      r.get("skill_count") or 0,
            "experience_years": r.get("experience_years") or 0,
            "education_level":  r.get("education_level") or "Unknown"
        })

    df = spark.createDataFrame(rows, schema=schema)
    print(f"\n  [✓] Spark DataFrame created with {df.count()} rows")
    df.printSchema()
    df.show(5, truncate=False)
    return spark, df


'''Analysis Part'''


def analyze_skills(spark, df):
    """Analyze skills across all candidates using Spark."""

    # Explode the skills array so each skill is a separate row
    df_exploded = df.select("name", "experience_years", "education_level",
                             explode(col("skills")).alias("skill"))

    # 1. Top skills across all resumes
    top_skills = df_exploded.groupBy("skill") \
        .agg(count("*").alias("frequency")) \
        .orderBy(col("frequency").desc())

    print("\n=== TOP SKILLS ===")
    top_skills.show(20)

    # 2. Average experience by education level
    avg_exp = df.groupBy("education_level") \
        .agg(avg("experience_years").alias("avg_experience")) \
        .orderBy("education_level")

    print("\n=== AVG EXPERIENCE BY EDUCATION ===")
    avg_exp.show()

    # 3. Skill count distribution
    skill_dist = df.groupBy("skill_count") \
        .agg(count("*").alias("num_candidates")) \
        .orderBy("skill_count")

    print("\n=== SKILL COUNT DISTRIBUTION ===")
    skill_dist.show()

    return df_exploded, top_skills

def filter_candidates(df, required_skills=None, min_experience=0):
    """Filter candidates based on required skills and experience."""
    filtered = df.filter(col("experience_years") >= min_experience)

    if required_skills:
        # Keep candidates who have at least one of the required skills
        from pyspark.sql.functions import array_intersect, size as arr_size, lit, array
        req_array = array(*[lit(s) for s in required_skills])
        filtered = filtered.filter(
            arr_size(array_intersect(col("skills"), req_array)) > 0
        )

    print(f"\n  [✓] Filtered candidates: {filtered.count()}")
    return filtered
