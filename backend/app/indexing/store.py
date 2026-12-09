"""Chunk persistence + dense (pgvector) and keyword (Postgres full-text) search."""
import hashlib
from collections.abc import Callable

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session

from ..models import ChatMessage, Chunk, CodeEdge, Conversation, ImageFact, Repository
from ..schemas import ChunkIn
from .embedder import embed_texts, embedding_input
from .tokenize import build_search_text, query_tokens, strip_invisible



def chunk_id(repo_id: str, c: ChunkIn, ordinal: int) -> str:
    """Edge case I2: stable, collision-free id."""
    key = f"{repo_id}|{c.path}|{c.start_line}|{c.end_line}|{c.page}|{c.symbol}|{ordinal}"
    return hashlib.sha1(key.encode()).hexdigest()


def clear_repo(db: Session, repo_id: str) -> None:
    """Edge case I4: remove previous index rows in one transaction."""
    for model in (Chunk, CodeEdge, ImageFact):
        db.execute(delete(model).where(model.repo_id == repo_id))
    db.commit()


def delete_repo(db: Session, repo_id: str) -> dict[str, int]:
    """Hard-delete a project and everything derived from it, in one transaction.
    The foreign keys cascade too, but deleting explicitly also covers tables created before ON DELETE CASCADE
    was declared, and gives counts for the log. Embeddings live in chunks.embedding, so they go with the chunks."""
    conv_ids = select(Conversation.id).where(Conversation.repo_id == repo_id).scalar_subquery()
    counts = {
        "chat_messages": db.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(conv_ids))).rowcount,
        "conversations": db.execute(delete(Conversation).where(Conversation.repo_id == repo_id)).rowcount,
        "image_facts": db.execute(delete(ImageFact).where(ImageFact.repo_id == repo_id)).rowcount,
        "code_edges": db.execute(delete(CodeEdge).where(CodeEdge.repo_id == repo_id)).rowcount,
        "chunks": db.execute(delete(Chunk).where(Chunk.repo_id == repo_id)).rowcount,
        "repositories": db.execute(delete(Repository).where(Repository.id == repo_id)).rowcount,
    }
    db.commit()
    return counts


BATCH = 128  # embed + insert per batch: rows appear in Neon while the job runs, a failure keeps what is done


def _row(repo_id: str, c: ChunkIn, i: int, vec: list[float], flagger: Callable[[str], bool]) -> dict:
    return {
        "id": chunk_id(repo_id, c, i), "repo_id": repo_id, "path": c.path,
        "modality": c.modality.value, "language": c.language, "symbol": c.symbol,
        "symbol_type": c.symbol_type, "start_line": c.start_line, "end_line": c.end_line,
        "page": c.page, "image_ref": c.image_ref, "heading": c.heading,
        "text": c.text.replace("\x00", ""), "search_text": build_search_text(c.path, c.symbol, c.text),
        "extra": c.extra, "injection_flag": flagger(c.text), "embedding": vec,
    }


def index_chunks(db: Session, repo_id: str, chunks: list[ChunkIn], flagger: Callable[[str], bool],
                 on_batch: Callable[[int, int], None] | None = None) -> int:
    """Embed locally (CPU) and insert each batch with one multi-row INSERT + commit."""
    done = 0
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start:start + BATCH]
        vecs = embed_texts([embedding_input(c.path, c.symbol, c.extra, strip_invisible(c.text)) for c in batch])
        db.execute(insert(Chunk).values([_row(repo_id, c, start + j, v, flagger)
                                         for j, (c, v) in enumerate(zip(batch, vecs))]))
        db.commit()
        done += len(batch)
        if on_batch:
            on_batch(done, len(chunks))
    return done


def _filters(stmt, repo_id: str, modality: str | None, path_prefix: str | None):
    stmt = stmt.where(Chunk.repo_id == repo_id)
    if modality:
        stmt = stmt.where(Chunk.modality == modality)
    if path_prefix:
        stmt = stmt.where(Chunk.path.startswith(path_prefix, autoescape=True))
    return stmt


def dense_search(db: Session, repo_id: str, qvec: list[float], n: int = 30, modality: str | None = None,
                 path_prefix: str | None = None) -> list[tuple[Chunk, float]]:
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    dist = Chunk.embedding.cosine_distance(qvec)
    stmt = _filters(select(Chunk, (1 - dist).label("score")), repo_id, modality, path_prefix)
    return [(c, float(s)) for c, s in db.execute(stmt.order_by(dist).limit(n)).all()]


def keyword_search(db: Session, repo_id: str, query: str, n: int = 30, modality: str | None = None,
                   path_prefix: str | None = None) -> list[tuple[Chunk, float]]:
    toks = [t for t in query_tokens(query) if t.isascii()][:30]
    if not toks:
        return []
    results: list[tuple[Chunk, float]] = []
    # 1) AND query (precise), 2) OR query fallback for long natural-language questions
    for joiner in (" & ", " | "):
        tsq = func.to_tsquery("simple", joiner.join(t.replace("'", "") for t in toks))
        rank = func.ts_rank_cd(Chunk.search_tsv, tsq)
        stmt = _filters(select(Chunk, rank.label("score")), repo_id, modality, path_prefix)
        stmt = stmt.where(Chunk.search_tsv.op("@@")(tsq)).order_by(rank.desc()).limit(n)
        results = [(c, float(s)) for c, s in db.execute(stmt).all()]
        if results:
            break
    return results


def find_symbol(db: Session, repo_id: str, name: str, limit: int = 5) -> list[Chunk]:
    """Exact qualname or suffix match (".name"), code chunks first."""
    stmt = select(Chunk).where(Chunk.repo_id == repo_id, Chunk.symbol.is_not(None),
                               (Chunk.symbol == name) | Chunk.symbol.endswith("." + name, autoescape=True))
    stmt = stmt.where(Chunk.symbol_type.in_(["function", "method", "class", "table", "endpoint"]))
    return list(db.scalars(stmt.limit(limit)).all())
