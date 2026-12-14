"""Superadmin authentication (S78, GH#186).

An admin token is a different kind of token from a household one: `typ="admin"`, `sub` is the admin id (not a
household id), and it carries `ver` but no `uid`. Household routes require `uid` and look the user up in `users`,
so an admin token gets 401 there; the admin dependency below requires `typ="admin"`, which no household token
carries, so the reverse also holds. Admin tokens are short-lived (30 minutes)."""
from datetime import timedelta
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, decode_access_token
from app.models.admin import AdminUser

ADMIN_TOKEN_TYPE = "admin"
ADMIN_TOKEN_MINUTES = 30
ADMIN_ACCOUNT_THROTTLE_PREFIX = "admin-login:"  # own bucket: never shares failures with the household login
MIN_ADMIN_PASSWORD_LENGTH = 12

_bearer = HTTPBearer(auto_error=False)


def normalize_admin_email(email: str) -> str:
    return email.lower().strip()


def issue_admin_token(admin: AdminUser) -> str:
    return create_access_token(
        subject=admin.id, expires_delta=timedelta(minutes=ADMIN_TOKEN_MINUTES),
        extra_claims={"typ": ADMIN_TOKEN_TYPE, "ver": admin.token_version},
    )


def _int(value) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(_bearer),
                      db: Session = Depends(get_db)) -> AdminUser:
    """The superadmin behind the bearer token, reloaded on every request (a deactivated admin or an older token
    after a password reset is refused at once)."""
    refused = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Could not validate admin credentials",
                            headers={"WWW-Authenticate": "Bearer"})
    if not credentials or not credentials.credentials:
        raise refused
    payload = decode_access_token(credentials.credentials)
    if payload is None or payload.get("typ") != ADMIN_TOKEN_TYPE:
        raise refused
    admin_id, version = _int(payload.get("sub")), _int(payload.get("ver"))
    if admin_id is None or version is None:
        raise refused
    admin = db.query(AdminUser).filter(AdminUser.id == admin_id).first()
    if admin is None or not admin.is_active or admin.token_version != version:
        raise refused
    return admin
