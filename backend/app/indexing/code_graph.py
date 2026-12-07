"""Code graph: edges persisted in `code_edges`, traversed with an in-memory NetworkX DiGraph per repo."""
from functools import lru_cache

import networkx as nx
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import CodeEdge
from ..schemas import ChunkIn


def _module_to_path(module: str, files: set[str]) -> str | None:
    """Resolve 'a.b.c' to a repo file: a/b/c.py, a/b/c/__init__.py, or drop the last part (from a.b import c)."""
    parts = module.split(".")
    for cut in (len(parts), len(parts) - 1):
        if cut <= 0:
            continue
        base = "/".join(parts[:cut])
        for cand in (f"{base}.py", f"{base}/__init__.py"):
            for f in files:
                if f == cand or f.endswith("/" + cand):  # handles src/ layouts
                    return f
    return None


def build_edges(chunks: list[ChunkIn]) -> list[dict]:
    files = {c.path for c in chunks if c.language == "python"}
    defs: dict[str, list[str]] = {}  # short name -> ["path::qualname"]
    for c in chunks:
        if c.symbol and c.symbol_type in {"function", "method", "class"}:
            defs.setdefault(c.symbol.split(".")[-1], []).append(f"{c.path}::{c.symbol}")
    edges: set[tuple[str, str, str]] = set()
    file_imports: dict[str, set[str]] = {}
    for c in chunks:
        if c.language != "python":
            continue
        if c.symbol and c.symbol_type in {"function", "method", "class"}:
            edges.add((f"file:{c.path}", f"sym:{c.path}::{c.symbol}", "defines"))
        if c.symbol_type == "module":
            targets = {t for m in c.extra.get("imports", []) if (t := _module_to_path(m, files)) and t != c.path}
            file_imports[c.path] = targets
            edges.update((f"file:{c.path}", f"file:{t}", "imports") for t in targets)
    for c in chunks:
        if not c.symbol or c.extra.get("part", 1) > 1:
            continue
        me = f"{c.path}::{c.symbol}"
        if c.symbol_type in {"function", "method"}:  # calls (heuristic: same file or imported files)
            scope = {c.path} | file_imports.get(c.path, set())
            for name in c.extra.get("calls", []):
                for target in defs.get(name, []):
                    if target.split("::")[0] in scope and target != me:
                        edges.add((f"sym:{me}", f"sym:{target}", "calls"))
        elif c.symbol_type == "class":
            for base in c.extra.get("bases", []):
                for target in defs.get(base.split(".")[-1], []):
                    if target != me:
                        edges.add((f"sym:{me}", f"sym:{target}", "inherits"))
    return [{"src": s, "dst": d, "kind": k, "extra": {}} for s, d, k in edges]


def save_edges(db: Session, repo_id: str, edges: list[dict]) -> None:
    for i in range(0, len(edges), 1000):
        db.execute(insert(CodeEdge).values([{**e, "repo_id": repo_id} for e in edges[i:i + 1000]]))
    db.commit()
    load_graph.cache_clear()
    file_graph.cache_clear()


@lru_cache(maxsize=8)
def load_graph(repo_id: str) -> nx.DiGraph:
    g = nx.DiGraph()
    with SessionLocal() as db:
        for e in db.scalars(select(CodeEdge).where(CodeEdge.repo_id == repo_id)):
            g.add_edge(e.src, e.dst, kind=e.kind, **(e.extra or {}))
    return g


def _by_kind(g: nx.DiGraph, node: str, kind: str, reverse: bool) -> list[str]:
    if node not in g:
        return []
    it = g.in_edges(node, data=True) if reverse else g.out_edges(node, data=True)
    return [(u if reverse else v) for u, v, d in it if d.get("kind") == kind]


def callers(repo_id: str, sym: str) -> list[str]:
    return _by_kind(load_graph(repo_id), f"sym:{sym}", "calls", reverse=True)


def callees(repo_id: str, sym: str) -> list[str]:
    return _by_kind(load_graph(repo_id), f"sym:{sym}", "calls", reverse=False)


def imports(repo_id: str, path: str) -> list[str]:
    return _by_kind(load_graph(repo_id), f"file:{path}", "imports", reverse=False)


def callers_depth(repo_id: str, sym: str, depth: int = 2) -> dict[str, int]:
    """Symbols that (transitively) call `path::qualname`, with hop distance."""
    g = load_graph(repo_id)
    seen, frontier = {}, [f"sym:{sym}"]
    for d in range(1, depth + 1):
        nxt = []
        for node in frontier:
            for u in _by_kind(g, node, "calls", reverse=True):
                if u not in seen and u != f"sym:{sym}":
                    seen[u] = d
                    nxt.append(u)
        frontier = nxt
    return seen


def file_of(node: str) -> str:
    return node.removeprefix("file:").removeprefix("sym:").split("::")[0]


@lru_cache(maxsize=8)
def file_graph(repo_id: str) -> nx.DiGraph:
    """File-level dependency graph: A -> B when A imports B or a symbol in A calls/inherits one in B."""
    g, fg = load_graph(repo_id), nx.DiGraph()
    for u, v, d in g.edges(data=True):
        kind = d.get("kind")
        if kind in {"imports", "calls", "inherits"}:
            a, b = file_of(u), file_of(v)
            if a != b:
                kinds = fg.get_edge_data(a, b, {}).get("kinds", set())
                fg.add_edge(a, b, kinds=kinds | {kind})
    return fg


def file_path_between(repo_id: str, srcs: set[str], dsts: set[str], max_hops: int = 3) -> list[str] | None:
    """Shortest file-level dependency path from any of `srcs` to any of `dsts` within max_hops edges."""
    fg = file_graph(repo_id)
    best = None
    for s in srcs:
        if s not in fg:
            continue
        lengths = nx.single_source_shortest_path(fg, s, cutoff=max_hops)
        for t in dsts:
            if t in lengths and t != s and (best is None or len(lengths[t]) < len(best)):
                best = lengths[t]
    return best


def dependents(repo_id: str, path: str, depth: int = 2) -> dict[str, int]:
    """Files that (transitively) import `path`, with hop distance."""
    g = load_graph(repo_id)
    seen, frontier = {}, [f"file:{path}"]
    for d in range(1, depth + 1):
        nxt = []
        for node in frontier:
            for u in _by_kind(g, node, "imports", reverse=True):
                if u not in seen:
                    seen[u] = d
                    nxt.append(u)
        frontier = nxt
    return {k.removeprefix("file:"): v for k, v in seen.items()}
