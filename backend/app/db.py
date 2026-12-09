"""PostgreSQL + pgvector engine/session. Tables are created on startup (no Alembic for the hackathon)."""
from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


# Neon: serverless Postgres; pool_pre_ping + short recycle handle compute auto-suspend
engine = create_engine(get_settings().sqlalchemy_url or "postgresql+psycopg://localhost/unset",
                       pool_pre_ping=True, pool_recycle=300, pool_size=5, max_overflow=5, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:  # columns added after the first deploy (no Alembic)
        conn.execute(text("ALTER TABLE repositories ADD COLUMN IF NOT EXISTS detail text"))
        conn.execute(text("ALTER TABLE repositories ADD COLUMN IF NOT EXISTS chunks_indexed integer DEFAULT 0"))
        conn.execute(text("ALTER TABLE repositories ADD COLUMN IF NOT EXISTS name varchar(200)"))
        conn.execute(text("ALTER TABLE repositories ADD COLUMN IF NOT EXISTS worker varchar(255)"))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS name varchar(100)"))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar integer"))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS handle varchar(40)"))
    _check_embed_dim()


def _check_embed_dim() -> None:
    """Edge case I3: fail fast if EMBED_DIM does not match the existing column."""
    with engine.connect() as conn:
        dim = conn.execute(text(
            "SELECT atttypmod FROM pg_attribute WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'"
        )).scalar()
    if dim is not None and dim != get_settings().EMBED_DIM:
        raise RuntimeError(f"chunks.embedding is vector({dim}) but EMBED_DIM={get_settings().EMBED_DIM}. "
                           "Drop the chunks table or fix EMBED_DIM.")


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
