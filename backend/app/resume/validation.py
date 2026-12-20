"""Upload validation: extension allow-list, size limit, magic-byte check, safe filenames.

The declared extension and Content-Type are never trusted on their own: the first bytes of the
file must match the type, and a DOCX must actually be a ZIP that contains word/document.xml.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
from pathlib import PurePath

from app.core.errors import ValidationFailed

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
# Guard against zip bombs when peeking inside DOCX files.
_MAX_DOCX_UNCOMPRESSED = 100 * 1024 * 1024


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_filename(name: str, *, max_len: int = 100) -> str:
    """Return a display-safe filename: no directories, no control chars, ASCII-ish, bounded length."""
    base = PurePath(name.replace("\\", "/")).name  # strips any ../ or C:\ prefix
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    stem = (stem or "resume")[: max_len - len(ext) - 1]
    return f"{stem}.{ext}".lower() if ext else stem


def validate_upload(filename: str, data: bytes, *, max_bytes: int) -> str:
    """Validate an upload; returns the normalised extension (e.g. '.pdf'). Raises ValidationFailed."""
    if not filename or not filename.strip():
        raise ValidationFailed("Missing filename")
    if "\x00" in filename:
        raise ValidationFailed("Invalid filename")
    ext = PurePath(filename.replace("\\", "/")).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationFailed(f"Unsupported file type '{ext or 'none'}'. Allowed: PDF, DOCX")
    if len(data) == 0:
        raise ValidationFailed("File is empty")
    if len(data) > max_bytes:
        raise ValidationFailed(f"File too large ({len(data)} bytes; limit {max_bytes})")

    if ext == ".pdf":
        # Spec allows a few bytes of leading junk; accept the header within the first 1 KiB.
        if _PDF_MAGIC not in data[:1024]:
            raise ValidationFailed("File content is not a valid PDF")
    else:
        if not data.startswith(_ZIP_MAGIC):
            raise ValidationFailed("File content is not a valid DOCX")
        _check_docx_structure(data)
    return ext


def _check_docx_structure(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise ValidationFailed("File content is not a valid DOCX")
            if sum(i.file_size for i in zf.infolist()) > _MAX_DOCX_UNCOMPRESSED:
                raise ValidationFailed("DOCX expands to an unreasonable size")
            if any(n.lower().endswith((".exe", ".dll", ".bat", ".js", ".vbs")) for n in names):
                raise ValidationFailed("DOCX contains disallowed embedded files")
    except zipfile.BadZipFile as exc:
        raise ValidationFailed("File content is not a valid DOCX") from exc
