"""Build eval fixture zips: injection_repo.zip and a few malicious zips for manual/edge-case checks."""
import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "eval" / "fixtures"


def zip_dir(src: Path, dest: Path) -> None:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for p in src.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(src.parent).as_posix())


def evil_zip(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr("../evil.txt", "path traversal")


if __name__ == "__main__":
    zip_dir(FIX / "injection_repo", FIX / "injection_repo.zip")
    evil_zip(FIX / "evil_traversal.zip")
    print("wrote", FIX / "injection_repo.zip", FIX / "evil_traversal.zip")
