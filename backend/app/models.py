"""ORM models. One PostgreSQL database holds users, jobs, chunks + embeddings, graph edges and image facts."""
import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (Boolean, Computed, DateTime, Float, ForeignKey, Index, Integer, String, Text)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from .config import get_settings
from .db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)  # null for accounts made before names
    avatar: Mapped[int | None] = mapped_column(Integer, nullable=True)     # 1..AVATAR_COUNT, picked at random first
    handle: Mapped[str | None] = mapped_column(String(40), nullable=True)  # display name from HANDLES, random, fixed
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TokenDenylist(Base):
    __tablename__ = "token_denylist"
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))



class UserLLMKey(Base):
    """BYOT: one Gemini key per user, encrypted with Fernet (KEY_ENCRYPTION_SECRET). The plain key is never stored,
    returned by the API or logged; key_hint (last 4 chars) is what the UI shows."""
    __tablename__ = "user_llm_keys"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20), default="gemini")
    key_encrypted: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(8))
    model: Mapped[str] = mapped_column(String(100))
    fast_model: Mapped[str] = mapped_column(String(100))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

class Repository(Base):
    __tablename__ = "repositories"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str | None] = mapped_column(String(200))         # project name (repo name / zip name)
    source_type: Mapped[str] = mapped_column(String(10))          # github | zip
    source_ref: Mapped[str] = mapped_column(Text)                 # URL or uploaded filename
    ref: Mapped[str | None] = mapped_column(String(255))          # requested branch/tag
    commit_sha: Mapped[str | None] = mapped_column(String(100))   # git SHA or "zip-sha256:<hash>"
    status: Mapped[str] = mapped_column(String(20), default="queued")
    stage: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    detail: Mapped[str | None] = mapped_column(Text)                # human-readable current step
    chunks_indexed: Mapped[int] = mapped_column(Integer, default=0)
    worker: Mapped[str | None] = mapped_column(String(255))         # host running the job (shared DB)
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    skipped: Mapped[dict] = mapped_column(JSONB, default=dict)
    errors: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(Text)
    modality: Mapped[str] = mapped_column(String(20))
    language: Mapped[str | None] = mapped_column(String(30))
    symbol: Mapped[str | None] = mapped_column(Text)
    symbol_type: Mapped[str | None] = mapped_column(String(20))
    start_line: Mapped[int | None] = mapped_column(Integer)
    end_line: Mapped[int | None] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer)
    image_ref: Mapped[str | None] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)
    injection_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    embedding = mapped_column(Vector(get_settings().EMBED_DIM), nullable=True)
    search_tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', search_text)", persisted=True))

    __table_args__ = (
        Index("ix_chunks_repo_modality", "repo_id", "modality"),
        Index("ix_chunks_repo_symbol", "repo_id", "symbol"),
        Index("ix_chunks_repo_path", "repo_id", "path"),
        Index("ix_chunks_tsv", "search_tsv", postgresql_using="gin"),
        Index("ix_chunks_embedding_hnsw", "embedding", postgresql_using="hnsw",
              postgresql_with={"m": 16, "ef_construction": 64},
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )


class CodeEdge(Base):
    """Graph edges: defines | imports | calls | inherits | references | depicts."""
    __tablename__ = "code_edges"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    src: Mapped[str] = mapped_column(Text)
    dst: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20))
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)


class Conversation(Base):
    """A chat thread inside one project (repository). Deleted with the repository."""
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class ChatMessage(Base):
    """One turn. Assistant messages keep citations / evidence / trace in `payload` so the UI can re-render them."""
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))                 # user | assistant
    content: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ImageFact(Base):
    __tablename__ = "image_facts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    image_ref: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str | None] = mapped_column(String(30))
    facts: Mapped[dict] = mapped_column(JSONB, default=dict)
