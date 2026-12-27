"""Builders for SYNTHETIC resume files. No real personal data anywhere in the test suite."""

from __future__ import annotations

import io
from typing import Any, cast

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SYNTHETIC_LINES: list[str] = [
    "Jane Testwell",
    "jane.testwell@example.test | +91 98765 43210",
    "Senior Data Engineer",
    "Skills: Python, SQL, Apache Spark, Docker, MongoDB",
    "Experience: Acme Analytics Pvt Ltd, 2019 - 2024, built streaming pipelines",
    "Education: B.Tech in Computer Science, Example Institute of Technology",
]


def text_pdf(lines: list[str] = SYNTHETIC_LINES, pages: int = 1) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for _ in range(pages):
        y = 800
        for line in lines:
            c.drawString(60, y, line)
            y -= 22
        c.showPage()
    c.save()
    return buf.getvalue()


def _image_of(lines: list[str]) -> bytes:
    img = Image.new("L", (1240, 1754), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=34)
    y = 100
    for line in lines:
        d.text((80, y), line, fill=0, font=font)
        y += 60
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def _open_pdf(*args: Any, **kwargs: Any) -> Any:
    """Open a PyMuPDF document through its untyped API boundary."""
    return pymupdf.open(*args, **kwargs)  # type: ignore[no-untyped-call]


def _document_bytes(doc: Any) -> bytes:
    """Serialize a PyMuPDF document and always close it."""
    try:
        return cast(bytes, doc.tobytes())
    finally:
        doc.close()


def scanned_pdf(lines: list[str] = SYNTHETIC_LINES) -> bytes:
    """A PDF whose only content is a raster image (no text layer)."""
    doc = _open_pdf()
    page: Any = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=_image_of(lines))
    return _document_bytes(doc)


def mixed_pdf() -> bytes:
    """Page 1 digital text, page 2 scanned."""
    doc = _open_pdf()
    p1: Any = doc.new_page(width=595, height=842)
    y = 60
    for line in SYNTHETIC_LINES:
        p1.insert_text((50, y), line, fontsize=11)
        y += 20
    p2: Any = doc.new_page(width=595, height=842)
    p2.insert_image(
        p2.rect,
        stream=_image_of(
            ["Certifications: AWS Certified Developer", "Languages: English, Hindi"]
        ),
    )
    return _document_bytes(doc)


def encrypted_pdf() -> bytes:
    doc = _open_pdf(stream=text_pdf(), filetype="pdf")
    try:
        return cast(
            bytes,
            doc.tobytes(
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw="pw",
                owner_pw="pw",
            ),
        )
    finally:
        doc.close()


def blank_pdf() -> bytes:
    doc = _open_pdf()
    doc.new_page()
    return _document_bytes(doc)


def docx_bytes(with_table: bool = True) -> bytes:
    import docx

    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "Jane Testwell - jane.testwell@example.test"
    d.add_paragraph("Senior Data Engineer")
    d.add_paragraph("Skills: Python, SQL, Apache Spark, Docker")
    if with_table:
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).text, t.cell(0, 1).text = "Employer", "Acme Analytics Pvt Ltd"
        t.cell(1, 0).text, t.cell(1, 1).text = "Period", "2019 - 2024"
    d.add_paragraph("Education: B.Tech in Computer Science, Example Institute of Technology")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()
