from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Union

import bcrypt
import jwt

from app.core.config import settings

# bcrypt work factor. Deliberately not a setting: production always hashes at this cost. Only the
# test suite lowers `BCRYPT_ROUNDS` (tests/conftest.py, #61) to keep it fast.
PRODUCTION_BCRYPT_ROUNDS = 12
BCRYPT_ROUNDS = PRODUCTION_BCRYPT_ROUNDS


def hash_password(plain_password: str) -> str:
    pwd_bytes = plain_password.encode("utf-8")
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


# Valid bcrypt hash (same cost as real hashes) of a random secret, used to equalize login timing when
# the account does not exist, so response time does not reveal which emails are registered.
_DUMMY_HASH = hash_password("dummy-password-for-timing-equalization")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        pwd_bytes = plain_password.encode("utf-8")
        hash_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(pwd_bytes, hash_bytes)
    except Exception:
        return False


def create_access_token(subject: Union[str, Any], expires_delta: Optional[timedelta] = None,
                        extra_claims: Optional[dict] = None) -> str:
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode = {
        "exp": expire,
        "sub": str(subject),
        "iat": datetime.now(timezone.utc)
    }
    if extra_claims:
        to_encode.update({k: v for k, v in extra_claims.items() if k not in to_encode})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str, audience: Optional[str] = None) -> Optional[dict]:
    """Household tokens have no `aud` and are decoded without an audience; the superadmin's carry `aud="admin"`
    and are decoded with it. PyJWT refuses a token whose audience does not match, in both directions, so the two
    kinds cannot be exchanged even if a claim check is ever dropped (SEC-F42)."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            audience=audience,
            options={"require": ["exp", "sub"]},
        )
        return payload
    except jwt.PyJWTError:
        return None
