"""Sentence-transformers embedder (lazy singleton). bge-small-en-v1.5 -> 384-d normalised vectors."""
import threading
from functools import lru_cache

from ..config import get_settings

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


_lock = threading.Lock()


@lru_cache
def _load():
    from sentence_transformers import SentenceTransformer
    s = get_settings()
    model = SentenceTransformer(s.EMBED_MODEL)
    model.max_seq_length = min(model.max_seq_length or 512, s.EMBED_MAX_TOKENS)
    return model


def _model():
    """Load once, under a lock: two ingest threads importing torch/sklearn at the same time can fail."""
    with _lock:
        return _load()


def warm_up() -> None:
    """Called at API startup so the first ingest/chat never imports the model inside a worker thread."""
    _model().encode(["warm up"], show_progress_bar=False)


def embed_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    vecs = _model().encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)
    return [v.tolist() for v in vecs]


def embed_query(query: str) -> list[float]:
    prefix = BGE_QUERY_PREFIX if "bge" in get_settings().EMBED_MODEL.lower() else ""
    return embed_texts([prefix + query])[0]


def embedding_input(path: str, symbol: str | None, extra: dict, text: str, max_chars: int = 4000) -> str:
    """Prefix path + symbol + signature so a text model works for code."""
    sig = extra.get("signature", "") if extra else ""
    doc = extra.get("docstring", "") if extra else ""
    return f"{path}\n{symbol or ''} {sig}\n{doc}\n{text}"[:max_chars]
