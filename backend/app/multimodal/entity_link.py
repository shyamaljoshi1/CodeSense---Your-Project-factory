"""Link diagram components / UI labels / ERD tables to code anchors (PHASE_2 §2.2).

link(db, repo_id, name, kind, summary) -> [{"chunk_id", "path", "symbol", "symbol_type", "score", "fuzzy",
                                           "semantic", "method"}], best first, score >= LINK_THRESHOLD.
  fuzzy    = rapidfuzz token_set_ratio(name, symbol / module path words) / 100   (name match)
  semantic = cosine(embed("{name} {kind} {summary}"), chunk embedding)          (meaning match)
  score    = 0.5 * fuzzy + 0.5 * semantic, +0.1 for an exact name, x0.85 for test files.
Computed on demand (works for repositories ingested before this module existed); no LLM call.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..indexing import store
from ..indexing.embedder import embed_query
from ..indexing.tokenize import identifier_parts
from ..models import Chunk

LINK_THRESHOLD = 0.6
FUZZY_MIN = 80
LINKABLE = ("function", "method", "class", "module", "table", "endpoint")
GENERIC = {"user", "users", "client", "browser", "internet", "app", "application", "system", "server",
           "service", "frontend", "backend", "ui", "web", "api", "database", "db"}
TEST_PATH = re.compile(r"(^|/)(tests?|testing|fixtures?)(/|$)|(^|/)test_[^/]*$|_test\.\w+$")
TEST_PENALTY = 0.85        # diagrams depict production components, rarely tests


@dataclass(frozen=True)
class Candidate:
    chunk_id: str
    path: str
    symbol: str | None
    symbol_type: str
    label: str          # normalised words used for fuzzy matching


def _words(s: str) -> str:
    toks = []
    for w in re.findall(r"[A-Za-z0-9]+", s):
        parts = identifier_parts(w)
        toks.extend(parts[1:] if len(parts) > 1 else parts)
    return " ".join(toks)


@lru_cache(maxsize=8)
def _candidates_cached(repo_id: str, rows: tuple) -> tuple[Candidate, ...]:
    out = []
    for cid, path, symbol, stype in rows:
        if stype == "module":
            stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if stem == "__init__":
                stem = path.rsplit("/", 2)[-2] if "/" in path else stem
            label = _words(stem)
        else:
            label = _words((symbol or "").split(".")[-1])
        if label:
            out.append(Candidate(cid, path, symbol, stype, label))
    return tuple(out)


def candidates(db: Session, repo_id: str) -> tuple[Candidate, ...]:
    rows = db.execute(select(Chunk.id, Chunk.path, Chunk.symbol, Chunk.symbol_type).where(
        Chunk.repo_id == repo_id, Chunk.symbol_type.in_(LINKABLE))).all()
    return _candidates_cached(repo_id, tuple(sorted(tuple(r) for r in rows)))


def _cos(a, b) -> float:
    if a is None or b is None:
        return 0.0
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b / d) if d else 0.0


def link(db: Session, repo_id: str, name: str, kind: str | None = None, summary: str = "",
         top: int = 3) -> list[dict]:
    name = (name or "").strip()
    norm = _words(name)
    if not norm:
        return []
    cands = candidates(db, repo_id)
    scored: dict[str, dict] = {}

    # 1) name match (skip one-word generic names like "User" or "Database": they match everything)
    if norm not in GENERIC and cands:
        labels = [c.label for c in cands]
        for _, score, idx in process.extract(norm, labels, scorer=fuzz.token_set_ratio, limit=60,
                                             score_cutoff=FUZZY_MIN):
            c = cands[idx]
            # token_set_ratio gives 100 for subsets ("document" vs "document consumer"); damp the short side
            penalty = min(len(norm), len(c.label)) / max(len(norm), len(c.label))
            f = (score / 100) * (0.75 + 0.25 * penalty)
            if c.chunk_id not in scored or f > scored[c.chunk_id]["fuzzy"]:
                scored[c.chunk_id] = {"cand": c, "fuzzy": f}

    # 2) meaning match: dense search over code with the component description
    qvec = embed_query(f"{name} {kind or ''} {summary}".strip())
    for chunk, sim in store.dense_search(db, repo_id, qvec, 5, "code"):
        if chunk.symbol_type in LINKABLE and chunk.id not in scored:
            label = _words((chunk.symbol or chunk.path).split(".")[-1])
            scored[chunk.id] = {"cand": Candidate(chunk.id, chunk.path, chunk.symbol, chunk.symbol_type, label),
                                "fuzzy": fuzz.token_set_ratio(norm, label) / 100 * 0.5}
    if not scored:
        return []

    # semantic score for every candidate from its stored embedding
    rows = db.execute(select(Chunk.id, Chunk.embedding).where(Chunk.id.in_(list(scored)))).all()
    emb = {cid: e for cid, e in rows}
    out = []
    for cid, s in scored.items():
        c: Candidate = s["cand"]
        sem = max(0.0, _cos(qvec, emb.get(cid)))
        score = 0.5 * s["fuzzy"] + 0.5 * sem
        if c.label == norm:
            score += 0.1                                   # exact name: strong signal
        if TEST_PATH.search(c.path):
            score *= TEST_PENALTY
        method = "name+semantic" if s["fuzzy"] >= FUZZY_MIN / 100 * 0.75 else "semantic"
        out.append({"chunk_id": cid, "path": c.path, "symbol": c.symbol, "symbol_type": c.symbol_type,
                    "score": round(min(1.0, score), 3), "fuzzy": round(s["fuzzy"], 3),
                    "semantic": round(sem, 3), "method": method})
    out.sort(key=lambda x: (-x["score"], x["symbol_type"] != "module"))
    # one anchor per file is enough to reason about file-level dependencies
    seen, kept = set(), []
    for x in out:
        if x["score"] >= LINK_THRESHOLD and x["path"] not in seen:
            seen.add(x["path"])
            kept.append(x)
    return kept[:top]
