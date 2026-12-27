"""SQLAlchemy implementation of the JobRepository protocol."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ConflictError
from app.db.models import JobRecord, JobVersionRecord
from app.repositories.job_repository import JobQuery
from app.schemas.job import Job, JobStatus


class SQLAlchemyJobRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sessions = session_factory

    @staticmethod
    def _payload(job: Job) -> dict[str, object]:
        return job.model_dump(mode="json")

    @staticmethod
    def _job(payload: dict[str, object]) -> Job:
        return Job.model_validate(payload)

    @staticmethod
    def _is_duplicate_job_id(exc: IntegrityError) -> bool:
        """Identify a PostgreSQL duplicate jobs primary-key violation."""
        original = exc.orig

        sqlstate = getattr(original, "sqlstate", None)
        if sqlstate != "23505":
            return False

        diagnostic = getattr(original, "diag", None)
        constraint_name = getattr(diagnostic, "constraint_name", None)

        return constraint_name == "jobs_pkey"

    def add(self, job: Job) -> Job:
        payload = self._payload(job)

        with self._sessions() as session:
            record = JobRecord(
                id=job.id,
                version=job.version,
                status=job.status.value,
                created_at=job.created_at,
                updated_at=job.updated_at,
                payload=payload,
            )

            session.add(record)

            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()

                if self._is_duplicate_job_id(exc):
                    raise ValueError(
                        f"Job {job.id} already exists"
                    ) from exc

                raise
            except Exception:
                session.rollback()
                raise

        return job

    def get(
        self,
        job_id: str,
        *,
        include_deleted: bool = False,
    ) -> Job | None:
        with self._sessions() as session:
            record = session.get(JobRecord, job_id)

            if record is None:
                return None

            if (
                record.status == JobStatus.DELETED.value
                and not include_deleted
            ):
                return None

            return self._job(record.payload)

    def save(self, job: Job, *, snapshot_of: Job) -> Job:
        with self._sessions() as session:
            try:
                record = session.execute(
                    select(JobRecord)
                    .where(JobRecord.id == job.id)
                    .with_for_update()
                ).scalar_one_or_none()

                if record is None:
                    raise KeyError(job.id)

                if record.version != snapshot_of.version:
                    raise ConflictError(
                        "Job was modified by someone else",
                        details={
                            "current_version": record.version,
                            "expected_version": snapshot_of.version,
                        },
                    )

                if job.version != snapshot_of.version + 1:
                    raise ConflictError(
                        "New job version must be exactly one greater "
                        "than the previous version",
                        details={
                            "current_version": record.version,
                            "expected_version": snapshot_of.version + 1,
                        },
                    )

                session.add(
                    JobVersionRecord(
                        job_id=snapshot_of.id,
                        version=snapshot_of.version,
                        created_at=snapshot_of.updated_at,
                        payload=self._payload(snapshot_of),
                    )
                )

                record.version = job.version
                record.status = job.status.value
                record.created_at = job.created_at
                record.updated_at = job.updated_at
                record.payload = self._payload(job)

                session.commit()

            except Exception:
                session.rollback()
                raise

        return job

    def search(self, query: JobQuery) -> tuple[list[Job], int]:
        with self._sessions() as session:
            records = session.execute(
                select(JobRecord).where(
                    JobRecord.status != JobStatus.DELETED.value
                )
            ).scalars().all()

            jobs = [
                self._job(record.payload)
                for record in records
            ]

        if query.status is not None:
            jobs = [
                job for job in jobs
                if job.status is query.status
            ]

        if query.text:
            text = query.text.lower()

            jobs = [
                job for job in jobs
                if text in job.title.lower()
                or text in job.description.lower()
                or text in (job.department or "").lower()
            ]

        if query.employment_type:
            jobs = [
                job for job in jobs
                if job.employment_type.value == query.employment_type
            ]

        if query.skill:
            skill = query.skill.lower()

            jobs = [
                job for job in jobs
                if skill in job.mandatory_skills
                or skill in job.preferred_skills
            ]

        jobs.sort(
            key=lambda job: (job.updated_at, job.id),
            reverse=True,
        )

        total = len(jobs)

        return jobs[query.offset:query.offset + query.limit], total

    def history(self, job_id: str) -> list[Job]:
        with self._sessions() as session:
            records = session.execute(
                select(JobVersionRecord)
                .where(JobVersionRecord.job_id == job_id)
                .order_by(JobVersionRecord.version.asc())
            ).scalars().all()

            return [
                self._job(record.payload)
                for record in records
            ]


# Compatibility alias used by analytics contract tests.
SqlJobRepository = SQLAlchemyJobRepository
