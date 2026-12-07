"""Password hashing (Argon2id via pwdlib) and JWT issue/verify."""
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from ..config import get_settings

_hasher = PasswordHash.recommended()  # Argon2id, salted automatically
# Pre-computed hash used to keep login timing similar for unknown emails (edge case A9)
DUMMY_HASH = _hasher.hash("dummy-password-for-timing")
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(user_id: int) -> tuple[str, int, str, datetime]:
    s = get_settings()
    jti = uuid.uuid4().hex
    exp = datetime.now(timezone.utc) + timedelta(minutes=s.JWT_EXPIRE_MINUTES)
    token = jwt.encode({"sub": str(user_id), "jti": jti, "exp": exp}, s.JWT_SECRET, algorithm=ALGORITHM)
    return token, s.JWT_EXPIRE_MINUTES * 60, jti, exp


def decode_token(token: str) -> dict:
    """Raises jwt.PyJWTError on bad signature / expiry / alg (edge cases A2, A3)."""
    s = get_settings()
    return jwt.decode(token, s.JWT_SECRET, algorithms=[ALGORITHM],
                      leeway=s.JWT_LEEWAY_S, options={"require": ["sub", "jti", "exp"]})
