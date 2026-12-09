"""Read-only, repo-scoped tools used by the agent and the analysis modes.

Search tools return lists of Chunk rows (evidence candidates). `lines_chunk` builds a transient (never persisted)
Chunk from a path-confined file read, so exact line ranges can be cited like any indexed chunk.
"""
import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..indexing import code_graph, store
from ..ingestion.detect import CODE_EXT, read_text
from ..ingestion.parsers.logs import exception_of, parse_frames
from ..models import Chunk, ImageFact, Repository
from ..retrieval.hybrid import hybrid_search
from .guardrails import looks_like_injection

MAX_READ_LINES = 200
EXTERNAL_MARKERS = ("site-packages/", "dist-packages/", "/lib/python", "node_modules/", "<frozen", "<string>")


def tool_hybrid_search(db: Session, repo_id: str, query: str, k: int = 8, modality: str | None = None,
                       path_prefix: str | None = None) -> list[Chunk]:
    return [c for c, _ in hybrid_search(db, repo_id, query, k, modality, path_prefix)]


def tool_keyword_search(db: Session, repo_id: str, query: str, k: int = 8, modality: str | None = None) -> list[Chunk]:
    return [c for c, _ in store.keyword_search(db, repo_id, query, k, modality)]


def tool_find_symbol(db: Session, repo_id: str, name: str) -> list[Chunk]:
    return store.find_symbol(db, repo_id, name.split("::")[-1])


def _chunks_for_syms(db: Session, repo_id: str, nodes: list[str], limit: int = 6) -> list[Chunk]:
    out = []
    for node in nodes[:limit]:
        path, _, qual = node.removeprefix("sym:").partition("::")
        out += list(db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.path == path,
                                                   Chunk.symbol == qual).limit(1)))
    return out


def tool_callers(db: Session, repo_id: str, chunk: Chunk) -> list[Chunk]:
    return _chunks_for_syms(db, repo_id, code_graph.callers(repo_id, f"{chunk.path}::{chunk.symbol}"))


def tool_callees(db: Session, repo_id: str, chunk: Chunk) -> list[Chunk]:
    return _chunks_for_syms(db, repo_id, code_graph.callees(repo_id, f"{chunk.path}::{chunk.symbol}"))


def module_chunk(db: Session, repo_id: str, path: str) -> Chunk | None:
    return db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.path == path,
                                          Chunk.symbol_type == "module").limit(1)).first()


def tool_dependents(db: Session, repo_id: str, path: str, depth: int = 2) -> list[Chunk]:
    deps = code_graph.dependents(repo_id, path, depth)
    out = []
    for p, _ in sorted(deps.items(), key=lambda x: x[1])[:8]:
        if (m := module_chunk(db, repo_id, p)) is not None:
            out.append(m)
    return out


# ---------------- Files on disk (path-confined) ----------------
def repo_root(db: Session, repo_id: str) -> Path:
    repo = db.get(Repository, repo_id)
    base = (get_settings().repos_dir / repo_id[:8]).resolve()
    if repo and repo.source_type == "zip":
        entries = [p for p in base.iterdir()] if base.exists() else []
        if len(entries) == 1 and entries[0].is_dir():
            return entries[0].resolve()
    return base


def safe_path(root: Path, path: str) -> Path:
    """Edge cases C17 / P3: the resolved path must stay inside the repository directory."""
    root = root.resolve()
    target = (root / path.replace("\\", "/").lstrip("/")).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("path outside repository or not a file")
    return target


def read_file_lines(root: Path, path: str) -> list[str]:
    return read_text(safe_path(root, path)).splitlines()


def lines_chunk(db: Session, repo_id: str, path: str, center: int, radius: int = 15,
                root: Path | None = None) -> Chunk:
    """A citable, transient Chunk for `path` lines center±radius (clamped). Raises ValueError outside the repo."""
    lines = read_file_lines(root or repo_root(db, repo_id), path)
    if not lines:
        raise ValueError("empty file")
    center = max(1, min(center, len(lines)))
    start, end = max(1, center - radius), min(len(lines), center + radius)
    text = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
    cid = hashlib.sha1(f"{repo_id}|{path}|{start}|{end}|read_lines".encode()).hexdigest()
    lang = CODE_EXT.get(Path(path).suffix.lower())
    return Chunk(id=cid, repo_id=repo_id, path=path, modality="code" if lang else "doc", language=lang,
                 symbol=None, symbol_type="lines", start_line=start, end_line=end, text=text, extra={},
                 injection_flag=looks_like_injection(text))


def files_available(root: Path) -> bool:
    """False when the checkout is not on this machine (e.g. a shared database, data/ wiped): callers fall back
    to the chunk text stored in the database."""
    return root.is_dir() and any(root.iterdir())


def code_context(db: Session, repo_id: str, path: str, line: int, radius: int = 15,
                 root: Path | None = None) -> Chunk | None:
    """Exact lines around `line` from disk; if the file is not on disk, the smallest indexed chunk covering it."""
    try:
        return lines_chunk(db, repo_id, path, line, radius, root)
    except (ValueError, OSError):
        rows = db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.path == path,
                                              Chunk.start_line <= line, Chunk.end_line >= line,
                                              Chunk.symbol_type != "module")).all()
        return min(rows, key=lambda c: (c.end_line or 0) - (c.start_line or 0), default=None)


def tool_read_lines_evidence(db: Session, repo_id: str, path: str, center: int, radius: int = 15) -> list[Chunk]:
    c = code_context(db, repo_id, path, center, radius)
    if c is None:
        raise ValueError(f"no file or indexed chunk for {path}:{center}")
    return [c]


def enclosing_symbol(db: Session, repo_id: str, path: str, line: int) -> Chunk | None:
    """Innermost function/method/class chunk containing `line`."""
    rows = db.scalars(select(Chunk).where(
        Chunk.repo_id == repo_id, Chunk.path == path, Chunk.start_line <= line, Chunk.end_line >= line,
        Chunk.symbol_type.in_(["function", "method", "class"]))).all()
    return min(rows, key=lambda c: (c.end_line or 0) - (c.start_line or 0), default=None)


# ---------------- Logs / stack traces ----------------
def repo_paths(db: Session, repo_id: str) -> set[str]:
    return set(db.scalars(select(Chunk.path).where(Chunk.repo_id == repo_id).distinct()).all())


def map_to_repo(file: str, paths: set[str]) -> str | None:
    """Edge case N8: map '/home/ci/app/src/x.py' or 'C:\\build\\src\\x.py' to a repo path by longest suffix.
    Frames inside third-party packages (site-packages, node_modules, ...) are never mapped (N7)."""
    norm = file.replace("\\", "/")
    if any(m in norm for m in EXTERNAL_MARKERS):
        # The analysed repo may BE the installed package (e.g. site-packages/itsdangerous/timed.py when the repo
        # is itsdangerous): map only when the package-relative path (>= 2 parts) matches a repo file exactly.
        for marker in ("site-packages/", "dist-packages/"):
            if marker in norm:
                rel = norm.split(marker, 1)[1]
                hits = [p for p in paths if rel.count("/") >= 1 and (p == rel or p.endswith("/" + rel))]
                if len(hits) == 1:
                    return hits[0]
        return None
    parts = [p for p in norm.split("/") if p and p not in {".", ".."} and not p.endswith(":")]
    for i in range(len(parts)):                            # longest suffix first
        suffix = "/".join(parts[i:])
        if suffix in paths:
            return suffix
        hits = [p for p in paths if p.endswith("/" + suffix)]
        if len(hits) == 1:
            return hits[0]
        if hits:                                           # ambiguous at this length: a longer one failed too
            return None
    return None


def parse_stacktrace(text: str, paths: set[str]) -> dict:
    """Frames (in log order), each with `repo_path` (None for external), plus the exception."""
    frames = parse_frames(text)
    for f in frames:
        f["repo_path"] = map_to_repo(f["file"], paths)
    exc, msg = exception_of(text)
    return {"frames": frames, "exception": exc, "message": msg}


# ---------------- Images ----------------
def tool_list_images(db: Session, repo_id: str, k: int = 50) -> list[Chunk]:
    return list(db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.modality == "image")
                           .order_by(Chunk.path).limit(k)).all())


def image_chunk(db: Session, repo_id: str, ref: str) -> Chunk | None:
    ref = ref.replace("\\", "/").lstrip("./")
    rows = db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.modality == "image",
                                          (Chunk.path == ref) | (Chunk.image_ref == ref)).limit(1)).all()
    if rows:
        return rows[0]
    name = ref.rsplit("/", 1)[-1]   # accept a bare file name if it is unique
    rows = db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.modality == "image",
                                          Chunk.path.endswith("/" + name, autoescape=True) | (Chunk.path == name))
                      .limit(2)).all()
    return rows[0] if len(rows) == 1 else None


def get_image_facts(db: Session, repo_id: str, chunk: Chunk) -> dict | None:
    if (chunk.extra or {}).get("facts"):
        return chunk.extra["facts"]
    row = db.scalars(select(ImageFact).where(ImageFact.repo_id == repo_id, ImageFact.image_ref == chunk.path)
                     .limit(1)).first()
    return row.facts if row else None


def ensure_image_facts(db: Session, repo_id: str, chunk: Chunk) -> tuple[dict | None, str]:
    """Cached facts, or extract them now with the vision model (one Gemini call) and cache them in image_facts.
    Used for images the ingest cap (MAX_IMAGES_VLM) skipped. Returns (facts, source-or-error)."""
    facts = get_image_facts(db, repo_id, chunk)
    if facts:
        return facts, "cached at ingestion"
    from ..agent.byot import LLMKeyMissing
    from ..agent.llm import LLMBadRequest, LLMUnavailable
    from ..multimodal.vision import extract_one
    context = "; ".join((chunk.extra or {}).get("referenced_from", []))
    try:
        f, sha = extract_one(safe_path(repo_root(db, repo_id), chunk.path), context)
    except (ValueError, LLMUnavailable, LLMBadRequest, LLMKeyMissing) as e:
        return None, f"vision extraction failed: {str(e)[:150]}"
    facts = f.model_dump(by_alias=True)
    db.add(ImageFact(repo_id=repo_id, image_ref=chunk.path, sha256=sha, kind=f.kind, facts=facts))
    db.commit()
    return facts, "extracted now with the vision model"
