"""Edge cases Z1-Z11, Z15."""
import io
import stat
import zipfile
from pathlib import Path

import pytest

from backend.app.ingestion.errors import IngestError
from backend.app.ingestion.zip_safe import safe_extract

LIMITS = dict(max_zip_mb=5, max_uncompressed_mb=10, max_files=50)


def make_zip(tmp_path: Path, entries: dict[str, bytes], name="t.zip", compression=zipfile.ZIP_DEFLATED) -> Path:
    p = tmp_path / name
    with zipfile.ZipFile(p, "w", compression) as z:
        for n, data in entries.items():
            z.writestr(n, data)
    return p


def test_ok_and_single_top_folder(tmp_path):
    z = make_zip(tmp_path, {"repo-main/a.py": b"x=1", "repo-main/docs/r.md": b"# hi"})
    root, skipped = safe_extract(z, tmp_path / "out", **LIMITS)
    assert root.name == "repo-main" and (root / "a.py").exists()


def test_path_traversal_rejected(tmp_path):
    z = make_zip(tmp_path, {"../evil.py": b"x"})
    with pytest.raises(IngestError) as e:
        safe_extract(z, tmp_path / "out", **LIMITS)
    assert e.value.status_code == 400 and not (tmp_path / "evil.py").exists()


def test_absolute_path_rejected(tmp_path):
    z = make_zip(tmp_path, {"/etc/passwd": b"x"})
    with pytest.raises(IngestError):
        safe_extract(z, tmp_path / "out", **LIMITS)


def test_drive_letter_rejected(tmp_path):
    z = make_zip(tmp_path, {"C:/x.txt": b"x"})
    with pytest.raises(IngestError):
        safe_extract(z, tmp_path / "out", **LIMITS)


def test_not_a_zip(tmp_path):
    p = tmp_path / "x.zip"
    p.write_bytes(b"not a zip at all")
    with pytest.raises(IngestError) as e:
        safe_extract(p, tmp_path / "out", **LIMITS)
    assert e.value.status_code == 415


def test_corrupt_zip(tmp_path):
    p = tmp_path / "x.zip"
    p.write_bytes(b"PK\x03\x04" + b"\x00" * 50)
    with pytest.raises(IngestError) as e:
        safe_extract(p, tmp_path / "out", **LIMITS)
    assert e.value.status_code == 400


def test_zip_bomb_ratio(tmp_path):
    z = make_zip(tmp_path, {"big.txt": b"0" * (5 * 1024 * 1024)})
    with pytest.raises(IngestError) as e:
        safe_extract(z, tmp_path / "out", **LIMITS)
    assert "bomb" in e.value.message


def test_too_many_files(tmp_path):
    z = make_zip(tmp_path, {f"f{i}.txt": b"x" for i in range(60)})
    with pytest.raises(IngestError):
        safe_extract(z, tmp_path / "out", **LIMITS)


def test_too_large(tmp_path):
    z = make_zip(tmp_path, {"a.bin": bytes(range(256)) * 40000}, compression=zipfile.ZIP_STORED)
    with pytest.raises(IngestError) as e:
        safe_extract(z, tmp_path / "out", max_zip_mb=1, max_uncompressed_mb=100, max_files=50)
    assert e.value.status_code == 413


def test_symlink_skipped_and_macos_junk(tmp_path):
    p = tmp_path / "s.zip"
    with zipfile.ZipFile(p, "w") as z:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
        z.writestr("__MACOSX/._a", b"x")
        z.writestr("a.py", b"x=1")
    root, skipped = safe_extract(p, tmp_path / "out", **LIMITS)
    assert not (root / "link").exists() and skipped.get("symlink_or_special") == 1 and skipped.get("junk") == 1


def test_empty_zip(tmp_path):
    p = tmp_path / "e.zip"
    with zipfile.ZipFile(p, "w"):
        pass
    with pytest.raises(IngestError):
        safe_extract(p, tmp_path / "out", **LIMITS)
