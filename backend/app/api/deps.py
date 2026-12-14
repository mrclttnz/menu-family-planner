from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.household import ROLE_OWNER, Household, User

security_bearer = HTTPBearer(auto_error=False)

# "Last access" shown to the superadmin (S79): a token lasts days, so the login alone would miss an active user.
# Refreshed on an authenticated request at most once per hour and user.
LAST_ACCESS_REFRESH = timedelta(hours=1)


def _int_claim(payload: dict, name: str):
    value = payload.get(name)
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def get_current_user_allow_pending(
    credentials: HTTPAuthorizationCredentials = Depends(security_bearer),
    db: Session = Depends(get_db)
) -> User:
    """Authenticated user, even when a password change is still required (change-password and /auth/me).

    The token carries the household (`sub`), the user (`uid`) and the user's `token_version` (`ver`); the user is
    reloaded on every request, so a deactivated user or an older token (after a password change or reset) is
    rejected at once. Tokens without `uid`/`ver` (issued before S35) are rejected.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate household credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not credentials or not credentials.credentials:
        raise credentials_exception

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise credentials_exception

    if payload.get("typ") is not None:  # tokens of other kinds (the superadmin's) are never household tokens (SEC-F42)
        raise credentials_exception

    household_id = _int_claim(payload, "sub")
    user_id = _int_claim(payload, "uid")
    version = _int_claim(payload, "ver")
    if household_id is None or user_id is None or version is None:
        raise credentials_exception

    user = (db.query(User).options(joinedload(User.household))  # one query: the household is needed on every request
            .filter(User.id == user_id, User.household_id == household_id).first())
    if user is None or user.household is None or not user.is_active or user.token_version != version:
        raise credentials_exception
    now = datetime.now(timezone.utc)
    last = user.last_login_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes
    if last is None or now - last >= LAST_ACCESS_REFRESH:
        user.last_login_at = now
        db.commit()
    return user


def get_current_user(user: User = Depends(get_current_user_allow_pending)) -> User:
    if user.must_change_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Password change required.")
    return user


def require_owner(user: User = Depends(get_current_user)) -> User:
    """The one place that checks the owner role: every user-management route depends on it (S36)."""
    if user.role != ROLE_OWNER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an owner can do this.")
    return user


def get_current_household(user: User = Depends(get_current_user)) -> Household:
    """Single entry point of tenant scoping: every router filters by the id of this household."""
    return user.household
