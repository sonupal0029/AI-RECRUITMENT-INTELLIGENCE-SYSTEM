"""Content-addressed file storage.

Files are stored under `<root>/<sha256[:2]>/<sha256><ext>`. The client-supplied filename never
reaches the filesystem path, so path traversal is impossible, and identical content maps to the
same path, which gives duplicate detection for free.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


class FileStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, sha256: str, ext: str) -> Path:
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise ValueError("sha256 must be 64 lowercase hex characters")
        if ext not in {".pdf", ".docx"}:
            raise ValueError("unsupported extension")
        return self.root / sha256[:2] / f"{sha256}{ext}"

    def exists(self, sha256: str, ext: str) -> bool:
        return self.path_for(sha256, ext).is_file()

    def save(self, sha256: str, ext: str, data: bytes) -> Path:
        """Atomically write bytes whose content matches the supplied SHA-256."""
        dest = self.path_for(sha256, ext)

        actual_hash = hashlib.sha256(data).hexdigest()
        if actual_hash != sha256:
            raise ValueError("sha256 does not match data")

        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            with contextlib.suppress(OSError):
                os.chmod(tmp, 0o600)
            os.replace(tmp, dest)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        return dest

    def read(self, sha256: str, ext: str) -> bytes:
        return self.path_for(sha256, ext).read_bytes()

    def delete(self, sha256: str, ext: str) -> bool:
        """Delete a stored file (retention / right-to-erasure). Returns True if something was removed."""
        p = self.path_for(sha256, ext)
        try:
            p.unlink()
        except FileNotFoundError:
            return False
        logger.info("Deleted stored resume file", extra={"sha256": sha256})
        return True
