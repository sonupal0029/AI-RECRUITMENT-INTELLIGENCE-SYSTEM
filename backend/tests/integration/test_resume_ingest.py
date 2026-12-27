from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.resume.service import ResumeIngestService
from app.resume.storage import FileStorage
from app.schemas.resume import ResumeStatus
from tests.fixtures import builders

MB = 1024 * 1024


@pytest.fixture
def svc(tmp_path: Path) -> ResumeIngestService:
    return ResumeIngestService(
        FileStorage(tmp_path / "up"),
        max_bytes=MB,
        max_bulk_files=5,
    )


def test_ingest_pdf_stores_and_extracts(
    svc: ResumeIngestService, tmp_path: Path
) -> None:
    r = svc.ingest("../../Jane CV.pdf", builders.text_pdf())
    assert r.status is ResumeStatus.EXTRACTED and r.extraction and r.file
    assert r.file.safe_filename == "jane cv.pdf"
    assert r.file.stored_path.startswith(str(tmp_path / "up"))
    assert r.file.sha256 in r.file.stored_path and "Jane" not in r.file.stored_path


def test_duplicate_detected_regardless_of_filename(
    svc: ResumeIngestService,
) -> None:
    data = builders.text_pdf()
    first = svc.ingest("a.pdf", data)
    second = svc.ingest("totally-different-name.pdf", data)
    assert first.status is ResumeStatus.EXTRACTED
    assert first.file is not None
    assert second.status is ResumeStatus.DUPLICATE
    assert second.duplicate_of == first.file.sha256


def test_duplicate_detected_across_service_restarts(
    svc: ResumeIngestService, tmp_path: Path
) -> None:
    data = builders.docx_bytes()
    svc.ingest("a.docx", data)
    fresh = ResumeIngestService(FileStorage(tmp_path / "up"), max_bytes=MB)
    assert fresh.ingest("b.docx", data).status is ResumeStatus.DUPLICATE


def test_different_content_not_duplicate(svc: ResumeIngestService) -> None:
    a = svc.ingest("a.pdf", builders.text_pdf())
    b = svc.ingest(
        "b.pdf",
        builders.text_pdf(
            [
                "Someone Else",
                "Skills: Java, Kafka, Kubernetes, Terraform, Linux",
                "x" * 50,
            ]
        ),
    )
    assert a.file is not None
    assert b.file is not None
    assert b.status is ResumeStatus.EXTRACTED and a.file.sha256 != b.file.sha256


def test_failed_extraction_is_not_stored(
    svc: ResumeIngestService, tmp_path: Path
) -> None:
    r = svc.ingest("bad.pdf", b"%PDF-1.7\ngarbage")
    assert r.status is ResumeStatus.FAILED and r.error and r.file is None
    assert not any((tmp_path / "up").rglob("*.pdf"))


def test_invalid_upload_returns_failed_not_exception(
    svc: ResumeIngestService,
) -> None:
    r = svc.ingest("virus.exe", b"MZ....")
    assert r.status is ResumeStatus.FAILED
    assert r.error is not None and "Unsupported" in r.error


def test_low_text_goes_to_needs_review(svc: ResumeIngestService) -> None:
    r = svc.ingest("short.pdf", builders.text_pdf(["Jane", "Python dev with five years"]))
    assert r.status is ResumeStatus.NEEDS_REVIEW
    assert r.extraction is not None and r.extraction.warnings


def test_bulk_continues_past_bad_files_and_flags_in_batch_duplicates(
    svc: ResumeIngestService,
) -> None:
    good = builders.text_pdf()
    res = svc.ingest_bulk(
        [
            ("a.pdf", good),
            ("bad.pdf", b"nope"),
            ("copy.pdf", good),
            ("c.docx", builders.docx_bytes()),
        ]
    )
    assert [r.status for r in res] == [
        ResumeStatus.EXTRACTED,
        ResumeStatus.FAILED,
        ResumeStatus.DUPLICATE,
        ResumeStatus.EXTRACTED,
    ]


def test_bulk_limit(svc: ResumeIngestService) -> None:
    with pytest.raises(AppError, match="Too many"):
        svc.ingest_bulk([("a.pdf", b"x")] * 6)


def test_reupload_after_storage_deletion_is_not_false_duplicate(
    svc: ResumeIngestService,
) -> None:
    data = builders.text_pdf()

    first = svc.ingest("first.pdf", data)
    assert first.status is ResumeStatus.EXTRACTED
    assert first.file is not None

    digest = first.file.sha256
    assert svc.storage.delete(digest, ".pdf") is True

    second = svc.ingest("second.pdf", data)

    assert second.status is ResumeStatus.EXTRACTED
    assert second.file is not None
    assert second.file.sha256 == digest
    assert svc.storage.exists(digest, ".pdf")


def test_concurrent_identical_uploads_are_deduplicated(
    svc: ResumeIngestService,
) -> None:
    data = builders.text_pdf()

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                lambda index: svc.ingest(f"resume-{index}.pdf", data),
                range(8),
            )
        )

    statuses = [result.status for result in results]

    assert statuses.count(ResumeStatus.EXTRACTED) == 1
    assert statuses.count(ResumeStatus.DUPLICATE) == 7
    assert all(result.file is not None for result in results)


def test_unexpected_extraction_error_returns_safe_failure(
    svc: ResumeIngestService,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    def raise_unexpected_error(data: bytes, ext: str) -> None:
        raise RuntimeError("Internal parser details must not leak")

    monkeypatch.setattr(
        "app.resume.service.extract_text",
        raise_unexpected_error,
    )

    result = svc.ingest("resume.pdf", builders.text_pdf())

    assert result.status is ResumeStatus.FAILED
    assert result.error == "Unexpected error while reading the file"
    assert result.file is None
    assert result.extraction is None
    assert not list((tmp_path / "up").rglob("*.pdf"))
