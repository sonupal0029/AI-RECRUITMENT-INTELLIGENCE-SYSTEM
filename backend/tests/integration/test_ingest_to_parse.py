
"""Phase 3 -> Phase 4: file bytes in, structured profile out."""

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import docx
import pymupdf
import pytest

from app.nlp.parser import ResumeParser
from app.resume.service import ResumeIngestService
from app.resume.storage import FileStorage
from tests.fixtures import resume_texts as R

# Core PDF fonts cannot draw "•"; the extractor/parser treat "-" bullets identically.
TEXT = R.STANDARD.replace("•", "-")


def _pdf(text: str) -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    lines = text.split("\n")
    per_page = 60

    for i in range(0, len(lines), per_page):
        page = doc.new_page(width=595, height=842)
        y = 40

        for ln in lines[i : i + per_page]:
            page.insert_text((40, y), ln, fontsize=9)
            y += 12

    pdf_bytes = doc.tobytes()  # type: ignore[no-untyped-call]
    return cast(bytes, pdf_bytes)


def _docx(text: str) -> bytes:
    d: Any = docx.Document()

    for ln in text.split("\n"):
        d.add_paragraph(ln)

    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


@pytest.fixture
def svc(tmp_path: Path) -> ResumeIngestService:
    return ResumeIngestService(
        FileStorage(tmp_path),
        max_bytes=5 * 1024 * 1024,
    )


@pytest.mark.parametrize("name,builder", [("cv.pdf", _pdf), ("cv.docx", _docx)])
def test_file_to_profile(
    svc: ResumeIngestService,
    name: str,
    builder: Callable[[str], bytes],
) -> None:
    res = svc.ingest(name, builder(TEXT))

    assert res.extraction is not None

    r = ResumeParser(today=R.TODAY).parse(res.extraction.text)

    assert r.contact.name == "Jane Testwell"
    assert r.contact.email == "jane.testwell@example.test"
    assert {"python", "c++", "c#", ".net", "spark"} <= r.skill_names()
    assert "github" not in r.skill_names() and len(r.employment) == 2
    assert r.highest_education is not None
    assert r.total_experience_months == 103


def test_scanned_resume_goes_through_ocr_and_parser(
    svc: ResumeIngestService,
) -> None:
    from app.resume import extractors
    from tests.fixtures import builders

    if not extractors.ocr_available():
        pytest.skip("tesseract not installed")

    res = svc.ingest("scan.pdf", builders.scanned_pdf())

    assert res.extraction is not None

    r = ResumeParser(today=R.TODAY).parse(res.extraction.text)

    # OCR noise is tolerated for names, but contact data and skills must survive.
    assert r.contact.email == "jane.testwell@example.test"
    assert {"python", "sql", "docker"} <= r.skill_names()
