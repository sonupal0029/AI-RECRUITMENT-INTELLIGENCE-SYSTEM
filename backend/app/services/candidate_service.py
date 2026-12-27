
"""Candidate ingestion, profile retrieval, listing and erasure."""

from __future__ import annotations

from typing import Any

from app.analytics.common import AnalyticsRow
from app.core.config import Settings
from app.nlp.parser import ResumeParser
from app.repositories.sql_candidates import SqlCandidateRepository
from app.resume.service import ResumeIngestService
from app.resume.storage import FileStorage
from app.schemas.resume import ResumeStatus


class CandidateService:
    def __init__(
        self,
        settings: Settings,
        repository: SqlCandidateRepository,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.storage = FileStorage(settings.upload_dir)
        self.ingestion = ResumeIngestService(
            self.storage,
            max_bytes=settings.max_upload_mb * 1024 * 1024,
            max_bulk_files=settings.max_bulk_files,
        )
        self.parser = ResumeParser(
            default_phone_region=settings.default_phone_region
        )

    @staticmethod
    def _hide_contact(profile: dict[str, Any]) -> dict[str, Any]:
        safe_profile = dict(profile)
        safe_profile["contact"] = {
            key: None
            for key in (
                "name", "email", "phone", "location",
                "linkedin", "github",
            )
        }
        return safe_profile

    def upload(self, filename: str, data: bytes) -> dict[str, Any]:
        result = self.ingestion.ingest(filename, data)

        if result.status == ResumeStatus.DUPLICATE:
            return {
                "filename": filename,
                "status": "duplicate",
                "candidate_id": None,
                "created": False,
                "possible_duplicates": [],
                "warnings": [],
                "error": "This exact resume file has already been uploaded.",
            }

        if result.status == ResumeStatus.FAILED:
            return {
                "filename": filename,
                "status": "failed",
                "candidate_id": None,
                "created": False,
                "possible_duplicates": [],
                "warnings": [],
                "error": result.error,
            }

        if result.file is None or result.extraction is None:
            raise RuntimeError("Resume ingestion returned incomplete data")

        parsed = self.parser.parse(result.extraction.text)
        candidate_status = (
            "needs_review"
            if result.status == ResumeStatus.NEEDS_REVIEW or parsed.warnings
            else "extracted"
        )

        candidate, created = self.repository.add_if_new(
            sha256=result.file.sha256,
            file_ext=result.file.extension,
            filename=result.file.original_filename,
            retention_days=self.settings.candidate_retention_days,
        )

        if not created:
            return {
                "filename": filename,
                "status": "duplicate",
                "candidate_id": candidate.id,
                "created": False,
                "possible_duplicates": [],
                "warnings": [],
                "error": None,
            }

        try:
            self.repository.set_profile(
                candidate.id,
                parsed,
                status=candidate_status,
            )
        except Exception:
            self.storage.delete(
                result.file.sha256,
                result.file.extension,
            )
            self.repository.anonymise(candidate.id)
            raise

        return {
            "filename": filename,
            "status": candidate_status,
            "candidate_id": candidate.id,
            "created": True,
            "possible_duplicates": [],
            "warnings": list(
                dict.fromkeys(result.extraction.warnings + parsed.warnings)
            ),
            "error": None,
        }

    def list_candidates(
        self,
        *,
        status: str | None = None,
        q: str | None = None,
        include_contact: bool = False,
        offset: int = 0,
        limit: int = 50,
        actor: str = "dashboard",
    ) -> tuple[list[dict[str, Any]], int]:
        # Fetch candidates before applying text filtering so pagination
        # applies to the filtered result set.
        records, _ = self.repository.list_candidates(
            status=status,
            offset=0,
            limit=10_000,
        )

        query = q.strip().casefold() if q else ""
        filtered: list[dict[str, Any]] = []

        for record in records:
            profile: dict[str, Any] = self.repository.get_profile(record.id) or {}
            contact: dict[str, Any] = profile.get("contact") or {}
            analytics: dict[str, Any] = record.profile_json or {}

            searchable = [
                contact.get("name"),
                contact.get("email"),
                contact.get("location"),
                *analytics.get("skills", []),
            ]

            if query and not any(
                query in str(value).casefold()
                for value in searchable
                if value is not None
            ):
                continue

            if include_contact:
                self.repository.audit(
                    record.id,
                    action="contact_access",
                    actor=actor,
                )

            filtered.append({
                "id": record.id,
                "name": contact.get("name") if include_contact else None,
                "email": contact.get("email") if include_contact else None,
                "phone": contact.get("phone") if include_contact else None,
                "location": contact.get("location") if include_contact else None,
                "status": record.status,
                "skills": analytics.get("skills", []),
                "experience_years": (
                    float(analytics["experience_months"]) / 12
                    if isinstance(analytics.get("experience_months"), (int, float))
                    else None
                ),
                "highest_education": analytics.get("education_level"),
                "possible_duplicate_of": [],
                "created_at": record.created_at,
                "retention_expires_at": record.expires_at,
            })

        total = len(filtered)
        return filtered[offset:offset + limit], total

    def get_candidate(
        self,
        candidate_id: str,
        *,
        include_contact: bool = False,
        actor: str = "dashboard",
    ) -> dict[str, Any] | None:
        record = self.repository.get(candidate_id)

        if record is None or record.status in {"erasure_pending", "erased"}:
            return None

        profile = self.repository.get_profile(candidate_id)

        if profile is None:
            return None

        if include_contact:
            self.repository.audit(
                candidate_id,
                action="contact_access",
                actor=actor,
            )
        else:
            profile = self._hide_contact(profile)

        return {
            "id": record.id,
            "status": record.status,
            "profile": profile,
            "created_at": record.created_at,
            "retention_expires_at": record.expires_at,
        }

    def get_profile(
        self,
        candidate_id: str,
        *,
        include_contact: bool = False,
        actor: str = "dashboard",
    ) -> dict[str, Any] | None:
        record = self.repository.get(candidate_id)

        if record is None or record.status in {"erasure_pending", "erased"}:
            return None

        profile = self.repository.get_profile(candidate_id)

        if profile is None:
            return None

        self.repository.audit(
            candidate_id,
            action="profile_access",
            actor=actor,
        )

        if include_contact:
            self.repository.audit(
                candidate_id,
                action="contact_access",
                actor=actor,
            )
            return profile

        return self._hide_contact(profile)

    def delete_candidate(self, candidate_id: str) -> bool:
        """Perform retryable candidate erasure after committing a hidden state."""
        record = self.repository.get(candidate_id)

        if record is None or record.status in {"erasure_pending", "erased"}:
            return False

        if not self.repository.mark_erasure_pending(candidate_id):
            return False

        self.repository.audit(
            candidate_id,
            action="erasure_requested",
            actor="erasure_admin",
            details={"status": "erasure_pending"},
        )

        # Filesystem errors propagate; the candidate remains pending for retry.
        if record.sha256 and record.file_ext:
            self.storage.delete(record.sha256, record.file_ext)

        # Remove private profile/match rows and anonymise SQL.
        self.repository.anonymise(candidate_id)

        self.repository.audit(
            candidate_id,
            action="erasure_completed",
            actor="erasure_admin",
            details={"status": "erased"},
        )
        return True

    def analytics_rows(self) -> list[AnalyticsRow]:
        rows = self.repository.analytics_rows()

        return [
            AnalyticsRow(
                candidate_id=candidate_id,
                skills=tuple(skills or ()),
                experience_months=experience_months,
                education_level=education_level,
                status=status,
            )
            for (
                candidate_id,
                skills,
                experience_months,
                education_level,
                status,
            ) in rows
        ]
