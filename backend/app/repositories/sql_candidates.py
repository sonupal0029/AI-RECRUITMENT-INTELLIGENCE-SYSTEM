
"""SQLAlchemy persistence for candidates, private profiles, audits and matches."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    CandidateAuditRecord,
    CandidateProfileRecord,
    CandidateRecord,
    MatchRecord,
)
from app.schemas.matching import MatchResult
from app.schemas.parsed_resume import ParsedResume


def profile_hash(resume: ParsedResume) -> str:
    profile = {
        "skills": sorted(resume.skill_names()),
        "experience_months": resume.total_experience_months,
        "education": resume.highest_education.value if resume.highest_education else None,
        "certifications": sorted(c.name.lower() for c in resume.certifications),
        "employment_titles": sorted(
            (e.title or "").strip().lower() for e in resume.employment
        ),
    }
    serialized = json.dumps(profile, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class SqlCandidateRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sessions = session_factory

    def add_if_new(
        self,
        *,
        sha256: str,
        file_ext: str,
        filename: str | None,
        retention_days: int,
    ) -> tuple[CandidateRecord, bool]:
        with self._sessions() as session:
            existing = session.execute(
                select(CandidateRecord).where(CandidateRecord.sha256 == sha256)
            ).scalar_one_or_none()
            if existing is not None:
                return existing, False

            candidate = CandidateRecord(
                id=str(uuid4()),
                sha256=sha256,
                file_ext=file_ext,
                filename=filename,
                status="uploaded",
                profile_json=None,
                expires_at=datetime.now(UTC) + timedelta(days=retention_days),
                created_at=datetime.now(UTC),
            )
            session.add(candidate)
            try:
                session.commit()
                session.refresh(candidate)
                return candidate, True
            except IntegrityError:
                session.rollback()
                existing = session.execute(
                    select(CandidateRecord).where(CandidateRecord.sha256 == sha256)
                ).scalar_one_or_none()
                if existing is None:
                    raise
                return existing, False

    def set_profile(
        self,
        candidate_id: str,
        resume: ParsedResume,
        *,
        status: str,
        mongo_profile_id: str | None = None,
    ) -> CandidateRecord:
        del mongo_profile_id
        profile = {
            "skills": sorted(resume.skill_names()),
            "experience_months": resume.total_experience_months,
            "education_level": (
                resume.highest_education.value if resume.highest_education else None
            ),
        }
        full_profile = resume.model_dump(mode="json")

        with self._sessions() as session:
            candidate = session.get(CandidateRecord, candidate_id)
            if candidate is None:
                raise KeyError(candidate_id)
            if candidate.status in {"erasure_pending", "erased"}:
                raise ValueError("Cannot restore a pending or erased candidate profile")

            candidate.profile_json = profile
            candidate.status = status

            stored = session.get(CandidateProfileRecord, candidate_id)
            if stored is None:
                stored = CandidateProfileRecord(
                    candidate_id=candidate_id,
                    profile_json=full_profile,
                    updated_at=datetime.now(UTC),
                )
                session.add(stored)
            else:
                stored.profile_json = full_profile
                stored.updated_at = datetime.now(UTC)

            session.commit()
            session.refresh(candidate)
            return candidate

    def get(self, candidate_id: str) -> CandidateRecord | None:
        with self._sessions() as session:
            return session.get(CandidateRecord, candidate_id)

    def get_profile(self, candidate_id: str) -> dict[str, object] | None:
        with self._sessions() as session:
            stored = session.get(CandidateProfileRecord, candidate_id)
            if stored is None:
                return None
            return dict(stored.profile_json)

    def list_candidates(
        self,
        *,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[CandidateRecord], int]:
        with self._sessions() as session:
            query = select(CandidateRecord).where(
                CandidateRecord.status.notin_(("erasure_pending", "erased"))
            )
            if status:
                query = query.where(CandidateRecord.status == status)
            records = session.execute(
                query.order_by(CandidateRecord.created_at.desc())
                .offset(offset).limit(limit)
            ).scalars().all()
            count_query = select(CandidateRecord).where(
                CandidateRecord.status.notin_(("erasure_pending", "erased"))
            )
            if status:
                count_query = count_query.where(CandidateRecord.status == status)
            from sqlalchemy import func
            total = session.execute(
                select(func.count()).select_from(count_query.subquery())
            ).scalar_one()
            return list(records), int(total)

    def audit(
        self,
        candidate_id: str,
        *,
        action: str,
        actor: str,
        details: dict[str, object] | None = None,
    ) -> None:
        with self._sessions() as session:
            session.add(CandidateAuditRecord(
                candidate_id=candidate_id,
                action=action,
                actor=actor,
                created_at=datetime.now(UTC),
                details=details,
            ))
            session.commit()

    def analytics_rows(self) -> list[tuple[str, list[str], int | None, str | None, str]]:
        with self._sessions() as session:
            records = session.execute(
                select(CandidateRecord).where(
                    CandidateRecord.status.in_(("extracted", "needs_review")),
                    CandidateRecord.profile_json.is_not(None),
                )
            ).scalars().all()
            return [
                (
                    record.id,
                    record.profile_json.get("skills", []),
                    record.profile_json.get("experience_months"),
                    record.profile_json.get("education_level"),
                    record.status,
                )
                for record in records
                if record.profile_json is not None
            ]

    def mark_erasure_pending(self, candidate_id: str) -> bool:
        """Commit the pending state before private data cleanup begins."""
        with self._sessions() as session:
            candidate = session.get(CandidateRecord, candidate_id)
            if candidate is None or candidate.status == "erased":
                return False

            candidate.status = "erasure_pending"
            session.commit()
            return True

    def anonymise(self, candidate_id: str) -> None:
        with self._sessions() as session:
            candidate = session.get(CandidateRecord, candidate_id)
            if candidate is None:
                return

            session.query(CandidateProfileRecord).filter(
                CandidateProfileRecord.candidate_id == candidate_id
            ).delete(synchronize_session=False)
            session.query(MatchRecord).filter(
                MatchRecord.candidate_id == candidate_id
            ).delete(synchronize_session=False)

            candidate.status = "erased"
            candidate.profile_json = None
            candidate.filename = None
            candidate.sha256 = None
            candidate.file_ext = None
            session.commit()


class SqlMatchRepository:
    def __init__(self, session_factory: sessionmaker[Session]):
        self._sessions = session_factory

    def save(
        self,
        candidate_id: str,
        result: MatchResult,
        *,
        profile_hash_: str,
    ) -> MatchRecord:
        with self._sessions() as session:
            candidate = session.get(CandidateRecord, candidate_id)
            if candidate is None:
                raise KeyError(candidate_id)
            if candidate.status in {"erasure_pending", "erased"}:
                raise ValueError("Cannot save a match for a pending or erased candidate")

            existing = session.execute(
                select(MatchRecord).where(
                    MatchRecord.candidate_id == candidate_id,
                    MatchRecord.job_id == result.job_id,
                    MatchRecord.job_version == result.job_version,
                )
            ).scalar_one_or_none()
            if existing is None:
                existing = MatchRecord(
                    candidate_id=candidate_id,
                    job_id=result.job_id,
                    job_version=result.job_version,
                )
                session.add(existing)

            existing.score = result.total_score
            existing.confidence = result.confidence.value
            existing.profile_hash = profile_hash_
            existing.scored_at = result.scored_at
            session.commit()
            session.refresh(existing)
            return existing

    def latest_scores(
        self, job_id: str, job_version: int
    ) -> dict[str, tuple[float | None, str | None]]:
        with self._sessions() as session:
            records = session.execute(
                select(MatchRecord)
                .join(CandidateRecord, CandidateRecord.id == MatchRecord.candidate_id)
                .where(
                    MatchRecord.job_id == job_id,
                    MatchRecord.job_version == job_version,
                    CandidateRecord.status.in_(("extracted", "needs_review")),
                    CandidateRecord.profile_json.is_not(None),
                )
            ).scalars().all()
            return {
                record.candidate_id: (record.score, record.confidence)
                for record in records
            }

    def erase_candidate(self, candidate_id: str) -> None:
        with self._sessions() as session:
            session.query(MatchRecord).filter(
                MatchRecord.candidate_id == candidate_id
            ).delete(synchronize_session=False)
            session.commit()
