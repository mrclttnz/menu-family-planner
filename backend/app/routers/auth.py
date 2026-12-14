import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_allow_pending
from app.core import security
from app.core.database import get_db
from app.core.last_access import touch_last_access
from app.core.rate_limit import (
    clear_failed_logins,
    rate_limit_login,
    rate_limit_register,
    reserve_account_login_attempt,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.household import ROLE_OWNER, Household, Member, User
from app.models.invite import InviteCode
from app.schemas.auth import (
    ChangePasswordRequest,
    HouseholdLoginRequest,
    HouseholdRegisterRequest,
    HouseholdResponse,
    MeResponse,
    TokenResponse,
    UserResponse,
)
from app.services.invites import consume_code, ensure_invite_codes_safely
from app.services.seed_defaults import seed_household_statuses

logger = logging.getLogger("app.auth")  # ids only: never emails, passwords, tokens or invite codes

router = APIRouter(prefix="/auth", tags=["Authentication"])

EMAIL_TAKEN = "A user with this email address is already registered."
# One answer for a missing, unknown, expired or used code (S72): nothing tells which of them it was.
INVITE_REFUSED = "A valid invite code is required."


def issue_token(user: User) -> str:
    """Session token of a user: household in `sub`, user and token version as extra claims (S35)."""
    return create_access_token(subject=user.household_id, extra_claims={"uid": user.id, "ver": user.token_version})


def token_response(user: User) -> TokenResponse:
    return TokenResponse(
        access_token=issue_token(user),
        token_type="bearer",
        household=HouseholdResponse.model_validate(user.household),
        user=UserResponse.model_validate(user),
    )


_FIRST_REGISTRATION_LOCK_KEY = 152_002  # PostgreSQL advisory lock, distinct from the invite maintenance one


def _is_first_household(db: Session) -> bool:
    """True when the database has no household yet: that registration needs no invite code. On PostgreSQL the check
    is serialized (SEC-F32, #170): the advisory lock is held until the registration commits or rolls back, so two
    simultaneous first registrations cannot both skip the code, the second one waits, then finds the household."""
    if db.query(Household.id).first() is not None:
        return False
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _FIRST_REGISTRATION_LOCK_KEY})
        return db.query(Household.id).first() is None
    return True  # SQLite is a single writer (development only)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(rate_limit_register)])
def register_household(req: HouseholdRegisterRequest, db: Session = Depends(get_db)):
    # S72 (SEC-F21): the invite code is checked first, before any other lookup and before the bcrypt hash, and
    # consumed in this very transaction. Only the first household of an empty database needs no code.
    code_id = None
    if not _is_first_household(db):
        code_id = consume_code(db, req.invite_code or "")
        if code_id is None:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=INVITE_REFUSED)

    email = req.email.lower().strip()
    # Kept as an explicit 409 by decision (ADR-0002, revised in S72: now only answered to a caller holding a valid
    # code): the response cannot be made generic while register returns a token immediately and there is no
    # email channel; per-IP limit applies.
    if db.query(User).filter(User.email == email).first():
        db.rollback()  # the code was not spent: the registration did not happen
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN)

    # Household, its first owner and the owner's family member profile are created together.
    household = Household(name=req.name.strip())
    db.add(household)
    db.flush()
    if code_id is not None:
        db.execute(update(InviteCode).where(InviteCode.id == code_id).values(used_by_household_id=household.id)
                   .execution_options(synchronize_session=False))
    member = Member(household_id=household.id, name=req.member_name or household.name)
    db.add(member)
    db.flush()
    user = User(household_id=household.id, member_id=member.id, email=email,
                password_hash=hash_password(req.password), role=ROLE_OWNER,
                last_login_at=datetime.now(timezone.utc))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # lost a race on the unique email
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN)
    db.refresh(user)
    # SEC-F36: the code row disappears at expiry; the log keeps which invite created which household (ids only).
    logger.info("household registered: id=%s via=%s", household.id, f"invite:{code_id}" if code_id else "bootstrap")

    # Seed default statuses for this new household
    seed_household_statuses(db, household.id)

    return token_response(user)


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(rate_limit_login)])
def login_user(req: HouseholdLoginRequest, db: Session = Depends(get_db)):
    # Per-account throttle (#35, ADR-0002): counted before any lookup, identical for known and
    # unknown emails; a successful login clears it, so only failures accumulate.
    reserve_account_login_attempt(req.email)
    user = db.query(User).filter(User.email == req.email.lower().strip()).first()
    # Always run one bcrypt verification, even for unknown emails (timing equalization).
    password_ok = verify_password(req.password, user.password_hash if user else security._DUMMY_HASH)
    # A deactivated user gets the same answer as a wrong password.
    if not user or not password_ok or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    clear_failed_logins(req.email)
    touch_last_access(db, user.id)  # never fails the login
    ensure_invite_codes_safely(db)  # S71: lazy batch of invite codes, never fails the login
    return token_response(user)


@router.get("/me", response_model=MeResponse)
def get_current_profile(user: User = Depends(get_current_user_allow_pending)):
    return MeResponse(
        id=user.household.id, name=user.household.name, created_at=user.household.created_at,
        user=UserResponse.model_validate(user),
    )


@router.post("/change-password", response_model=TokenResponse, dependencies=[Depends(rate_limit_login)])
def change_password(req: ChangePasswordRequest, user: User = Depends(get_current_user_allow_pending),
                    db: Session = Depends(get_db)):
    """Change the caller's own password. Older tokens stop working; the response carries a fresh one."""
    # Own per-account bucket (same limit and window as login): a stolen token must not allow guessing the
    # current password, and failures here must not lock the owner out of login (or the other way round).
    throttle_key = f"change-password:{user.email}"
    reserve_account_login_attempt(throttle_key)
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    if req.new_password == req.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The new password must differ from the current one.")
    clear_failed_logins(throttle_key)
    user.password_hash = hash_password(req.new_password)
    user.must_change_password = False
    # Atomic in SQL: two concurrent changes cannot both read the same version and leave two valid tokens.
    user.token_version = User.token_version + 1
    db.commit()
    db.refresh(user)
    return token_response(user)
