"""FastAPI dependencies: current user (401) and repository ownership (403/404)."""
import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..agent.byot import LLMConfig, LLMKeyMissing, llm_config_for
from ..db import get_db
from ..models import Repository, TokenDenylist, User
from .security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

_UNAUTH = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated",
                        headers={"WWW-Authenticate": "Bearer"})


def get_token_claims(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> dict:
    if not token:
        raise _UNAUTH                                            # A1
    try:
        claims = decode_token(token)                             # A2, A3
    except jwt.PyJWTError:
        raise _UNAUTH
    if db.get(TokenDenylist, claims["jti"]):                     # A4
        raise _UNAUTH
    return claims


def get_current_user(claims: dict = Depends(get_token_claims), db: Session = Depends(get_db)) -> User:
    try:
        user = db.get(User, int(claims["sub"]))
    except (TypeError, ValueError):
        raise _UNAUTH
    if not user:
        raise _UNAUTH
    return user


def get_owned_repo(repo_id: str, db: Session, user: User) -> Repository:
    """404 for unknown/malformed id (A6), 403 for another user's repo (A5)."""
    try:
        uuid.UUID(repo_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="repository not found")
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="repository not found")
    if repo.owner_id != user.id:
        raise HTTPException(status_code=403, detail="forbidden")
    return repo


READY_STATES = {"ready", "ready_partial"}


def require_ready(repo: Repository) -> None:
    """Edge case C2: 409 while ingesting or failed."""
    if repo.status not in READY_STATES:
        raise HTTPException(status_code=409, detail={"message": "repository not ready",
                                                     "status": repo.status, "stage": repo.stage})


def require_llm(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> LLMConfig:
    """BYOT: the caller's Gemini config. Raises LLMKeyMissing (-> 428 with code llm_key_missing) if none is saved."""
    cfg = llm_config_for(db, user.id)
    if cfg is None:
        raise LLMKeyMissing("Add your Gemini API key in Settings to use AI features.")
    return cfg
