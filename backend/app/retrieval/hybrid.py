"""Hybrid retrieval: pgvector dense + Postgres full-text, fused with RRF, optional cross-encoder rerank."""
import re
from functools import lru_cache

from sqlalchemy.orm import Session

from ..config import get_settings
from ..indexing import store
from ..indexing.embedder import embed_query
from ..models import Chunk

TEST_PATH = re.compile(r"(^|/)(tests?|testing)(/|$)|(^|/)test_[^/]*$|_test\.\w+$|\.(spec|test)\.[jt]sx?$")
TEST_QUERY = re.compile(r"\btests?\b|\btesting\b|\bfixtures?\b|\bpytest\b|\bcoverage\b", re.I)
TEST_WEIGHT = 0.6
IDENT = re.compile(r"`([^`]+)`|\b([a-z]+_[a-z0-9_]+|[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b")


def rrf(result_lists: list[list[tuple[Chunk, float]]], k_const: int = 60) -> list[tuple[Chunk, float]]:
    scores: dict[str, float] = {}
    by_id: dict[str, Chunk] = {}
    for results in result_lists:
        for rank, (c, _) in enumerate(results):
            scores[c.id] = scores.get(c.id, 0.0) + 1.0 / (k_const + rank + 1)
            by_id[c.id] = c
    return sorted(((by_id[i], s) for i, s in scores.items()), key=lambda x: x[1], reverse=True)


@lru_cache
def _reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(get_settings().RERANKER_MODEL)


def maybe_rerank(query: str, items: list[tuple[Chunk, float]]) -> list[tuple[Chunk, float]]:
    if not get_settings().RERANKER_ENABLED or not items:
        return items
    scores = _reranker().predict([(query, c.text[:2000]) for c, _ in items])
    return sorted(((c, float(s)) for (c, _), s in zip(items, scores)), key=lambda x: x[1], reverse=True)


def hybrid_search(db: Session, repo_id: str, query: str, k: int = 8, modality: str | None = None,
                  path_prefix: str | None = None) -> list[tuple[Chunk, float]]:
    dense = store.dense_search(db, repo_id, embed_query(query), 30, modality, path_prefix)
    keyword = store.keyword_search(db, repo_id, query, 30, modality, path_prefix)
    fused = rrf([dense, keyword])
    if not TEST_QUERY.search(query):        # tests mention everything: prefer implementation unless asked
        fused = sorted(((c, s * (TEST_WEIGHT if TEST_PATH.search(c.path) else 1.0)) for c, s in fused),
                       key=lambda x: x[1], reverse=True)
    # Symbol boost (edge case C5): exact identifiers in the question go to rank 0
    pinned: list[tuple[Chunk, float]] = []
    for m in IDENT.finditer(query):
        name = (m.group(1) or m.group(2)).split(".")[-1].strip("()")
        pinned += [(c, 1.0) for c in store.find_symbol(db, repo_id, name, limit=2)]
    seen, merged = set(), []
    for c, s in pinned + maybe_rerank(query, fused[:30]):
        if c.id not in seen:
            seen.add(c.id)
            merged.append((c, s))
    return merged[:k]
