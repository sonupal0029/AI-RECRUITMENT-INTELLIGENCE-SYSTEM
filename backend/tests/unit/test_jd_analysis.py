from app.matching.jd_analysis import analyze_job_text
from app.repositories.job_repository import InMemoryJobRepository
from app.schemas.job import EmploymentType, JobCreate
from app.schemas.parsed_resume import EducationLevel
from app.services.job_service import JobService

JD_BLOCKS = """Senior Data Engineer (Full-time, Hybrid)

About us
We love data. Our stack includes Kafka and Snowflake.

Requirements:
- 5+ years of experience in data engineering
- Strong Python and SQL
- Experience with Apache Spark and AWS
- Bachelor's degree in Computer Science or related field

Nice to have:
- Airflow, Terraform
- Kubernetes is a plus

Benefits
- Free lunch, Docker-themed mugs
"""


def test_block_structure_drives_classification() -> None:
    r = analyze_job_text(JD_BLOCKS)
    assert r.mandatory_skills == ["python", "sql", "spark", "aws"]
    assert r.preferred_skills == ["airflow", "terraform", "kubernetes"]
    assert r.min_experience_years == 5.0 and r.min_education is EducationLevel.BACHELORS
    assert r.employment_type is EmploymentType.FULL_TIME


def test_unclear_skills_are_not_guessed() -> None:
    r = analyze_job_text(JD_BLOCKS)
    assert r.unclassified_skills == ["kafka", "snowflake"]  # only mentioned in "About us"
    assert any("classify" in n for n in r.notes)


def test_benefits_section_skills_ignored() -> None:
    assert "docker" not in analyze_job_text(JD_BLOCKS).model_dump_json()


def test_hybrid_is_not_remote() -> None:
    r = analyze_job_text(JD_BLOCKS)
    assert r.remote_allowed is None and any("Hybrid" in n for n in r.notes)
    assert analyze_job_text("This is a fully remote position.").remote_allowed is True


def test_single_paragraph_classified_per_sentence() -> None:
    r = analyze_job_text("Must know Python. Familiarity with Docker is a plus. Knowledge of Excel and Tableau.")
    assert r.mandatory_skills == ["python"] and r.preferred_skills == ["docker"]
    assert r.unclassified_skills == ["excel", "tableau"]


def test_experience_range_and_type() -> None:
    r = analyze_job_text("Intern - Analyst. 1-3 years experience preferred. Part-time contract.")
    assert (r.min_experience_years, r.max_experience_years) == (1.0, 3.0)
    assert r.employment_type is EmploymentType.INTERNSHIP


def test_required_beats_preferred_when_both_mentioned() -> None:
    r = analyze_job_text("Requirements:\n- Python\n\nNice to have:\n- Python, Go")
    assert r.mandatory_skills == ["python"] and "python" not in r.preferred_skills


def test_short_bullets_are_content_not_headings() -> None:
    r = analyze_job_text("Requirements:\n- Strong Python\n- SQL\n- Git")
    assert r.mandatory_skills == ["python", "sql", "git"]


def test_nothing_detected_is_reported_not_invented() -> None:
    r = analyze_job_text("We are looking for a friendly colleague to join our team.")
    assert not (r.mandatory_skills or r.preferred_skills or r.unclassified_skills)
    assert r.min_experience_years is None and r.min_education is None and r.employment_type is None
    assert any("No experience" in n for n in r.notes)


def test_empty_and_garbage_input() -> None:
    for text in ("", "   \n  ", "@@@ ### 12345", "Requirements:", "x" * 10000):
        analyze_job_text(text)  # must not raise


def test_suggestions_flow_into_a_job_only_after_recruiter_confirms() -> None:
    s = analyze_job_text(JD_BLOCKS)
    svc = JobService(InMemoryJobRepository())
    job = svc.create(
        JobCreate(
            title="Senior Data Engineer",
            description=JD_BLOCKS,
            mandatory_skills=s.mandatory_skills,
            preferred_skills=s.preferred_skills + s.unclassified_skills[:1],  # recruiter's decision on 'kafka'
            min_experience_years=s.min_experience_years,
            min_education=s.min_education,
        )
    )
    assert job.mandatory_skills == ["python", "sql", "spark", "aws"] and "kafka" in job.preferred_skills
