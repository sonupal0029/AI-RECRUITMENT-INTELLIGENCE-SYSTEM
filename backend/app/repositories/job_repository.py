"""Job persistence interface and an in-memory implementation.

The SQLAlchemy implementation replaces ``InMemoryJobRepository`` in Phase 8 behind the same protocol,
so services and tests do not change. The in-memory version is thread-safe and fully functional
(used by tests and for running without a database).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

from app.core.errors import ConflictError
from app.schemas.job import Job, JobStatus


@dataclass(frozen=True)
class JobQuery:
    status: JobStatus | None = JobStatus.ACTIVE  # None = active + archived (never deleted)
    text: str | None = None
    employment_type: str | None = None
    skill: str | None = None
    offset: int = 0
    limit: int = 50


class JobRepository(Protocol):
    def add(self, job: Job) -> Job: ...
    def get(self, job_id: str, *, include_deleted: bool = False) -> Job | None: ...
    def save(self, job: Job, *, snapshot_of: Job) -> Job: ...
    def search(self, query: JobQuery) -> tuple[list[Job], int]: ...
    def history(self, job_id: str) -> list[Job]: ...


class InMemoryJobRepository:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._history: dict[str, list[Job]] = {}
        self._lock = threading.RLock()

    def add(self, job: Job) -> Job:
        with self._lock:
            if job.id in self._jobs:
                raise ValueError(f"Job {job.id} already exists")
            self._jobs[job.id] = job.model_copy(deep=True)
            self._history[job.id] = []
            return job

    def get(self, job_id: str, *, include_deleted: bool = False) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or (job.status is JobStatus.DELETED and not include_deleted):
                return None
            return job.model_copy(deep=True)

    def save(self, job: Job, *, snapshot_of: Job) -> Job:
        """Atomically save a new version, rejecting stale writes."""
        with self._lock:
            stored = self._jobs.get(job.id)
            if stored is None:
                raise KeyError(job.id)

            if stored.version != snapshot_of.version:
                raise ConflictError(
                    "Job was modified by someone else",
                    details={
                        "current_version": stored.version,
                        "expected_version": snapshot_of.version,
                    },
                )

            if job.version != snapshot_of.version + 1:
                raise ConflictError(
                    "New job version must be exactly one greater than the previous version",
                    details={
                        "current_version": stored.version,
                        "expected_version": snapshot_of.version + 1,
                    },
                )

            self._history[job.id].append(snapshot_of.model_copy(deep=True))
            self._jobs[job.id] = job.model_copy(deep=True)
            return job

    def search(self, query: JobQuery) -> tuple[list[Job], int]:
        with self._lock:
            rows = [j for j in self._jobs.values() if j.status is not JobStatus.DELETED]
            if query.status is not None:
                rows = [j for j in rows if j.status is query.status]
            if query.text:
                t = query.text.lower()
                rows = [
                    j
                    for j in rows
                    if t in j.title.lower() or t in j.description.lower() or t in (j.department or "").lower()
                ]
            if query.employment_type:
                rows = [j for j in rows if j.employment_type.value == query.employment_type]
            if query.skill:
                s = query.skill.lower()
                rows = [j for j in rows if s in j.mandatory_skills or s in j.preferred_skills]
            rows.sort(key=lambda j: (j.updated_at, j.id), reverse=True)
            total = len(rows)
            page = rows[query.offset : query.offset + query.limit]
            return [j.model_copy(deep=True) for j in page], total

    def history(self, job_id: str) -> list[Job]:
        with self._lock:
            return [j.model_copy(deep=True) for j in self._history.get(job_id, [])]
