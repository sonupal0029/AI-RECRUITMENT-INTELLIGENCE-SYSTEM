"""Tests for resume file storage."""

import hashlib
import os
import stat
from pathlib import Path

import pytest

from app.resume.storage import FileStorage


def test_save_read_exists_delete(tmp_path: Path) -> None:
    s = FileStorage(tmp_path)
    data = b"data"
    digest = hashlib.sha256(data).hexdigest()

    assert not s.exists(digest, ".pdf")

    p = s.save(digest, ".pdf", data)

    assert p == tmp_path / digest[:2] / f"{digest}.pdf"
    assert s.exists(digest, ".pdf")
    assert s.read(digest, ".pdf") == data

    assert s.delete(digest, ".pdf") is True
    assert s.delete(digest, ".pdf") is False


def test_no_temp_files_left_behind(tmp_path: Path) -> None:
    s = FileStorage(tmp_path)
    data = b"x"
    digest = hashlib.sha256(data).hexdigest()

    s.save(digest, ".pdf", data)

    assert [p.name for p in (tmp_path / digest[:2]).iterdir()] == [
        f"{digest}.pdf"
    ]


@pytest.mark.parametrize(
    "sha",
    ["../../etc/passwd", "short", "G" * 64, "A" * 64],
)
def test_rejects_non_hash_keys(tmp_path: Path, sha: str) -> None:
    with pytest.raises(ValueError):
        FileStorage(tmp_path).path_for(sha, ".pdf")


def test_rejects_unknown_extension(tmp_path: Path) -> None:
    digest = hashlib.sha256(b"x").hexdigest()

    with pytest.raises(ValueError):
        FileStorage(tmp_path).path_for(digest, ".exe")


def test_file_permissions_private(tmp_path: Path) -> None:
    data = b"x"
    digest = hashlib.sha256(data).hexdigest()

    p = FileStorage(tmp_path).save(digest, ".pdf", data)

    if os.name == "posix":
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    else:
        # Windows does not enforce POSIX permission bits through chmod.
        assert p.is_file()


def test_save_rejects_hash_that_does_not_match_data(
    tmp_path: Path,
) -> None:
    s = FileStorage(tmp_path)
    wrong_hash = hashlib.sha256(b"other content").hexdigest()

    with pytest.raises(ValueError, match="sha256 does not match data"):
        s.save(wrong_hash, ".pdf", b"actual content")

    assert not s.exists(wrong_hash, ".pdf")


def test_save_cleans_up_temp_file_when_atomic_replace_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = FileStorage(tmp_path)
    data = b"resume content"
    digest = hashlib.sha256(data).hexdigest()

    def fail_replace(source: str | Path, destination: str | Path) -> None:
        raise OSError("Simulated atomic replace failure")

    monkeypatch.setattr("app.resume.storage.os.replace", fail_replace)

    with pytest.raises(OSError, match="Simulated atomic replace failure"):
        s.save(digest, ".pdf", data)

    target_dir = tmp_path / digest[:2]

    assert target_dir.exists()
    assert list(target_dir.iterdir()) == []
    assert not s.exists(digest, ".pdf")