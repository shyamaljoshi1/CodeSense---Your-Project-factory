"""Safe ZIP validation and extraction (edge cases Z1-Z15)."""
import hashlib
import re
import shutil
import stat
import zipfile
from pathlib import Path

from .errors import IngestError

MB = 1024 * 1024
MAX_RATIO = 100
JUNK = ("__MACOSX/", ".DS_Store")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_magic(path: Path) -> None:
    with open(path, "rb") as f:
        if f.read(4) != b"PK\x03\x04":
            raise IngestError(415, "file is not a ZIP archive")                       # Z2


def validate_zip(zip_path: Path, *, max_zip_mb: int, max_uncompressed_mb: int, max_files: int) -> None:
    """All safety checks without extracting anything. Called in the request, so bad ZIPs get a 4xx at once."""
    if zip_path.stat().st_size > max_zip_mb * MB:
        raise IngestError(413, "zip too large")                                       # Z1
    check_magic(zip_path)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        raise IngestError(400, "corrupt zip")                                         # Z3
    if not infos:
        raise IngestError(400, "zip is empty")                                        # Z10
    if any(i.flag_bits & 0x1 for i in infos):
        raise IngestError(400, "encrypted zip not supported")                         # Z9
    if len(infos) > max_files:
        raise IngestError(400, "too many files in zip")                               # Z8
    total = sum(i.file_size for i in infos)
    packed = sum(i.compress_size for i in infos)
    if total > max_uncompressed_mb * MB or total / max(1, packed) > MAX_RATIO:
        raise IngestError(400, "zip bomb suspected (size or compression ratio)")      # Z7
    for i in infos:
        name = i.filename.replace("\\", "/")
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
            raise IngestError(400, "absolute path in zip")                            # Z5
        if ".." in name.split("/"):
            raise IngestError(400, "path traversal in zip")                           # Z4


def safe_extract(zip_path: Path, dest: Path, *, max_zip_mb: int, max_uncompressed_mb: int,
                 max_files: int) -> tuple[Path, dict[str, int]]:
    """Validate, then extract into dest. Returns (repo_root, skipped_counts)."""
    validate_zip(zip_path, max_zip_mb=max_zip_mb, max_uncompressed_mb=max_uncompressed_mb, max_files=max_files)
    skipped: dict[str, int] = {}
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        for i in infos:  # defence in depth: resolved path must stay inside dest
            if not (root / i.filename.replace("\\", "/")).resolve().is_relative_to(root):
                raise IngestError(400, "path traversal in zip")                       # Z4

        for i in infos:
            name = i.filename.replace("\\", "/")
            if any(j in name for j in JUNK):
                skipped["junk"] = skipped.get("junk", 0) + 1                          # Z15
                continue
            ftype = ((i.external_attr >> 16) & 0xFFFF) & 0o170000   # file-type bits only
            if ftype and ftype not in (stat.S_IFREG, stat.S_IFDIR):
                skipped["symlink_or_special"] = skipped.get("symlink_or_special", 0) + 1  # Z6
                continue
            target = (root / name).resolve()
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(i) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out, length=1 << 20)

    entries = [p for p in root.iterdir()]
    if not entries:
        raise IngestError(400, "zip is empty")                                        # Z10
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0], skipped                                                    # Z11
    return root, skipped
