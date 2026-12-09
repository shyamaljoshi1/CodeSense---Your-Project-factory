"""Background ingestion job: fetch -> detect -> parse -> (vision) -> embed/index -> graph -> ready."""
import logging
import shutil
import socket
import time
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import or_, update

from ..agent.byot import LLMConfig, use_llm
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


class JobCancelled(Exception):
    """The project was deleted while its ingestion job was running."""


_cancelled: set[str] = set()   # deleted on this machine; a teammate's job notices on its next row update


def cancel(repo_id: str) -> None:
    _cancelled.add(repo_id)


def _check_cancelled(repo_id: str) -> None:
    if repo_id in _cancelled:
        raise JobCancelled(repo_id)


def _update(repo_id: str, **fields) -> None:
    _check_cancelled(repo_id)
    with SessionLocal() as db:
        res = db.execute(update(Repository).where(Repository.id == repo_id).values(**fields))
        db.commit()
    if res.rowcount == 0:      # row gone: the project was deleted (maybe from another machine)
        raise JobCancelled(repo_id)


def _repo_exists(repo_id: str) -> bool:
    with SessionLocal() as db:
        return db.get(Repository, repo_id) is not None


def remove_files(repo_id: str) -> None:
    """Delete the project's clone / extracted files and any ZIP upload still waiting to be processed."""
    s = get_settings()
    shutil.rmtree(s.repos_dir / repo_id[:8], ignore_errors=True)
    (s.uploads_dir / f"{repo_id}.zip").unlink(missing_ok=True)


WORKER = socket.gethostname()[:200]   # jobs run in this process's threads; the DB may be shared by teammates
STALE_AFTER = timedelta(minutes=15)    # a live job writes progress every few seconds (vision/clone: a few minutes)


def mark_interrupted_jobs() -> None:
    """Edge case O1 on a shared database: at startup, fail only jobs this machine was running
    (they died with the previous process) or jobs from anywhere with no progress for 15 minutes.
    Jobs running on a teammate's machine are left alone."""
    stale = datetime.now(timezone.utc) - STALE_AFTER
    with SessionLocal() as db:
        res = db.execute(update(Repository)
                         .where(Repository.status.in_(["queued", "running"]),
                                or_(Repository.worker == WORKER, Repository.worker.is_(None),
                                    Repository.updated_at < stale))
                         .values(status="failed", stage="failed", detail="interrupted by server restart: ingest again",
                                 errors=[{"error": "interrupted by server restart, re-ingest"}]))
        db.commit()
    if res.rowcount:
        log.warning("marked %d interrupted ingestion job(s) as failed", res.rowcount)


def submit(repo_id: str, *, github_url: str | None = None, ref: str | None = None,
           zip_path: Path | None = None, llm: LLMConfig | None = None) -> None:
    """llm: the owner's Gemini config (BYOT). Worker threads do not inherit the request's context,
    so it is passed explicitly; None means images are indexed without Gemini."""
    _executor.submit(_run_as, llm, repo_id, github_url, ref, zip_path)


def _run_as(llm: LLMConfig | None, *args) -> None:
    with use_llm(llm):
        _run(*args)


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


# Overall progress = stage start + stage share * fraction of the stage done
STAGES = {"fetching": (0.00, 0.05), "detecting": (0.05, 0.02), "parsing": (0.07, 0.13),
          "vision": (0.20, 0.05), "embedding": (0.25, 0.70), "graphing": (0.95, 0.05)}


class Reporter:
    """Writes stage/progress/detail to the repositories row (throttled) and logs every step."""

    def __init__(self, repo_id: str):
        self.repo_id, self.short = repo_id, repo_id[:8]
        self.t0 = self.stage_t0 = time.monotonic()
        self._last_write = 0.0
        self.stage = "queued"

    def start(self, stage: str, detail: str, **fields) -> None:
        if self.stage in STAGES:
            log.info("[%s] %s finished in %.1fs", self.short, self.stage, time.monotonic() - self.stage_t0)
        self.stage, self.stage_t0 = stage, time.monotonic()
        log.info("[%s] %s: %s", self.short, stage, detail)
        self._write(force=True, stage=stage, progress=STAGES[stage][0], detail=detail, **fields)

    def step(self, fraction: float, detail: str, force: bool = False, **fields) -> None:
        _check_cancelled(self.repo_id)
        base, share = STAGES[self.stage]
        if self._write(force=force, progress=round(base + share * min(1.0, fraction), 3), detail=detail, **fields):
            log.info("[%s] %s: %s", self.short, self.stage, detail)

    def _write(self, force: bool, **fields) -> bool:
        now = time.monotonic()
        if not force and now - self._last_write < 2.0:   # Neon is a network hop away: at most one write / 2 s
            return False
        self._last_write = now
        _update(self.repo_id, **fields)
        return True

    def elapsed(self) -> str:
        sec = int(time.monotonic() - self.t0)
        return f"{sec // 60}m {sec % 60:02d}s"


def _eta(done: int, total: int, started: float) -> str:
    rate = done / max(1e-6, time.monotonic() - started)
    left = (total - done) / rate if rate > 0 else 0
    return f"{rate:.1f}/s, ~{int(left // 60)}m {int(left % 60):02d}s left"


def _run(repo_id: str, github_url: str | None, ref: str | None, zip_path: Path | None) -> None:
    s = get_settings()
    errors: list[dict] = []
    rep = Reporter(repo_id)
    try:
        _update(repo_id, status="running", chunks_indexed=0, worker=WORKER)
        source = f"{github_url} ({ref or 'default branch'})" if github_url else "ZIP upload"
        rep.start("fetching", f"cloning {source}" if github_url else "extracting ZIP")
        root, sha, skipped = _fetch(repo_id, github_url, ref, zip_path)
        _update(repo_id, commit_sha=sha)

        rep.start("detecting", f"scanning files (commit {sha[:12]})")
        files = []
        for p, rel in _walk(root, s.MAX_FILES):
            kind, reason = classify(p, rel, s.MAX_FILE_MB)
            if kind:
                files.append((p, rel, kind))
            else:
                skipped[reason] = skipped.get(reason, 0) + 1
        log.info("[%s] %d supported files, skipped %s", rep.short, len(files), skipped)
        if not files:
            raise IngestError(400, "no supported files found")                         # Z10

        rep.start("parsing", f"parsing {len(files)} files", skipped=skipped)
        chunks: list[ChunkIn] = []
        counts: dict[str, int] = {}
        for i, (p, rel, kind) in enumerate(files, 1):
            parsed, err = parse_file(p, rel, kind)
            if err:
                errors.append({"path": rel, "error": err})
            chunks.extend(parsed)
            counts[kind] = counts.get(kind, 0) + 1
            rep.step(i / len(files), f"parsed {i}/{len(files)} files, {len(chunks)} chunks (current: {rel})",
                     counts=counts)
        _attach_image_context(chunks)
        log.info("[%s] parsed: %s files by type, %d chunks, %d parse errors", rep.short, counts, len(chunks), len(errors))

        n_images = sum(1 for c in chunks if c.modality == Modality.image)
        rep.start("vision", f"{n_images} images: Gemini reads up to {s.MAX_IMAGES_VLM} diagram-like ones",
                  counts=counts, errors=errors[:MAX_ERRORS_KEPT])
        try:
            from ..multimodal.vision import enrich_images
            enrich_images(repo_id, root, chunks, errors)
        except Exception as e:  # V2, V10
            log.exception("[%s] vision step failed", rep.short)
            errors.append({"path": "*", "error": f"vision step skipped: {type(e).__name__}: {e}"})

        rep.start("embedding", f"embedding + storing {len(chunks)} chunks", errors=errors[:MAX_ERRORS_KEPT])
        started = time.monotonic()
        with SessionLocal() as db:
            store.clear_repo(db, repo_id)

            def on_batch(done: int, total: int) -> None:
                rep.step(done / total, f"stored {done}/{total} chunks in Neon ({_eta(done, total, started)})",
                         force=done == total, chunks_indexed=done)

            store.index_chunks(db, repo_id, chunks, looks_like_injection, on_batch=on_batch)
            facts = [ImageFact(repo_id=repo_id, image_ref=c.path, sha256=c.extra.get("sha256", ""),
                               kind=c.extra["facts"].get("kind"), facts=c.extra["facts"])
                     for c in chunks if c.modality == Modality.image and c.extra.get("facts")]
            db.add_all(facts)
            db.commit()

        rep.start("graphing", "building import/call graph")
        status = "ready"
        try:
            edges = code_graph.build_edges(chunks)
            with SessionLocal() as db:
                code_graph.save_edges(db, repo_id, edges)
            log.info("[%s] graph: %d edges", rep.short, len(edges))
        except Exception as e:                                                         # I5
            log.exception("[%s] graph build failed", rep.short)
            errors.append({"path": "*", "error": f"graph build failed: {type(e).__name__}: {e}"})
            status = "ready_partial"
        done = f"done in {rep.elapsed()}: {len(chunks)} chunks, {len(errors)} warnings"
        log.info("[%s] %s (%s)", rep.short, done, status)
        _update(repo_id, status=status, stage="done", progress=1.0, detail=done, errors=errors[:MAX_ERRORS_KEPT])
    except JobCancelled:
        _stop_deleted(repo_id, rep)
    except IngestError as e:
        if not _repo_exists(repo_id):
            return _stop_deleted(repo_id, rep)
        log.warning("[%s] failed at %s: %s", rep.short, rep.stage, e.message)
        _update(repo_id, status="failed", stage="failed", detail=f"failed at {rep.stage}: {e.message}",
                errors=errors + [{"error": e.message}])
    except Exception as e:
        if not _repo_exists(repo_id):   # e.g. a chunk insert hit the foreign key after the project was deleted
            return _stop_deleted(repo_id, rep)
        log.exception("[%s] ingestion crashed at %s", rep.short, rep.stage)
        msg = f"{type(e).__name__}: {str(e)[:300]}"
        _update(repo_id, status="failed", stage="failed", detail=f"failed at {rep.stage}: {msg}",
                errors=errors + [{"error": f"internal error at {rep.stage}: {msg}"}])


def _stop_deleted(repo_id: str, rep: Reporter) -> None:
    """The project was deleted mid-job: drop whatever this job wrote after the delete, and its files."""
    log.info("[%s] project deleted during %s: job stopped", rep.short, rep.stage)
    try:
        with SessionLocal() as db:
            store.delete_repo(db, repo_id)
    except Exception:
        log.exception("[%s] cleanup after delete failed", rep.short)
    remove_files(repo_id)
    _cancelled.discard(repo_id)
