"""Superadmin API (S78, GH#186). Only authentication so far; the statistics routes come in S79.

Every route here depends on `get_current_admin` except the login. Nothing under `/admin` uses
`get_current_household`: a superadmin has no household."""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core import security
from app.core.admin_auth import (
    ADMIN_ACCOUNT_THROTTLE_PREFIX,
    get_current_admin,
    issue_admin_token,
    normalize_admin_email,
)
from app.core.database import get_db
from app.core.rate_limit import clear_failed_logins, rate_limit_admin_login, reserve_account_login_attempt
from app.core.security import verify_password
from app.models.admin import AdminUser
from app.schemas.admin import AdminLoginRequest, AdminResponse, AdminTokenResponse

logger = logging.getLogger("app.admin")  # ids only: never emails, passwords or tokens

router = APIRouter(prefix="/admin", tags=["Superadmin"])


@router.post("/auth/login", response_model=AdminTokenResponse, dependencies=[Depends(rate_limit_admin_login)])
def admin_login(req: AdminLoginRequest, db: Session = Depends(get_db)):
    email = normalize_admin_email(req.email)
    throttle_key = ADMIN_ACCOUNT_THROTTLE_PREFIX + email
    reserve_account_login_attempt(throttle_key)  # counted before any lookup, identical for unknown emails
    admin = db.query(AdminUser).filter(AdminUser.email == email).first()
    # One bcrypt verification even for an unknown email (timing equalization), as in the household login.
    password_ok = verify_password(req.password, admin.password_hash if admin else security._DUMMY_HASH)
    if not admin or not password_ok or not admin.is_active:
        logger.warning("admin login failed: known_account=%s", admin is not None)  # an unknown email is not logged
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.",
                            headers={"WWW-Authenticate": "Bearer"})
    clear_failed_logins(throttle_key)
    admin.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(admin)
    logger.info("admin login ok: id=%s", admin.id)
    return AdminTokenResponse(access_token=issue_admin_token(admin), admin=AdminResponse.model_validate(admin))


@router.get("/auth/me", response_model=AdminResponse)
def admin_me(admin: AdminUser = Depends(get_current_admin)):
    return AdminResponse.model_validate(admin)
