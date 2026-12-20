"""Schemas for resume ingestion."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ResumeStatus(StrEnum):
    UPLOADED = "uploaded"
    EXTRACTED = "extracted"
    NEEDS_REVIEW = "needs_review"  # extracted but low quality (e.g. little text, OCR confidence low)
    DUPLICATE = "duplicate"
    FAILED = "failed"


class ExtractionMethod(StrEnum):
    PYMUPDF = "pymupdf"
    PDFPLUMBER = "pdfplumber"
    OCR = "ocr"
    DOCX = "docx"


class ExtractionResult(BaseModel):
    text: str
    method: ExtractionMethod
    page_count: int = Field(ge=0)
    ocr_used: bool = False
    ocr_mean_confidence: float | None = Field(default=None, ge=0, le=100)
    warnings: list[str] = Field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)


class ResumeFileInfo(BaseModel):
    """Metadata about a stored file. The original filename is kept only as display metadata."""

    sha256: str = Field(min_length=64, max_length=64)
    original_filename: str
    safe_filename: str
    extension: str
    size_bytes: int = Field(ge=0)
    stored_path: str
    uploaded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class IngestResult(BaseModel):
    status: ResumeStatus
    file: ResumeFileInfo | None = None
    extraction: ExtractionResult | None = None
    duplicate_of: str | None = None  # sha256 of the already-stored identical file
    error: str | None = None
