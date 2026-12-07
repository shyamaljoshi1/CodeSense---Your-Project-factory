"""Background ingestion job: fetch -> detect -> parse -> (vision) -> embed/index -> graph -> ready."""
import logging
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import update

from ..agent.guardrails import looks_like_injection
from ..config import get_settings
from ..db import SessionLocal
from ..indexing import code_graph, store
from ..models import ImageFact, Repository
from ..schemas import ChunkIn, Modality
from .detect import classify
from .errors import IngestError
from .fetch_github import clone
from .parsers import parse_file
from .zip_safe import safe_extract, sha256_file

log = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ingest")  # edge case I6
MAX_ERRORS_KEPT = 200


def _update(repo_id: str, **fields) -> None:
    with SessionLocal() as db:
        db.execute(update(Repository).where(Repository.id == repo_id).values(**fields))
        db.commit()


def mark_interrupted_jobs() -> None:
    """Edge case O1: jobs that were running when the server stopped are marked failed."""
    with SessionLocal() as db:
        db.execute(update(Repository)
                   .where(Repository.status.in_(["queued", "running"]))
                   .values(status="failed", errors=[{"error": "interrupted by server restart, re-ingest"}]))
        db.commit()


def submit(repo_id: str, *, github_url: str | None = None, ref: str | None = None,
           zip_path: Path | None = None) -> None:
    _executor.submit(_run, repo_id, github_url, ref, zip_path)


def _fetch(repo_id: str, github_url: str | None, ref: str | None, zip_path: Path | None) -> tuple[Path, str, dict]:
    s = get_settings()
    dest = s.repos_dir / repo_id[:8]           # short path for Windows (O5)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    if github_url:
        sha = clone(github_url, dest, ref, s.CLONE_TIMEOUT_S)
        return dest, sha, {}
    assert zip_path is not None
    sha = sha256_file(zip_path)
    root, skipped = safe_extract(zip_path, dest, max_zip_mb=s.MAX_ZIP_MB,
                                 max_uncompressed_mb=s.MAX_UNCOMPRESSED_MB, max_files=s.MAX_FILES)
    zip_path.unlink(missing_ok=True)
    return root, f"zip-sha256:{sha}", skipped


def _walk(root: Path, max_files: int):
    count = 0
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        count += 1
        if count > max_files:
            break
        yield p, p.relative_to(root).as_posix()   # F20: POSIX paths


def _attach_image_context(chunks: list[ChunkIn]) -> None:
    """Give image chunks the alt text + doc section that references them (used by search and the VLM)."""
    refs: dict[str, list[str]] = {}
    for c in chunks:
        for img in c.extra.get("images", []) if c.modality == Modality.doc else []:
            name = img["src"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
            refs.setdefault(name, []).append(f"{c.path} ({c.heading or 'top'}): {img.get('alt', '')}")
    for c in chunks:
        if c.modality == Modality.image:
            ctx = refs.get(c.path.rsplit("/", 1)[-1], [])
            if ctx:
                c.extra["referenced_from"] = ctx[:5]
                c.text += "\nReferenced from: " + "; ".join(ctx[:5])


def _run(repo_id: str, github_url: str | None, ref: str | None, zip_path: Path | None) -> None:
    s = get_settings()
    errors: list[dict] = []
    try:
        _update(repo_id, status="running", stage="fetching", progress=0.0)
        root, sha, skipped = _fetch(repo_id, github_url, ref, zip_path)
        _update(repo_id, commit_sha=sha, stage="detecting")

        files = []
        for p, rel in _walk(root, s.MAX_FILES):
            kind, reason = classify(p, rel, s.MAX_FILE_MB)
            if kind:
                files.append((p, rel, kind))
            else:
                skipped[reason] = skipped.get(reason, 0) + 1
        if not files:
            raise IngestError(400, "no supported files found")                         # Z10

        _update(repo_id, stage="parsing", skipped=skipped)
        chunks: list[ChunkIn] = []
        counts: dict[str, int] = {}
        for i, (p, rel, kind) in enumerate(files):
            parsed, err = parse_file(p, rel, kind)
            if err:
                errors.append({"path": rel, "error": err})
            chunks.extend(parsed)
            counts[kind] = counts.get(kind, 0) + 1
            if i % 200 == 0:
                _update(repo_id, progress=round(i / len(files), 3), counts=counts)
        _attach_image_context(chunks)

        # Images: Gemini vision -> structured facts appended to the image chunk text (best effort)
        try:
            from ..multimodal.vision import enrich_images
            enrich_images(repo_id, root, chunks, errors)
        except Exception as e:  # V2, V10
            errors.append({"path": "*", "error": f"vision step skipped: {e}"})

        _update(repo_id, stage="embedding", progress=0.0, counts=counts, errors=errors[:MAX_ERRORS_KEPT])
        with SessionLocal() as db:
            store.clear_repo(db, repo_id)
            store.index_chunks(db, repo_id, chunks, looks_like_injection,
                               on_progress=lambda f: _update(repo_id, progress=round(f, 3)))
            facts = [ImageFact(repo_id=repo_id, image_ref=c.path, sha256=c.extra.get("sha256", ""),
                               kind=c.extra["facts"].get("kind"), facts=c.extra["facts"])
                     for c in chunks if c.modality == Modality.image and c.extra.get("facts")]
            db.add_all(facts)
            db.commit()

        _update(repo_id, stage="graphing")
        status = "ready"
        try:
            with SessionLocal() as db:
                code_graph.save_edges(db, repo_id, code_graph.build_edges(chunks))
        except Exception as e:                                                         # I5
            log.exception("graph build failed")
            errors.append({"path": "*", "error": f"graph build failed: {e}"})
            status = "ready_partial"
        _update(repo_id, status=status, stage="done", progress=1.0, errors=errors[:MAX_ERRORS_KEPT])
    except IngestError as e:
        _update(repo_id, status="failed", stage="failed", errors=errors + [{"error": e.message}])
    except Exception as e:
        log.exception("ingestion failed for %s", repo_id)
        _update(repo_id, status="failed", stage="failed",
                errors=errors + [{"error": f"internal error: {type(e).__name__}"}])
