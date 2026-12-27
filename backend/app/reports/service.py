"""CSV report generation and persistent report history."""

from __future__ import annotations

import csv
import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import CandidateRecord, JobRecord, MatchRecord, ReportRecord
from app.db.session import session_scope


class ReportService:
    """Generate privacy-conscious CSV reports and persist their metadata."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        report_dir: Path,
    ) -> None:
        self._sessions = session_factory
        self._report_dir = report_dir.resolve()

    def generate(
        self,
        report_type: str,
        *,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        """Generate a supported CSV report and save its metadata."""
        if report_type not in {"candidate_overview", "job_matching"}:
            raise ValueError("Unsupported report type.")

        if report_type == "job_matching" and not job_id:
            raise ValueError("A job ID is required for a job matching report.")

        report_id = str(uuid.uuid4())
        filename = f"{report_type}-{report_id}.csv"

        self._report_dir.mkdir(parents=True, exist_ok=True)
        final_path = self._report_dir / filename
        temporary_path = self._report_dir / f".{report_id}.tmp"

        try:
            headers, rows = self._build_rows(report_type, job_id)

            with temporary_path.open(
                "w",
                encoding="utf-8-sig",
                newline="",
            ) as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(headers)
                writer.writerows(rows)

            temporary_path.replace(final_path)

            file_bytes = final_path.read_bytes()
            created_at = datetime.now(timezone.utc)

            record = ReportRecord(
                id=report_id,
                report_type=report_type,
                format="csv",
                job_id=job_id,
                created_by=None,
                filename=filename,
                file_path=str(final_path),
                file_sha256=hashlib.sha256(file_bytes).hexdigest(),
                file_size=len(file_bytes),
                params={"report_type": report_type},
                include_contact=False,
                created_at=created_at,
            )

            with session_scope(self._sessions) as session:
                session.add(record)
                serialized = self._serialize(record)

            return serialized

        except Exception:
            temporary_path.unlink(missing_ok=True)
            final_path.unlink(missing_ok=True)
            raise

    def _build_rows(
        self,
        report_type: str,
        job_id: str | None,
    ) -> tuple[list[str], list[list[Any]]]:
        """Build report rows from de-identified database records."""
        with self._sessions() as session:
            if report_type == "candidate_overview":
                return self._candidate_rows(session)

            return self._matching_rows(session, job_id)

    @staticmethod
    def _candidate_rows(
        session: Session,
    ) -> tuple[list[str], list[list[Any]]]:
        records = session.execute(
            select(CandidateRecord)
            .where(
                CandidateRecord.status.in_(("extracted", "needs_review")),
                CandidateRecord.profile_json.is_not(None),
            )
            .order_by(CandidateRecord.created_at.desc())
        ).scalars().all()

        headers = [
            "candidate_id",
            "status",
            "skills",
            "experience_months",
            "education_level",
            "created_at",
        ]

        rows: list[list[Any]] = []

        for candidate in records:
            profile = candidate.profile_json or {}
            skills = profile.get("skills") or []

            rows.append(
                [
                    candidate.id,
                    candidate.status,
                    "; ".join(str(skill) for skill in skills),
                    profile.get("experience_months"),
                    profile.get("education_level"),
                    candidate.created_at.isoformat(),
                ]
            )

        return headers, rows

    @staticmethod
    def _matching_rows(
        session: Session,
        job_id: str | None,
    ) -> tuple[list[str], list[list[Any]]]:
        if not job_id:
            raise ValueError("A job ID is required.")

        current_job = session.get(JobRecord, job_id)
        if current_job is None:
            raise ValueError("Job not found.")

        records = session.execute(
            select(MatchRecord)
            .join(
                CandidateRecord,
                CandidateRecord.id == MatchRecord.candidate_id,
            )
            .where(
                MatchRecord.job_id == job_id,
                MatchRecord.job_version == current_job.version,
                CandidateRecord.status.in_(("extracted", "needs_review")),
            )
            .order_by(
                MatchRecord.job_version.desc(),
                MatchRecord.score.desc().nullslast(),
            )
        ).scalars().all()

        headers = [
            "candidate_id",
            "job_id",
            "job_version",
            "score",
            "confidence",
            "scored_at",
        ]

        rows: list[list[Any]] = [
            [
                match.candidate_id,
                match.job_id,
                match.job_version,
                match.score,
                match.confidence,
                match.scored_at.isoformat(),
            ]
            for match in records
        ]

        return headers, rows

    def list_reports(self, *, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        """Return paginated report metadata without exposing file paths."""
        with self._sessions() as session:
            records = session.execute(
                select(ReportRecord)
                .order_by(ReportRecord.created_at.desc())
                .offset(offset)
                .limit(limit)
            ).scalars().all()

            total = session.scalar(
                select(func.count()).select_from(ReportRecord)
            ) or 0

            return {
                "items": [self._serialize(record) for record in records],
                "total": total,
                "offset": offset,
                "limit": limit,
            }

    def get_report(self, report_id: str) -> ReportRecord | None:
        """Retrieve one report's metadata."""
        with self._sessions() as session:
            record = session.get(ReportRecord, report_id)

            if record is None:
                return None

            return self._serialize_record_copy(record)

    def get_file_path(self, report_id: str) -> Path | None:
        """Return a validated path for an existing report file."""
        record = self.get_report(report_id)

        if record is None:
            return None

        path = Path(record.file_path).resolve()

        if not path.is_relative_to(self._report_dir):
            raise ValueError("Invalid report file location.")

        if not path.is_file():
            return None

        return path

    @staticmethod
    def _serialize_record_copy(record: ReportRecord) -> ReportRecord:
        """Copy detached metadata into a lightweight record object."""
        return ReportRecord(
            id=record.id,
            report_type=record.report_type,
            format=record.format,
            job_id=record.job_id,
            created_by=record.created_by,
            filename=record.filename,
            file_path=record.file_path,
            file_sha256=record.file_sha256,
            file_size=record.file_size,
            params=dict(record.params),
            include_contact=record.include_contact,
            created_at=record.created_at,
        )

    @staticmethod
    def _serialize(record: ReportRecord) -> dict[str, Any]:
        """Expose safe report metadata to the API."""
        return {
            "id": record.id,
            "report_type": record.report_type,
            "format": record.format,
            "job_id": record.job_id,
            "filename": record.filename,
            "file_size": record.file_size,
            "created_at": record.created_at.isoformat(),
            "include_contact": False,
        }
