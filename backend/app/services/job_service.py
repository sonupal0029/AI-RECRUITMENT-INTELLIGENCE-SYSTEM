"""Job management use-cases: create, edit, archive/unarchive, delete, list, history."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.repositories.job_repository import JobQuery, JobRepository
from app.schemas.job import Job, JobBase, JobCreate, JobStatus, JobUpdate

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 200


class JobService:
    def __init__(self, repo: JobRepository) -> None:
        self.repo = repo

    # ------------------------------------------------------------------ create / read
    def create(self, data: JobCreate, *, actor: str | None = None) -> Job:
        job = Job(id=str(uuid.uuid4()), created_by=actor, updated_by=actor, **data.model_dump())
        self.repo.add(job)
        logger.info("job.created", extra={"job_id": job.id, "actor": actor})
        return job

    def get(self, job_id: str) -> Job:
        job = self.repo.get(job_id)
        if job is None:
            raise NotFoundError("Job not found", details={"job_id": job_id})
        return job

    def list_jobs(
        self,
        *,
        status: JobStatus | None = JobStatus.ACTIVE,
        text: str | None = None,
        employment_type: str | None = None,
        skill: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Job], int]:
        if status is JobStatus.DELETED:
            raise ValidationFailed("Deleted jobs cannot be listed")
        if offset < 0 or not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValidationFailed(f"offset must be >= 0 and limit between 1 and {MAX_PAGE_SIZE}")
        from app.nlp.taxonomy import get_taxonomy

        if skill:
            skill = get_taxonomy().canonical(skill) or skill.lower()
        return self.repo.search(JobQuery(status, text, employment_type, skill, offset, limit))

    def history(self, job_id: str) -> list[Job]:
        """Previous versions, oldest first. Used to reproduce what a past evaluation was scored against."""
        self.get(job_id)
        return self.repo.history(job_id)

    def get_version(self, job_id: str, version: int) -> Job:
        current = self.get(job_id)
        if current.version == version:
            return current
        for old in self.repo.history(job_id):
            if old.version == version:
                return old
        raise NotFoundError("Job version not found", details={"job_id": job_id, "version": version})

    # ------------------------------------------------------------------ update
    def update(self, job_id: str, patch: JobUpdate, *, actor: str | None = None) -> Job:
        current = self.get(job_id)
        if current.status is JobStatus.ARCHIVED:
            raise ConflictError("Archived jobs cannot be edited; unarchive first")
        if patch.expected_version is not None and patch.expected_version != current.version:
            raise ConflictError(
                "Job was modified by someone else",
                details={"current_version": current.version, "expected_version": patch.expected_version},
            )
        changes = patch.model_dump(exclude_unset=True, exclude={"expected_version"})
        if not changes:
            return current
        # Re-validate the merged document so cross-field rules (weights, overlap, experience range) still hold.
        merged = {**JobBase(**{k: getattr(current, k) for k in JobBase.model_fields}).model_dump(), **changes}
        try:
            validated = JobBase(**merged)
        except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
            raise ValidationFailed("Invalid job update", details=_error_details(exc)) from exc
        updated = current.model_copy(
            update={
                **{k: getattr(validated, k) for k in JobBase.model_fields},  # keep typed sub-models (weights)
                "version": current.version + 1,
                "updated_by": actor,
                "updated_at": datetime.now(UTC),
            }
        )
        self.repo.save(updated, snapshot_of=current)
        logger.info(
            "job.updated",
            extra={"job_id": job_id, "actor": actor, "version": updated.version, "fields": sorted(changes)},
        )
        return updated

    # ------------------------------------------------------------------ lifecycle
    def archive(self, job_id: str, *, actor: str | None = None) -> Job:
        return self._set_status(job_id, JobStatus.ARCHIVED, actor, allowed_from={JobStatus.ACTIVE})

    def unarchive(self, job_id: str, *, actor: str | None = None) -> Job:
        return self._set_status(job_id, JobStatus.ACTIVE, actor, allowed_from={JobStatus.ARCHIVED})

    def delete(self, job_id: str, *, actor: str | None = None) -> None:
        """Soft delete: the job disappears from every list but its history and past evaluations remain."""
        self._set_status(job_id, JobStatus.DELETED, actor, allowed_from={JobStatus.ACTIVE, JobStatus.ARCHIVED})

    def _set_status(self, job_id: str, new: JobStatus, actor: str | None, *, allowed_from: set[JobStatus]) -> Job:
        current = self.get(job_id)
        if current.status not in allowed_from:
            raise ConflictError(f"Cannot change status from {current.status.value} to {new.value}")
        updated = current.model_copy(
            update={"status": new, "version": current.version + 1, "updated_by": actor, "updated_at": datetime.now(UTC)}
        )
        self.repo.save(updated, snapshot_of=current)
        logger.info("job.status", extra={"job_id": job_id, "actor": actor, "status": new.value})
        return updated


def _error_details(exc: ValueError) -> list[dict[str, str]]:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        return [{"loc": ".".join(str(x) for x in e["loc"]), "msg": e["msg"]} for e in errors()]
    return [{"loc": "", "msg": str(exc)}]
