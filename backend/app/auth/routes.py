"""/api/auth: register, login, refresh, logout, me."""
from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import TokenDenylist, User
from ..schemas import AVATAR_COUNT, HANDLES, ProfileIn, RegisterIn, TokenOut, UserOut
from .deps import get_current_user, get_token_claims
from .security import DUMMY_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def random_avatar() -> int:
    return secrets.randbelow(AVATAR_COUNT) + 1


def random_handle() -> str:
    return secrets.choice(HANDLES)


def _out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, name=user.name, avatar=user.avatar, handle=user.handle)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(status_code=409, detail="email already registered")      # A7
    user = User(email=body.email, name=body.name, avatar=random_avatar(), handle=random_handle(),
                password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # race on the unique constraint
        db.rollback()
        raise HTTPException(status_code=409, detail="email already registered")
    return _out(user)


@router.post("/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    # Always run one hash verification so timing is similar for unknown emails (A9)
    ok = verify_password(form.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        raise HTTPException(status_code=401, detail="invalid credentials",
                            headers={"WWW-Authenticate": "Bearer"})
    token, expires_in, _, _ = create_access_token(user.id)
    return TokenOut(access_token=token, expires_in=expires_in)


@router.post("/refresh", response_model=TokenOut)
def refresh(claims: dict = Depends(get_token_claims), user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    """Sliding session: swap a still-valid token for a fresh one (the old one is revoked). The web app calls this
    shortly before expiry, so a user watching a long ingestion is not logged out after JWT_EXPIRE_MINUTES."""
    db.merge(TokenDenylist(jti=claims["jti"], expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc)))
    db.commit()
    token, expires_in, _, _ = create_access_token(user.id)
    return TokenOut(access_token=token, expires_in=expires_in)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(claims: dict = Depends(get_token_claims), db: Session = Depends(get_db)):
    exp = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    db.merge(TokenDenylist(jti=claims["jti"], expires_at=exp))
    # housekeeping: drop expired denylist rows
    db.execute(delete(TokenDenylist).where(TokenDenylist.expires_at < datetime.now(timezone.utc)))
    db.commit()


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.avatar is None or not user.handle:   # accounts made before these existed get random ones, once
        user.avatar = user.avatar or random_avatar()
        user.handle = user.handle or random_handle()
        db.commit()
    return _out(user)


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Profile settings the user can change: only the avatar (1..AVATAR_COUNT). The handle is fixed."""
    user.avatar = body.avatar
    db.commit()
    return _out(user)
