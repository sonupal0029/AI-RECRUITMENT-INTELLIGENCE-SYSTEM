"""PostgreSQL integration tests for SQLAlchemyJobRepository.

These tests must use the isolated recruitment_test database.
They never drop tables or modify the main recruitment database.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ConflictError
from app.db.models import Base, JobRecord, JobVersionRecord
from app.db.session import build_session_factory
from app.repositories.job_repository import JobQuery
from app.repositories.sql_job_repository import SQLAlchemyJobRepository
from app.schemas.job import EmploymentType, Job, JobStatus


@pytest.fixture(scope="module")
def sql_repository() -> Generator[tuple[SQLAlchemyJobRepository, sessionmaker[Session], Engine], None, None]:
    """Create a repository connected only to recruitment_test."""
    database_url = os.getenv("TEST_DATABASE_URL")

    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")

    parsed_url = make_url(database_url)

    if parsed_url.database != "recruitment_test":
        pytest.fail(
            "Safety check failed: TEST_DATABASE_URL must target "
            "'recruitment_test', not another database."
        )

    engine, session_factory = build_session_factory(database_url)

    # Schema creation is restricted to the isolated test database.
    Base.metadata.create_all(bind=engine)

    repository = SQLAlchemyJobRepository(session_factory)

    yield repository, session_factory, engine

    engine.dispose()


@pytest.fixture
def tracked_job_ids(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
) -> Generator[list[str], None, None]:
    """Track test-generated IDs and clean only those records."""
    _, session_factory, _ = sql_repository
    job_ids: list[str] = []

    yield job_ids

    with session_factory() as session:
        if job_ids:
            session.execute(
                delete(JobVersionRecord).where(
                    JobVersionRecord.job_id.in_(job_ids)
                )
            )
            session.execute(
                delete(JobRecord).where(JobRecord.id.in_(job_ids))
            )
            session.commit()


@pytest.fixture
def make_job(tracked_job_ids: list[str]) -> Callable[..., Job]:
    """Factory for valid Job instances with unique IDs."""

    def _make_job(
        *,
        title: str = "Senior Data Engineer",
        status: JobStatus = JobStatus.ACTIVE,
        employment_type: EmploymentType = EmploymentType.FULL_TIME,
        mandatory_skills: list[str] | None = None,
        preferred_skills: list[str] | None = None,
        job_id: str | None = None,
        version: int = 1,
    ) -> Job:
        now = datetime.now(UTC)

        job = Job(
            id=job_id or str(uuid4()),
            version=version,
            status=status,
            title=title,
            description=f"Integration test description for {title}",
            department="Data Engineering",
            location="Hyderabad",
            remote_allowed=True,
            employment_type=employment_type,
            mandatory_skills=mandatory_skills or ["Python", "SQL"],
            preferred_skills=preferred_skills or ["Airflow"],
            created_at=now,
            updated_at=now,
        )

        tracked_job_ids.append(job.id)
        return job

    return _make_job


def test_add_and_get_job(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository
    job = make_job()

    added = repository.add(job)
    retrieved = repository.get(job.id)

    assert added.id == job.id
    assert retrieved is not None
    assert retrieved.id == job.id
    assert retrieved.title == job.title
    assert retrieved.version == 1
    assert retrieved.status is JobStatus.ACTIVE
    assert retrieved.mandatory_skills == job.mandatory_skills


def test_add_duplicate_job_id_raises_value_error(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository
    job = make_job()

    repository.add(job)

    with pytest.raises(ValueError, match="already exists"):
        repository.add(job)


def test_get_deleted_job_visibility(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository

    job = make_job(status=JobStatus.DELETED)
    repository.add(job)

    assert repository.get(job.id) is None

    deleted_job = repository.get(job.id, include_deleted=True)
    assert deleted_job is not None
    assert deleted_job.status is JobStatus.DELETED


def test_save_creates_version_history(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository
    original = make_job()

    repository.add(original)

    updated = original.model_copy(
        update={
            "version": 2,
            "title": "Lead Data Engineer",
            "updated_at": datetime.now(UTC),
        }
    )

    saved = repository.save(updated, snapshot_of=original)

    current = repository.get(original.id)
    history = repository.history(original.id)

    assert saved.version == 2
    assert current is not None
    assert current.version == 2
    assert current.title == "Lead Data Engineer"

    assert len(history) == 1
    assert history[0].version == 1
    assert history[0].title == "Senior Data Engineer"


def test_save_rejects_stale_snapshot(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository
    original = make_job()

    repository.add(original)

    first_update = original.model_copy(
        update={
            "version": 2,
            "title": "Updated by first writer",
            "updated_at": datetime.now(UTC),
        }
    )
    repository.save(first_update, snapshot_of=original)

    stale_update = original.model_copy(
        update={
            "version": 2,
            "title": "Updated by stale writer",
            "updated_at": datetime.now(UTC),
        }
    )

    with pytest.raises(ConflictError):
        repository.save(stale_update, snapshot_of=original)

    current = repository.get(original.id)
    assert current is not None
    assert current.title == "Updated by first writer"
    assert current.version == 2


def test_save_rejects_invalid_version_increment(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository
    original = make_job()

    repository.add(original)

    invalid_update = original.model_copy(
        update={
            "version": 3,
            "title": "Invalid version jump",
            "updated_at": datetime.now(UTC),
        }
    )

    with pytest.raises(ConflictError, match="exactly one greater"):
        repository.save(invalid_update, snapshot_of=original)


def test_search_filters_and_paginates(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository

    first = make_job(
        title="Python Data Engineer",
        mandatory_skills=["Python", "SQL"],
    )
    second = make_job(
        title="Python Analytics Engineer",
        mandatory_skills=["Python", "Tableau"],
    )
    third = make_job(
        title="Java Backend Engineer",
        mandatory_skills=["Java"],
    )

    repository.add(first)
    repository.add(second)
    repository.add(third)

    query = JobQuery(
        status=JobStatus.ACTIVE,
        text="Python",
        skill="python",
        offset=0,
        limit=1,
    )

    page, total = repository.search(query)

    assert total == 2
    assert len(page) == 1
    assert page[0].title in {
        "Python Data Engineer",
        "Python Analytics Engineer",
    }


def test_search_excludes_deleted_jobs(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository

    active = make_job(title="Active Engineer")
    deleted = make_job(
        title="Deleted Engineer",
        status=JobStatus.DELETED,
    )

    repository.add(active)
    repository.add(deleted)

    results, total = repository.search(
        JobQuery(status=None, text="Engineer", offset=0, limit=20)
    )

    result_ids = {job.id for job in results}

    assert active.id in result_ids
    assert deleted.id not in result_ids
    assert total == 1


def test_search_filters_employment_type(
    sql_repository: tuple[
        SQLAlchemyJobRepository, sessionmaker[Session], Engine
    ],
    make_job: Callable[..., Job],
) -> None:
    repository, _, _ = sql_repository

    full_time = make_job(
        title="Full Time Engineer",
        employment_type=EmploymentType.FULL_TIME,
    )
    contract = make_job(
        title="Contract Engineer",
        employment_type=EmploymentType.CONTRACT,
    )

    repository.add(full_time)
    repository.add(contract)

    results, total = repository.search(
        JobQuery(
            status=JobStatus.ACTIVE,
            employment_type=EmploymentType.CONTRACT.value,
            offset=0,
            limit=20,
        )
    )

    assert total == 1
    assert [job.id for job in results] == [contract.id]
