"""Superadmin API (S78 authentication, S79 statistics, GH#186).

Every route here depends on `get_current_admin` except the login. Nothing under `/admin` uses
`get_current_household`: a superadmin has no household."""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core import security
from app.core.admin_auth import (
    get_current_admin,
    issue_admin_token,
    normalize_admin_email,
)
from app.core.database import get_db
from app.core.rate_limit import (
    clear_admin_failed_logins,
    client_ip,
    rate_limit_admin_api,
    rate_limit_admin_login,
    reserve_admin_login_attempt,
)
from app.core.security import verify_password
from app.models.admin import AdminUser
from app.schemas.admin import AdminLoginRequest, AdminResponse, AdminTokenResponse
from app.schemas.admin_stats import HouseholdsPage, OverviewStats
from app.services import admin_stats

logger = logging.getLogger("app.admin")  # ids only: never emails, passwords or tokens

MAX_PAGE = 1_000_000  # an offset beyond this overflows the database integer (SEC-F39)

router = APIRouter(prefix="/admin", tags=["Superadmin"])


@router.post("/auth/login", response_model=AdminTokenResponse, dependencies=[Depends(rate_limit_admin_login)])
def admin_login(req: AdminLoginRequest, request: Request, db: Session = Depends(get_db)):
    email = normalize_admin_email(req.email)
    ip = client_ip(request)
    reserve_admin_login_attempt(email, ip)  # counted before any lookup, identical for unknown emails
    admin = db.query(AdminUser).filter(AdminUser.email == email).first()
    # One bcrypt verification even for an unknown email (timing equalization), as in the household login.
    password_ok = verify_password(req.password, admin.password_hash if admin else security._DUMMY_HASH)
    if not admin or not password_ok or not admin.is_active:
        logger.warning("admin login failed: known_account=%s", admin is not None)  # an unknown email is not logged
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.",
                            headers={"WWW-Authenticate": "Bearer"})
    clear_admin_failed_logins(email, ip)
    admin.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(admin)
    logger.info("admin login ok: id=%s", admin.id)
    return AdminTokenResponse(access_token=issue_admin_token(admin), admin=AdminResponse.model_validate(admin))


@router.get("/auth/me", response_model=AdminResponse)
def admin_me(admin: AdminUser = Depends(get_current_admin)):
    return AdminResponse.model_validate(admin)


@router.get("/overview", response_model=OverviewStats, dependencies=[Depends(rate_limit_admin_api)])
def admin_overview(_: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    return admin_stats.overview(db)


@router.get("/households", response_model=HouseholdsPage, dependencies=[Depends(rate_limit_admin_api)])
def admin_households(page: int = Query(1, ge=1, le=MAX_PAGE), page_size: int = Query(25, ge=1, le=admin_stats.MAX_PAGE_SIZE),
                     _: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)):
    return admin_stats.households_page(db, page, page_size)
