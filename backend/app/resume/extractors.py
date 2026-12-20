"""Text extraction from PDF and DOCX.

PDF strategy, applied per page so one scanned page in an otherwise digital resume is still read:
    PyMuPDF -> pdfplumber (if the page text is sparse) -> Tesseract OCR (if still sparse)
Failures raise ExtractionError. An empty result is never returned as if it were a blank resume.
Line breaks are preserved because later parsing stages rely on them.
"""

from __future__ import annotations

import io
import logging
import re

import pymupdf

from app.core.errors import ExtractionError
from app.schemas.resume import ExtractionMethod, ExtractionResult

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 30
MIN_PAGE_CHARS = 40  # below this many non-space characters a page is treated as image-only
OCR_DPI = 200
OCR_TIMEOUT_S = 60
LOW_OCR_CONFIDENCE = 60.0
MIN_TOTAL_CHARS = 80  # below this the document is flagged for human review


def normalize_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(" ", " ").replace("​", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _non_space_len(s: str) -> int:
    return len(re.sub(r"\s+", "", s))


# --------------------------------------------------------------------------- OCR
def ocr_available() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _ocr_page(page: pymupdf.Page) -> tuple[str, float | None]:
    """OCR one page rendered by PyMuPDF (no Poppler needed). Returns (text, mean word confidence)."""
    import pytesseract
    from PIL import Image

    pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, timeout=OCR_TIMEOUT_S)
    words: list[str] = []
    confs: list[float] = []
    line_key: tuple[int, int, int] | None = None
    lines: list[str] = []
    for i, word in enumerate(data["text"]):
        word = word.strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if not word or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if line_key is not None and key != line_key:
            lines.append(" ".join(words))
            words = []
        line_key = key
        words.append(word)
        confs.append(conf)
    if words:
        lines.append(" ".join(words))
    return "\n".join(lines), (sum(confs) / len(confs) if confs else None)


# --------------------------------------------------------------------------- PDF
def extract_pdf(data: bytes) -> ExtractionResult:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("PDF could not be opened (corrupt or unsupported)") from exc

    with doc:
        if doc.needs_pass or doc.is_encrypted:
            raise ExtractionError("PDF is password-protected")

        n_pages = doc.page_count
        if n_pages == 0:
            raise ExtractionError("PDF has no pages")

        warnings: list[str] = []
        if n_pages > MAX_PDF_PAGES:
            warnings.append(
                f"Only the first {MAX_PDF_PAGES} of {n_pages} pages were processed"
            )

        plumber = None
        texts: list[str] = []
        confs: list[float] = []
        used_ocr = False
        used_plumber = False
        ocr_ok = None

        try:
            for idx in range(min(n_pages, MAX_PDF_PAGES)):
                page = doc[idx]
                text = page.get_text("text") or ""

                if _non_space_len(text) < MIN_PAGE_CHARS:
                    alt, plumber = _pdfplumber_page(data, idx, plumber)
                    if _non_space_len(alt) > _non_space_len(text):
                        text, used_plumber = alt, True

                if _non_space_len(text) < MIN_PAGE_CHARS:
                    if ocr_ok is None:
                        ocr_ok = ocr_available()
                        if not ocr_ok:
                            warnings.append(
                                "Tesseract OCR is not installed; image-only pages were skipped"
                            )

                    if ocr_ok:
                        try:
                            ocr_text, conf = _ocr_page(page)
                        except Exception as exc:
                            logger.warning(
                                "OCR failed on page %d: %s", idx + 1, exc
                            )
                            warnings.append(f"OCR failed on page {idx + 1}")
                        else:
                            if _non_space_len(ocr_text) > _non_space_len(text):
                                text, used_ocr = ocr_text, True
                                if conf is not None:
                                    confs.append(conf)

                texts.append(text)

        finally:
            if plumber is not None:
                try:
                    plumber.close()
                except Exception:
                    logger.warning(
                        "Failed to close PDFPlumber document",
                        exc_info=True,
                    )

    full = normalize_text("\\n\\n".join(texts))
    mean_conf = round(sum(confs) / len(confs), 1) if confs else None

    if not full:
        raise ExtractionError(
            "No text could be extracted from the PDF",
            details={"warnings": warnings},
        )

    if mean_conf is not None and mean_conf < LOW_OCR_CONFIDENCE:
        warnings.append(
            f"Low OCR confidence ({mean_conf}%); review extracted text"
        )

    if _non_space_len(full) < MIN_TOTAL_CHARS:
        warnings.append(
            "Very little text extracted; the resume may be incomplete"
        )

    method = (
        ExtractionMethod.OCR
        if used_ocr
        else ExtractionMethod.PDFPLUMBER
        if used_plumber
        else ExtractionMethod.PYMUPDF
    )

    return ExtractionResult(
        text=full,
        method=method,
        page_count=n_pages,
        ocr_used=used_ocr,
        ocr_mean_confidence=mean_conf,
        warnings=warnings,
    )


def _pdfplumber_page(data: bytes, idx: int, plumber):  # type: ignore[no-untyped-def]
    try:
        import pdfplumber

        if plumber is None:
            plumber = pdfplumber.open(io.BytesIO(data))
        return (plumber.pages[idx].extract_text() or ""), plumber
    except Exception as exc:
        logger.debug("pdfplumber fallback failed on page %d: %s", idx + 1, exc)
        return "", plumber


# --------------------------------------------------------------------------- DOCX
def extract_docx(data: bytes) -> ExtractionResult:
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError("DOCX could not be opened (corrupt or unsupported)") from exc

    parts: list[str] = []
    # Headers often hold name/contact details.
    for section in document.sections:
        for p in section.header.paragraphs:
            if p.text.strip():
                parts.append(p.text)

    # Body in document order, including tables (many resumes use tables for layout).
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            parts.append(Paragraph(child, document).text)
        elif tag == "tbl":
            table = Table(child, document)
            for row in table.rows:
                seen: list[str] = []
                for cell in row.cells:
                    t = cell.text.strip()
                    if t and t not in seen:  # merged cells repeat their text
                        seen.append(t)
                if seen:
                    parts.append(" | ".join(seen))

    text = normalize_text("\n".join(parts))
    if not text:
        raise ExtractionError("No text could be extracted from the DOCX")
    warnings = (
        ["Very little text extracted; the resume may be incomplete"] if _non_space_len(text) < MIN_TOTAL_CHARS else []
    )
    return ExtractionResult(text=text, method=ExtractionMethod.DOCX, page_count=0, warnings=warnings)


def extract_text(data: bytes, ext: str) -> ExtractionResult:
    if ext == ".pdf":
        return extract_pdf(data)
    if ext == ".docx":
        return extract_docx(data)
    raise ExtractionError(f"Unsupported file type '{ext}'")
