"""BYOT (bring your own token): each user's own Gemini key drives every LLM call made for them.

Flow
- The user saves a key in Settings -> it is verified against Google, encrypted (Fernet) and stored in user_llm_keys.
- Every API request that needs the LLM resolves the user's LLMConfig (llm_config_for) and runs inside
  `use_llm(cfg)`. agent/llm.py reads the active config with `current()`, so agent, analysis and test-generation
  code never touches keys.
- Background work does not inherit request context: ingestion receives the config explicitly
  (pipeline.submit(..., llm=cfg)), streaming responses wrap their iterator with `bind_iter`.

Deployment notes: nothing lives only in process memory (keys are in Postgres, encrypted), so several API
instances can run behind a load balancer. KEY_ENCRYPTION_SECRET must be identical on all instances.
"""
import base64
import hashlib
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from ..config import get_settings

log = logging.getLogger(__name__)

PROVIDER = "gemini"
# Classic keys are "AIza..." (letters, digits, - _); newer Google keys look like "AQ.Ab8..." (with dots).
# This is only a sanity check: verify_key() asks Google whether the key really works.
KEY_RE = re.compile(r"^[A-Za-z0-9._~+/=\-]{20,300}$")
_KEY_NOISE = re.compile(r"[\s\u200b-\u200d\u2060\ufeff\u00a0]+")


def clean_key(v: str) -> str:
    """Drop whitespace, line breaks, invisible characters and wrapping quotes a copy-paste can add."""
    return _KEY_NOISE.sub("", v).strip("\"'`")


# Chat models a user may pick: Gemini text models, not TTS / image / audio / live / embedding variants.
_EXCLUDE = re.compile(r"tts|image|audio|live|embedding|robotics|computer-use|transcribe|translate|aqa|nano|imagen|veo",
                      re.I)
PREFERRED = ("gemini-3-flash-preview", "gemini-flash-latest", "gemini-2.5-flash", "gemini-pro-latest")
PREFERRED_FAST = ("gemini-flash-lite-latest", "gemini-2.5-flash-lite")


class LLMKeyMissing(Exception):
    """No Gemini key saved for this user (and server fallback disabled)."""


class LLMKeyInvalid(Exception):
    """Google rejected the user's key (revoked, wrong project, API not enabled)."""


@dataclass(frozen=True)
class LLMConfig:
    api_key: str = field(repr=False)          # never printed in logs / tracebacks
    model: str
    fast_model: str
    vision_model: str
    source: str = "user"                      # user | server
    user_id: int | None = None

    @property
    def key_hint(self) -> str:
        return mask(self.api_key)


_current: ContextVar[LLMConfig | None] = ContextVar("codesense_llm_config", default=None)


# ---------- encryption ----------
def _fernet() -> Fernet:
    s = get_settings()
    secret = s.KEY_ENCRYPTION_SECRET or s.JWT_SECRET
    if not s.KEY_ENCRYPTION_SECRET:
        log.debug("KEY_ENCRYPTION_SECRET not set: deriving the key-encryption key from JWT_SECRET")
    digest = hashlib.sha256(b"codesense-byot-v1:" + secret.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_key(api_key: str) -> str:
    return _fernet().encrypt(api_key.encode()).decode()


def decrypt_key(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None                            # secret changed: the user has to save the key again


def mask(api_key: str) -> str:
    return api_key[-4:] if len(api_key) >= 8 else "****"


# ---------- per-request / per-job config ----------
def server_config() -> LLMConfig | None:
    s = get_settings()
    if not s.ALLOW_SERVER_LLM_KEY or not s.LLM_API_KEY or s.LLM_API_KEY.startswith("your-"):
        return None
    return LLMConfig(api_key=s.LLM_API_KEY, model=s.LLM_MODEL, fast_model=s.LLM_FAST_MODEL,
                     vision_model=s.VLM_MODEL, source="server")


def llm_config_for(db: Session, user_id: int) -> LLMConfig | None:
    """The user's saved key (decrypted), else the server key if ALLOW_SERVER_LLM_KEY, else None."""
    from ..models import UserLLMKey
    row = db.get(UserLLMKey, user_id)
    if row is not None:
        key = decrypt_key(row.key_encrypted)
        if key:
            return LLMConfig(api_key=key, model=row.model, fast_model=row.fast_model, vision_model=row.model,
                             source="user", user_id=user_id)
        log.warning("user %s: saved Gemini key cannot be decrypted (KEY_ENCRYPTION_SECRET changed?)", user_id)
    return server_config()


def current() -> LLMConfig:
    """Config for the LLM call being made now. Raises LLMKeyMissing when none is active."""
    cfg = _current.get()
    if cfg is None:
        cfg = server_config()
    if cfg is None:
        raise LLMKeyMissing("Add your Gemini API key in Settings to use AI features.")
    return cfg


def has_llm() -> bool:
    return _current.get() is not None or server_config() is not None


@contextmanager
def use_llm(cfg: LLMConfig | None):
    token = _current.set(cfg)
    try:
        yield cfg
    finally:
        _current.reset(token)


def bind_iter(it: Iterator, cfg: LLMConfig | None) -> Iterator:
    """Re-activate cfg around every step of an iterator. Needed for StreamingResponse: Starlette advances a sync
    generator in worker threads, each with a fresh copy of the request's context, so a ContextVar set inside
    the endpoint (or inside the generator) would be lost between steps."""
    while True:
        token = _current.set(cfg)
        try:
            item = next(it)
        except StopIteration:
            return
        finally:
            _current.reset(token)
        yield item


# ---------- model choice ----------
def chat_models(all_ids: list[str]) -> list[str]:
    ids = sorted({i.removeprefix("models/") for i in all_ids})
    return [i for i in ids if i.startswith("gemini") and not _EXCLUDE.search(i)]


def default_model(models: list[str]) -> str | None:
    s = get_settings()
    for m in (s.LLM_MODEL, *PREFERRED):
        if m in models:
            return m
    flash = [m for m in models if "flash" in m and "lite" not in m]
    return (flash or models or [None])[0]


def default_fast_model(models: list[str], main: str) -> str:
    s = get_settings()
    for m in (s.LLM_FAST_MODEL, *PREFERRED_FAST):
        if m in models:
            return m
    return main
