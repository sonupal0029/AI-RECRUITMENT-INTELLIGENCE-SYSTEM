
import pytest

from app.core.errors import ExtractionError
from app.resume import extractors
from app.resume.extractors import extract_docx, extract_pdf, extract_text, normalize_text
from app.schemas.resume import ExtractionMethod
from tests.fixtures import builders

needs_ocr = pytest.mark.skipif(not extractors.ocr_available(), reason="tesseract not installed")


def test_digital_pdf_text_and_method() -> None:
    r = extract_pdf(builders.text_pdf())
    assert r.method is ExtractionMethod.PYMUPDF and not r.ocr_used and r.page_count == 1
    assert "jane.testwell@example.test" in r.text and "Apache Spark" in r.text
    assert "\n" in r.text  # line structure preserved
    assert r.warnings == []


def test_pdf_page_cap_warns() -> None:
    r = extract_pdf(builders.text_pdf(pages=extractors.MAX_PDF_PAGES + 2))
    assert any("first 30" in w for w in r.warnings)


@needs_ocr
def test_scanned_pdf_uses_ocr() -> None:
    r = extract_pdf(builders.scanned_pdf())
    assert r.ocr_used and r.method is ExtractionMethod.OCR
    assert r.ocr_mean_confidence is not None and r.ocr_mean_confidence > 60
    low = r.text.lower()
    assert "jane" in low and "python" in low and "computer science" in low


@needs_ocr
def test_mixed_pdf_reads_both_pages() -> None:
    r = extract_pdf(builders.mixed_pdf())
    assert r.page_count == 2 and r.ocr_used
    assert "Jane Testwell" in r.text  # digital page
    assert "aws" in r.text.lower()  # scanned page


def test_scanned_pdf_without_tesseract_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extractors, "ocr_available", lambda: False)
    with pytest.raises(ExtractionError) as e:
        extract_pdf(builders.scanned_pdf())
    assert any("Tesseract" in w for w in e.value.details["warnings"])


def test_blank_pdf_is_an_error_not_an_empty_resume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extractors, "ocr_available", lambda: False)
    with pytest.raises(ExtractionError):
        extract_pdf(builders.blank_pdf())


def test_encrypted_pdf_rejected() -> None:
    with pytest.raises(ExtractionError, match="password"):
        extract_pdf(builders.encrypted_pdf())


def test_corrupt_pdf_rejected() -> None:
    with pytest.raises(ExtractionError):
        extract_pdf(b"%PDF-1.7\nthis is garbage")


def test_docx_extracts_header_body_and_tables() -> None:
    r = extract_docx(builders.docx_bytes())
    for needle in (
        "jane.testwell@example.test",
        "Senior Data Engineer",
        "Acme Analytics Pvt Ltd",
        "2019 - 2024",
        "B.Tech",
    ):
        assert needle in r.text
    assert r.method is ExtractionMethod.DOCX
    assert "Employer | Acme Analytics Pvt Ltd" in r.text


def test_corrupt_docx_rejected() -> None:
    with pytest.raises(ExtractionError):
        extract_docx(b"PK\x03\x04garbage")


def test_dispatch_rejects_unknown_ext() -> None:
    with pytest.raises(ExtractionError):
        extract_text(b"x", ".txt")


def test_normalize_text() -> None:
    assert normalize_text("a \u00a0 b\r\n\r\n\r\n\r\nc\x00 ") == "a b\n\nc"


def test_pdfplumber_fallback_is_used_for_sparse_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePlumber:
        closed: bool = False

        def close(self) -> None:
            self.closed = True

    fake_plumber = FakePlumber()
    fallback_text = "Professional experience and technical skills " * 3

    monkeypatch.setattr(
        extractors,
        "_pdfplumber_page",
        lambda data, idx, plumber: (fallback_text, fake_plumber),
    )
    monkeypatch.setattr(extractors, "ocr_available", lambda: False)

    result = extract_pdf(builders.blank_pdf())

    assert result.method is ExtractionMethod.PDFPLUMBER
    assert fallback_text.strip() in result.text
    assert not result.ocr_used
    assert fake_plumber.closed


def test_pdfplumber_is_closed_when_page_processing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePlumber:
        closed: bool = False

        def close(self) -> None:
            self.closed = True

    fake_plumber = FakePlumber()
    calls = 0

    def fail_after_fallback(text: str) -> int:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("Simulated page-processing failure")
        return 0

    monkeypatch.setattr(
        extractors,
        "_pdfplumber_page",
        lambda data, idx, plumber: ("", fake_plumber),
    )
    monkeypatch.setattr(extractors, "_non_space_len", fail_after_fallback)

    with pytest.raises(RuntimeError, match="Simulated page-processing failure"):
        extract_pdf(builders.blank_pdf())

    assert fake_plumber.closed
