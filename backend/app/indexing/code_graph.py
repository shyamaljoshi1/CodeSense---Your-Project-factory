"""Code graph: edges persisted in `code_edges`, traversed with an in-memory NetworkX DiGraph per repo."""
import posixpath
import re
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


JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte")
# Languages where a directory is a package: code calls same-package code without importing it.
SAME_DIR_SCOPE = {"java", "go", "kotlin", "scala", "csharp", "swift"}
MAX_TARGETS_PER_IMPORT = 20


class _FileIndex:
    """Suffix index over repo file paths: 'models/user' finds app/models/user.rb in O(1)."""

    def __init__(self, files: set[str]):
        self.files = files
        self.by_suffix: dict[str, list[str]] = {}
        self.by_dir_suffix: dict[str, list[str]] = {}
        for f in files:
            parts = posixpath.splitext(f)[0].split("/")
            for i in range(len(parts)):
                self.by_suffix.setdefault("/".join(parts[i:]), []).append(f)
            dparts = parts[:-1]
            for i in range(len(dparts)):
                self.by_dir_suffix.setdefault("/".join(dparts[i:]), []).append(f)

    def suffix(self, key: str) -> list[str]:
        return self.by_suffix.get(key.strip("/"), [])

    def package_dir(self, key: str) -> list[str]:
        return self.by_dir_suffix.get(key.strip("/"), [])


def _resolve_import(imp: str, src: str, lang: str | None, idx: _FileIndex) -> list[str]:
    """Map one import string to repo files (best effort; external packages simply resolve to nothing)."""
    here = posixpath.dirname(src)
    if lang in {"javascript", "typescript"}:
        if imp.startswith("."):
            base = posixpath.normpath(posixpath.join(here, imp))
            cands = [base] + [base + e for e in JS_EXTS] + [f"{base}/index{e}" for e in JS_EXTS]
            return [c for c in cands if c in idx.files][:1]
        for alias in ("@/", "~/", "src/"):
            if imp.startswith(alias):
                hits = idx.suffix(imp[len(alias):]) + idx.suffix("src/" + imp[len(alias):])
                return list(dict.fromkeys(hits))[:1]
        return []                                                   # npm package
    if lang in {"c", "cpp"}:
        local = posixpath.normpath(posixpath.join(here, imp))
        headers = [local] if local in idx.files else \
            [f for f in idx.suffix(posixpath.splitext(imp)[0]) if f.endswith(posixpath.splitext(imp)[1])][:3]
        # util.h is usually implemented in util.c / util.cpp next to it: link that too (calls resolve there)
        impls = [f for h in headers for f in idx.suffix(posixpath.splitext(h)[0])
                 if f != h and f.endswith((".c", ".cc", ".cpp", ".cxx"))]
        return headers + impls
    key = imp.replace("\\", "/").replace("::", "/").strip()
    if lang not in {"go", "ruby", "lua", "bash", "perl", "r", "julia", "zig"}:
        key = key.replace(".", "/")                                 # java a.b.C, kotlin, scala, c#, dart pkgs
    key = re.sub(r"^(crate|self|super|package:[\w-]+)/", "", key).strip("/*")
    if lang == "go":                                                # Go imports a package = a directory
        return idx.package_dir(key)[:MAX_TARGETS_PER_IMPORT] or idx.package_dir("/".join(key.split("/")[-2:]))[
            :MAX_TARGETS_PER_IMPORT]
    for k in (key, key.rsplit("/", 1)[0] if "/" in key else ""):   # a.b.Class or a::b::function
        if k and (hits := idx.suffix(k)):
            return hits[:MAX_TARGETS_PER_IMPORT]
    return idx.package_dir(key)[:MAX_TARGETS_PER_IMPORT]            # C# namespace / java wildcard import


def build_edges(chunks: list[ChunkIn]) -> list[dict]:
    files = {c.path for c in chunks if c.language == "python"}
    code_files = {c.path for c in chunks if c.modality == "code" and c.language}
    idx = _FileIndex(code_files)
    lang_of = {c.path: c.language for c in chunks if c.modality == "code"}
    defs: dict[str, list[str]] = {}  # short name -> ["path::qualname"]
    for c in chunks:
        if c.symbol and c.symbol_type in {"function", "method", "class"}:
            defs.setdefault(c.symbol.split(".")[-1], []).append(f"{c.path}::{c.symbol}")
    edges: set[tuple[str, str, str]] = set()
    file_imports: dict[str, set[str]] = {}
    for c in chunks:
        if c.modality != "code":
            continue
        if c.symbol and c.symbol_type in {"function", "method", "class"}:
            edges.add((f"file:{c.path}", f"sym:{c.path}::{c.symbol}", "defines"))
        if c.symbol_type == "module":
            if c.language == "python":
                targets = {t for m in c.extra.get("imports", []) if (t := _module_to_path(m, files)) and t != c.path}
            else:
                targets = {t for m in c.extra.get("imports", [])
                           for t in _resolve_import(m, c.path, c.language, idx) if t != c.path}
            file_imports[c.path] = targets
            edges.update((f"file:{c.path}", f"file:{t}", "imports") for t in targets)
    for c in chunks:
        if not c.symbol or c.extra.get("part", 1) > 1:
            continue
        me = f"{c.path}::{c.symbol}"
        if c.symbol_type in {"function", "method"}:  # calls (heuristic: same file, imported files, same package)
            scope = {c.path} | file_imports.get(c.path, set())
            if c.language in SAME_DIR_SCOPE:
                here = posixpath.dirname(c.path)
                scope |= {f for f in idx.package_dir(here) if posixpath.dirname(f) == here
                          and lang_of.get(f) == c.language}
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
