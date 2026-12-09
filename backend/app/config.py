"""Backend settings, read from environment variables or backend/.env (never hardcode secrets).

Deployment: set the variables in your host's environment (see backend/.env.example). Locally: copy
backend/.env.example to backend/.env. A .env in the repository root is still read for older setups;
backend/.env wins over it, and real environment variables win over both."""
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRETS = {"", "change-me", "change-me-to-a-long-random-string"}
BACKEND_DIR = Path(__file__).resolve().parents[1]           # .../backend
ENV_FILES = (BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env")  # later file wins; works from any working dir


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILES, env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = ""  # Neon connection string (postgresql://...?sslmode=require)

    JWT_SECRET: str = ""
    JWT_EXPIRE_MINUTES: int = 30
    JWT_LEEWAY_S: int = 30

    # Google Gemini through its OpenAI-compatible endpoint (the openai SDK works unchanged)
    LLM_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    # BYOT: there is no server Gemini key. Every user saves their own key in Settings (stored encrypted).
    # Secret that encrypts users' Gemini keys at rest. Set a long random value in production and never
    # change it (changing it makes saved keys unreadable: users must enter them again). Empty: derived from JWT_SECRET.
    KEY_ENCRYPTION_SECRET: str = ""
    # Hugging Face token: optional, avoids anonymous rate limits when downloading the embedding model
    HF_TOKEN: str = ""
    LLM_MODEL: str = "gemini-3-flash-preview"        # answers, analysis, test generation
    LLM_FAST_MODEL: str = "gemini-flash-lite-latest"  # router
    VLM_MODEL: str = "gemini-3-flash-preview"        # image parsing (diagrams, screenshots)
    LLM_TIMEOUT_S: int = 60
    LLM_TEMPERATURE: float | None = None             # set 0 for reproducible evaluation runs (overrides every call)

    EMBED_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBED_MAX_TOKENS: int = 256                # model input cap: 256 is ~2x faster than 512 on CPU
    EMBED_DIM: int = 384
    RERANKER_ENABLED: bool = False
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"

    DATA_DIR: Path = Path("./data")
    MAX_ZIP_MB: int = 200
    MAX_UNCOMPRESSED_MB: int = 1000
    MAX_FILES: int = 20000
    MAX_FILE_MB: int = 5
    VISION_ENABLED: bool = True                # False: images indexed locally only (name, size, SVG text, doc context)
    MAX_IMAGES_VLM: int = 5                    # Gemini calls per ingest: diagram-like images only (free-tier limits)
    VISION_MIN_INTERVAL_S: float = 6.0         # space vision calls (~10 requests/minute)
    VISION_MAX_SIDE: int = 1600
    CLONE_TIMEOUT_S: int = 180

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:4173"  # comma-separated; add your deployed web origin

    @property
    def sqlalchemy_url(self) -> str:
        """Accept the Neon string as copied (postgresql://... or postgres://...) and use the psycopg 3 driver."""
        url = self.DATABASE_URL.strip()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def repos_dir(self) -> Path:
        return self.DATA_DIR / "repos"

    @property
    def uploads_dir(self) -> Path:
        return self.DATA_DIR / "uploads"

    def assert_secure(self) -> None:
        """Edge case A10: refuse to start with a missing/placeholder JWT secret."""
        if self.JWT_SECRET in PLACEHOLDER_SECRETS or len(self.JWT_SECRET) < 32:
            raise RuntimeError("JWT_SECRET is missing, a placeholder, or shorter than 32 chars. Set it in .env")
        if not self.DATABASE_URL or "your-neon" in self.DATABASE_URL:
            raise RuntimeError("DATABASE_URL is not set. Paste your Neon connection string into .env")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.HF_TOKEN and not os.environ.get("HF_TOKEN"):
        os.environ["HF_TOKEN"] = s.HF_TOKEN  # read by huggingface_hub / sentence-transformers
    return s
