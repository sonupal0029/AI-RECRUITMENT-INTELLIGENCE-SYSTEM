
import io
import zipfile

import pytest

from app.core.errors import ValidationFailed
from app.resume.validation import safe_filename, sha256_hex, validate_upload
from tests.fixtures import builders

MB = 1024 * 1024


def test_accepts_valid_pdf_and_docx() -> None:
    assert validate_upload("cv.PDF", builders.text_pdf(), max_bytes=MB) == ".pdf"
    assert validate_upload("cv.docx", builders.docx_bytes(), max_bytes=MB) == ".docx"


@pytest.mark.parametrize("name", ["cv.exe", "cv.txt", "cv", "cv.pdf.exe", ".pdf"])
def test_rejects_bad_extensions(name: str) -> None:
    with pytest.raises(ValidationFailed):
        validate_upload(name, builders.text_pdf(), max_bytes=MB)


def test_rejects_empty_and_oversize() -> None:
    with pytest.raises(ValidationFailed, match="empty"):
        validate_upload("a.pdf", b"", max_bytes=MB)
    with pytest.raises(ValidationFailed, match="too large"):
        validate_upload("a.pdf", builders.text_pdf(), max_bytes=100)


def test_rejects_wrong_magic_bytes() -> None:
    with pytest.raises(ValidationFailed, match="not a valid PDF"):
        validate_upload("a.pdf", b"MZ\x90\x00 not a pdf", max_bytes=MB)
    with pytest.raises(ValidationFailed, match="not a valid DOCX"):
        validate_upload("a.docx", builders.text_pdf(), max_bytes=MB)


def test_rejects_zip_that_is_not_docx() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "hi")
    with pytest.raises(ValidationFailed, match="not a valid DOCX"):
        validate_upload("a.docx", buf.getvalue(), max_bytes=MB)


def test_rejects_docx_with_embedded_executable() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<x/>")
        z.writestr("word/evil.exe", "MZ")
    with pytest.raises(ValidationFailed, match="disallowed"):
        validate_upload("a.docx", buf.getvalue(), max_bytes=MB)


def test_rejects_null_byte_filename() -> None:
    with pytest.raises(ValidationFailed):
        validate_upload("a\x00.pdf", builders.text_pdf(), max_bytes=MB)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\My CV (final).pdf", "my cv _final_.pdf"),
        ("résumé.PDF", "resume.pdf"),
        ("...", "resume"),
        ("a/b/c.docx", "c.docx"),
    ],
)
def test_safe_filename(raw: str, expected: str) -> None:
    assert safe_filename(raw) == expected


def test_safe_filename_bounded() -> None:
    assert len(safe_filename("x" * 500 + ".pdf")) <= 100


def test_sha256_known_value() -> None:
    assert sha256_hex(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


@pytest.mark.parametrize("filename", ["", "   ", "\t"])
def test_rejects_missing_or_blank_filename(filename: str) -> None:
    with pytest.raises(ValidationFailed, match="Missing filename"):
        validate_upload(filename, builders.text_pdf(), max_bytes=MB)


def test_rejects_corrupt_zip_with_docx_magic_bytes() -> None:
    with pytest.raises(ValidationFailed, match="not a valid DOCX"):
        validate_upload(
            "corrupt.docx",
            b"PK\x03\x04this-is-not-a-valid-zip-archive",
            max_bytes=MB,
        )


def test_rejects_docx_exceeding_uncompressed_size_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.resume.validation._MAX_DOCX_UNCOMPRESSED",
        10,
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml", "<document>content</document>")

    with pytest.raises(ValidationFailed, match="unreasonable size"):
        validate_upload("large.docx", buf.getvalue(), max_bytes=MB)
