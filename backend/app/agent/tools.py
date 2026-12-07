"""Read-only, repo-scoped tools used by the agent. Each returns a list of Chunk rows (evidence candidates)."""
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..indexing import code_graph, store
from ..models import Chunk, Repository
from ..retrieval.hybrid import hybrid_search

MAX_READ_LINES = 200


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


def tool_dependents(db: Session, repo_id: str, path: str, depth: int = 2) -> list[Chunk]:
    deps = code_graph.dependents(repo_id, path, depth)
    out = []
    for p, _ in sorted(deps.items(), key=lambda x: x[1])[:8]:
        out += list(db.scalars(select(Chunk).where(Chunk.repo_id == repo_id, Chunk.path == p,
                                                   Chunk.symbol_type == "module").limit(1)))
    return out


def repo_root(db: Session, repo_id: str) -> Path:
    repo = db.get(Repository, repo_id)
    base = (get_settings().repos_dir / repo_id[:8]).resolve()
    if repo and repo.source_type == "zip":
        entries = [p for p in base.iterdir()] if base.exists() else []
        if len(entries) == 1 and entries[0].is_dir():
            return entries[0].resolve()
    return base


def tool_read_lines(db: Session, repo_id: str, path: str, start: int, end: int) -> str:
    """Path-confined file read (edge cases C17, C18, P3)."""
    root = repo_root(db, repo_id)
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("path outside repository or not a file")
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, start)
    end = min(len(lines), end, start + MAX_READ_LINES - 1)
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
