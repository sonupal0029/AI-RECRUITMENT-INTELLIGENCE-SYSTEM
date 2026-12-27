from typing import Any

import pytest
from pydantic import ValidationError

from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.repositories.job_repository import InMemoryJobRepository
from app.schemas.job import EmploymentType, JobCreate, JobStatus, JobUpdate, ScoringWeights
from app.schemas.parsed_resume import EducationLevel
from app.services.job_service import JobService


@pytest.fixture
def svc() -> JobService:
    return JobService(InMemoryJobRepository())


def new_job(**kw: Any) -> JobCreate:
    base = dict(
        title="Senior Data Engineer",
        description="Build pipelines",
        mandatory_skills=["Python", "Postgres"],
        preferred_skills=["Airflow"],
        min_experience_years=3,
        min_education="bachelors",
        location="Pune",
    )
    return JobCreate(**{**base, **kw})


# ---------------------------------------------------------------- weights
def test_default_weights_match_spec_and_sum_to_100() -> None:
    w = ScoringWeights()
    assert (w.skills, w.semantic, w.experience, w.education, w.certifications) == (40, 25, 20, 10, 5)
    assert sum(w.as_dict().values()) == 100


@pytest.mark.parametrize("bad", [dict(skills=50), dict(skills=30, title=-1), dict(skills=101), dict(semantic=0)])
def test_weights_must_total_100_and_be_in_range(bad: Any) -> None:
    with pytest.raises(ValidationError):
        ScoringWeights(**bad)


def test_custom_weights_ok() -> None:
    w = ScoringWeights(skills=50, semantic=20, experience=15, education=5, certifications=0, title=10)
    assert sum(w.as_dict().values()) == 100


# ---------------------------------------------------------------- schema validation
def test_skills_are_canonicalised_and_deduped() -> None:
    j = new_job(mandatory_skills=["Postgres", "PostgreSQL", " Node JS ", "K8s", "Some Niche Tool"])
    assert j.mandatory_skills == ["postgresql", "node.js", "kubernetes", "some niche tool"]


def test_skill_cannot_be_mandatory_and_preferred() -> None:
    with pytest.raises(ValidationError, match="both mandatory and preferred"):
        new_job(mandatory_skills=["Python"], preferred_skills=["python"])


def test_experience_range_validated() -> None:
    with pytest.raises(ValidationError):
        new_job(min_experience_years=5, max_experience_years=2)
    with pytest.raises(ValidationError):
        new_job(min_experience_years=-1)


@pytest.mark.parametrize("title", ["", "ab", "x" * 121])
def test_title_length(title: str) -> None:
    with pytest.raises(ValidationError):
        new_job(title=title)


def test_title_whitespace_collapsed() -> None:
    assert new_job(title="  Senior   Data   Engineer ").title == "Senior Data Engineer"


def test_invalid_enum_rejected() -> None:
    with pytest.raises(ValidationError):
        new_job(employment_type="whenever")


# ---------------------------------------------------------------- JobUpdate schema validation
@pytest.mark.parametrize(
    "payload",
    [
        {"title": "   "},
        {"department": "D" * 101},
        {"location": "L" * 121},
        {"min_experience_years": -1},
        {"min_experience_years": 51},
        {"max_experience_years": -1},
        {"max_experience_years": 51},
        {"mandatory_skills": [f"skill{i}" for i in range(51)]},
        {"preferred_skills": [f"skill{i}" for i in range(51)]},
        {"preferred_certifications": [f"cert{i}" for i in range(31)]},
    ],
)
def test_job_update_rejects_invalid_field_constraints(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        JobUpdate(**payload)


def test_job_update_normalizes_title_and_optional_text() -> None:
    update = JobUpdate(
        title="  Lead   Data Engineer  ",
        department="  Engineering   Team  ",
        location="  Remote   India  ",
    )

    assert update.title == "Lead Data Engineer"
    assert update.department == "Engineering Team"
    assert update.location == "Remote India"


def test_job_update_canonicalizes_and_deduplicates_skills() -> None:
    update = JobUpdate(
        mandatory_skills=["Postgres", "PostgreSQL", " Node JS "],
        preferred_skills=["K8s", "Kubernetes"],
    )

    assert update.mandatory_skills == ["postgresql", "node.js"]
    assert update.preferred_skills == ["kubernetes"]


def test_job_update_cleans_and_deduplicates_certifications() -> None:
    update = JobUpdate(
        preferred_certifications=[
            " AWS Certified ",
            "aws certified",
            "  Azure Certification ",
        ]
    )

    assert update.preferred_certifications == [
        "AWS Certified",
        "Azure Certification",
    ]


# ---------------------------------------------------------------- service CRUD
def test_create_get_list(svc: JobService) -> None:
    j = svc.create(new_job(), actor="u1")
    assert j.version == 1 and j.status is JobStatus.ACTIVE and j.created_by == "u1"
    assert svc.get(j.id).title == "Senior Data Engineer"
    rows, total = svc.list_jobs()
    assert total == 1 and rows[0].id == j.id


def test_get_missing_raises(svc: JobService) -> None:
    with pytest.raises(NotFoundError):
        svc.get("nope")


def test_update_partial_bumps_version_and_keeps_history(svc: JobService) -> None:
    j = svc.create(new_job())
    u = svc.update(j.id, JobUpdate(title="Lead Data Engineer", location="Remote"), actor="u2")
    assert u.version == 2 and u.title == "Lead Data Engineer" and u.updated_by == "u2"
    assert u.mandatory_skills == j.mandatory_skills  # untouched
    hist = svc.history(j.id)
    assert [h.version for h in hist] == [1] and hist[0].title == "Senior Data Engineer"
    assert (
        svc.get_version(j.id, 1).title == "Senior Data Engineer"
        and svc.get_version(j.id, 2).title == "Lead Data Engineer"
    )


def test_update_revalidates_cross_field_rules(svc: JobService) -> None:
    j = svc.create(new_job())
    with pytest.raises(ValidationFailed):
        svc.update(j.id, JobUpdate(preferred_skills=["python"]))  # python is mandatory
    with pytest.raises(ValidationFailed):
        svc.update(j.id, JobUpdate(max_experience_years=1))  # below min of 3
    with pytest.raises(ValidationFailed):
        svc.update(j.id, JobUpdate(title=None))  # title is required
    assert svc.get(j.id).version == 1  # failed updates change nothing


def test_update_weights(svc: JobService) -> None:
    j = svc.create(new_job())
    w = ScoringWeights(skills=60, semantic=20, experience=10, education=5, certifications=5, title=0)
    u = svc.update(j.id, JobUpdate(weights=w))
    assert isinstance(u.weights, ScoringWeights) and u.weights.skills == 60 and svc.get(j.id).weights.skills == 60


def test_update_can_clear_optional_field(svc: JobService) -> None:
    j = svc.create(new_job())
    assert svc.update(j.id, JobUpdate(location=None)).location is None


def test_noop_update_does_not_bump_version(svc: JobService) -> None:
    j = svc.create(new_job())
    assert svc.update(j.id, JobUpdate()).version == 1 and svc.history(j.id) == []


def test_optimistic_concurrency(svc: JobService) -> None:
    j = svc.create(new_job())
    svc.update(j.id, JobUpdate(title="Edited by A", expected_version=1))
    with pytest.raises(ConflictError) as e:
        svc.update(j.id, JobUpdate(title="Edited by B", expected_version=1))
    assert e.value.details["current_version"] == 2


def test_repository_rejects_stale_write(svc: JobService) -> None:
    j = svc.create(new_job())

    reader_a = svc.repo.get(j.id)
    reader_b = svc.repo.get(j.id)

    assert reader_a is not None
    assert reader_b is not None

    update_a = reader_a.model_copy(
        update={"title": "Updated by A", "version": 2}
    )
    update_b = reader_b.model_copy(
        update={"title": "Updated by B", "version": 2}
    )

    svc.repo.save(update_a, snapshot_of=reader_a)

    with pytest.raises(ConflictError) as exc:
        svc.repo.save(update_b, snapshot_of=reader_b)

    assert exc.value.details["current_version"] == 2
    assert svc.get(j.id).title == "Updated by A"
    assert [h.version for h in svc.repo.history(j.id)] == [1]


# ---------------------------------------------------------------- lifecycle
def test_archive_unarchive_and_listing(svc: JobService) -> None:
    a, b = svc.create(new_job(title="Job A")), svc.create(new_job(title="Job B"))
    svc.archive(a.id)
    assert [j.id for j in svc.list_jobs()[0]] == [b.id]
    assert [j.id for j in svc.list_jobs(status=JobStatus.ARCHIVED)[0]] == [a.id]
    assert {j.id for j in svc.list_jobs(status=None)[0]} == {a.id, b.id}
    with pytest.raises(ConflictError):
        svc.update(a.id, JobUpdate(title="Nope nope"))  # archived jobs are read-only
    with pytest.raises(ConflictError):
        svc.archive(a.id)
    assert svc.unarchive(a.id).status is JobStatus.ACTIVE


def test_soft_delete_hides_job_but_keeps_history(svc: JobService) -> None:
    j = svc.create(new_job())
    svc.update(j.id, JobUpdate(title="Renamed job"))
    svc.delete(j.id)
    with pytest.raises(NotFoundError):
        svc.get(j.id)
    assert svc.list_jobs(status=None)[1] == 0
    assert [h.version for h in svc.repo.history(j.id)] == [1, 2]  # retained for audit / past evaluations
    with pytest.raises(NotFoundError):
        svc.delete(j.id)


def test_list_filters_search_and_pagination(svc: JobService) -> None:
    for i in range(5):
        svc.create(new_job(title=f"Engineer {i}", mandatory_skills=["Python"]))
    svc.create(
        new_job(
            title="Data Analyst",
            mandatory_skills=["SQL", "Tableau"],
            employment_type=EmploymentType.CONTRACT,
            preferred_skills=[],
            min_experience_years=1,
            min_education=EducationLevel.DIPLOMA,
        )
    )
    assert svc.list_jobs(text="analyst")[1] == 1
    assert svc.list_jobs(skill="TABLEAU")[1] == 1
    assert svc.list_jobs(skill="pyth")[1] == 0  # no fuzzy prefix matching
    assert svc.list_jobs(skill="py")[1] == 5  # alias of python
    assert svc.list_jobs(employment_type="contract")[1] == 1
    page, total = svc.list_jobs(offset=2, limit=2)
    assert total == 6 and len(page) == 2
    with pytest.raises(ValidationFailed):
        svc.list_jobs(limit=0)
    with pytest.raises(ValidationFailed):
        svc.list_jobs(limit=10_000)
    with pytest.raises(ValidationFailed):
        svc.list_jobs(status=JobStatus.DELETED)


def test_each_job_keeps_own_weights(svc: JobService) -> None:
    a = svc.create(new_job(title="Job A"))
    b = svc.create(
        new_job(
            title="Job B",
            weights=ScoringWeights(skills=70, semantic=10, experience=10, education=5, certifications=5, title=0),
        )
    )
    assert svc.get(a.id).weights.skills == 40 and svc.get(b.id).weights.skills == 70


def test_returned_objects_are_copies(svc: JobService) -> None:
    j = svc.create(new_job())
    j.title = "tampered"
    assert svc.get(j.id).title == "Senior Data Engineer"
