"""/api/auth: register, login, logout, me."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import TokenDenylist, User
from ..schemas import RegisterIn, TokenOut, UserOut
from .deps import get_current_user, get_token_claims
from .security import DUMMY_HASH, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(status_code=409, detail="email already registered")      # A7
    user = User(email=body.email, name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # race on the unique constraint
        db.rollback()
        raise HTTPException(status_code=409, detail="email already registered")
    return UserOut(id=user.id, email=user.email, name=user.name)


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


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(claims: dict = Depends(get_token_claims), db: Session = Depends(get_db)):
    exp = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    db.merge(TokenDenylist(jti=claims["jti"], expires_at=exp))
    # housekeeping: drop expired denylist rows
    db.execute(delete(TokenDenylist).where(TokenDenylist.expires_at < datetime.now(timezone.utc)))
    db.commit()


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, email=user.email, name=user.name)
