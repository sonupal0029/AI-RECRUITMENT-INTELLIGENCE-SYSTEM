"""Resume ingestion: validate -> hash -> dedupe -> store -> extract -> status.

Duplicate detection is by exact content hash. Near-duplicate / same-person
detection by email or phone is added with the parsed profile in Phase 4.
"""

from __future__ import annotations

import logging
import threading

from app.core.errors import AppError, ExtractionError
from app.resume.extractors import extract_text
from app.resume.storage import FileStorage
from app.resume.validation import safe_filename, sha256_hex, validate_upload
from app.schemas.resume import IngestResult, ResumeFileInfo, ResumeStatus

logger = logging.getLogger(__name__)


class ResumeIngestService:
    def __init__(
        self,
        storage: FileStorage,
        *,
        max_bytes: int,
        max_bulk_files: int = 100,
    ) -> None:
        self.storage = storage
        self.max_bytes = max_bytes
        self.max_bulk_files = max_bulk_files
        self._lock = threading.RLock()

    def ingest(self, filename: str, data: bytes) -> IngestResult:
        """Process one upload safely, including concurrent calls."""
        with self._lock:
            return self._ingest_locked(filename, data)

    def _ingest_locked(self, filename: str, data: bytes) -> IngestResult:
        try:
            ext = validate_upload(filename, data, max_bytes=self.max_bytes)
        except AppError as exc:
            logger.info("Rejected upload: %s", exc.message)
            return IngestResult(status=ResumeStatus.FAILED, error=exc.message)

        digest = sha256_hex(data)

        info_kwargs = dict(
            sha256=digest,
            original_filename=filename[:255],
            safe_filename=safe_filename(filename),
            extension=ext,
            size_bytes=len(data),
        )

        # Disk state is authoritative; no stale in-memory duplicate cache.
        if self.storage.exists(digest, ext):
            existing = str(self.storage.path_for(digest, ext))
            return IngestResult(
                status=ResumeStatus.DUPLICATE,
                file=ResumeFileInfo(stored_path=existing, **info_kwargs),
                duplicate_of=digest,
            )

        try:
            extraction = extract_text(data, ext)
        except ExtractionError as exc:
            logger.info("Extraction failed for %s: %s", digest[:12], exc.message)
            return IngestResult(status=ResumeStatus.FAILED, error=exc.message)
        except Exception:
            logger.exception("Unexpected extraction error for %s", digest[:12])
            return IngestResult(
                status=ResumeStatus.FAILED,
                error="Unexpected error while reading the file",
            )

        path = self.storage.save(digest, ext, data)

        status = (
            ResumeStatus.NEEDS_REVIEW
            if extraction.warnings
            else ResumeStatus.EXTRACTED
        )

        return IngestResult(
            status=status,
            file=ResumeFileInfo(stored_path=str(path), **info_kwargs),
            extraction=extraction,
        )

    def ingest_bulk(self, files: list[tuple[str, bytes]]) -> list[IngestResult]:
        if len(files) > self.max_bulk_files:
            raise AppError(
                f"Too many files in one upload (max {self.max_bulk_files})"
            )

        return [self.ingest(name, data) for name, data in files]
