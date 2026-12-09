"""/api/settings/llm: BYOT. Each user saves their own Gemini API key; it is verified, encrypted and never returned.

GET    /api/settings/llm          status (configured?, masked key, models in use)
GET    /api/settings/llm/models   Gemini chat models the saved key can use (for the model dropdown)
PUT    /api/settings/llm          save / replace the key and/or change the model (verified with one tiny call)
DELETE /api/settings/llm          remove the key
"""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..agent import byot
from ..agent.byot import LLMKeyInvalid
from ..agent.llm import LLMBadRequest, LLMRateLimited, LLMUnavailable, verify_key
from ..auth.deps import get_current_user
from ..db import get_db
from ..models import User, UserLLMKey

router = APIRouter(prefix="/api/settings", tags=["settings"])
log = logging.getLogger(__name__)


class LLMSettingsOut(BaseModel):
    provider: str = byot.PROVIDER
    configured: bool                       # the user has a usable saved key
    key_hint: str | None = None            # last 4 characters, e.g. "a9F2"
    model: str | None = None
    fast_model: str | None = None
    verified_at: datetime | None = None
    server_fallback: bool = False          # true only when ALLOW_SERVER_LLM_KEY is on (local development)
    needs_reentry: bool = False            # a key is saved but cannot be decrypted (server secret changed)
    models: list[str] = []                 # filled by PUT (the models the key can use)


class LLMSettingsIn(BaseModel):
    api_key: str | None = Field(default=None, max_length=400)   # omit to keep the saved key (model change only)
    model: str | None = Field(default=None, max_length=100)

    @field_validator("api_key")
    @classmethod
    def _key_format(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = byot.clean_key(v)
        if not byot.KEY_RE.match(v):
            raise ValueError("this does not look like a Gemini API key (paste the whole key from Google AI Studio)")
        return v

    @field_validator("model")
    @classmethod
    def _model_format(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v else None


def _out(row: UserLLMKey | None, models: list[str] | None = None) -> LLMSettingsOut:
    fallback = byot.server_config() is not None
    if row is None:
        return LLMSettingsOut(configured=False, server_fallback=fallback)
    readable = byot.decrypt_key(row.key_encrypted) is not None
    return LLMSettingsOut(configured=readable, key_hint=row.key_hint, model=row.model, fast_model=row.fast_model,
                          verified_at=row.verified_at, server_fallback=fallback, needs_reentry=not readable,
                          models=models or [])


def _verify(api_key: str, model: str | None) -> tuple[list[str], str]:
    """Map verification failures to clear 4xx/5xx messages (the key itself never appears in them)."""
    try:
        return verify_key(api_key, model)
    except LLMKeyInvalid:
        raise HTTPException(400, "Google rejected this API key. Check it in Google AI Studio "
                                 "(aistudio.google.com/apikey) and that the Gemini API is enabled.")
    except LLMRateLimited as e:
        raise HTTPException(429, f"{e}. Wait a minute and save again.")
    except LLMBadRequest as e:
        raise HTTPException(400, str(e))
    except LLMUnavailable as e:
        raise HTTPException(503, str(e))


@router.get("/llm", response_model=LLMSettingsOut)
def get_llm_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _out(db.get(UserLLMKey, user.id))


@router.get("/llm/models", response_model=list[str])
def list_models(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(UserLLMKey, user.id)
    key = byot.decrypt_key(row.key_encrypted) if row else None
    if not key:
        raise HTTPException(404, "no Gemini API key saved")
    models, _ = _verify(key, row.model)
    return models


@router.put("/llm", response_model=LLMSettingsOut)
def save_llm_settings(body: LLMSettingsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(UserLLMKey, user.id)
    key = body.api_key or (byot.decrypt_key(row.key_encrypted) if row else None)
    if not key:
        raise HTTPException(400, "enter your Gemini API key")
    models, model = _verify(key, body.model)
    fast = byot.default_fast_model(models, model)
    now = datetime.now(timezone.utc)
    if row is None:
        row = UserLLMKey(user_id=user.id, provider=byot.PROVIDER)
        db.add(row)
    if body.api_key:
        row.key_encrypted = byot.encrypt_key(key)
        row.key_hint = byot.mask(key)
    row.model, row.fast_model, row.verified_at = model, fast, now
    db.commit()
    log.info("user %s saved a Gemini key (…%s), model %s", user.id, row.key_hint, model)
    return _out(row, models)


@router.delete("/llm", status_code=status.HTTP_204_NO_CONTENT)
def delete_llm_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(UserLLMKey, user.id)
    if row is not None:
        db.delete(row)
        db.commit()
        log.info("user %s removed their Gemini key", user.id)
