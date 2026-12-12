"""User management of a household (S36, GH#5). Every route is owner only (`require_owner`) and scoped by household."""
import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_owner
from app.core.config import settings
from app.core.database import get_db
from app.core.quotas import MEMBER_LIMIT, ensure_below
from app.core.rate_limit import rate_limit_user_admin
from app.core.security import hash_password
from app.models.household import ROLE_OWNER, Household, Member, User
from app.schemas.users import (
    MemberRef,
    ResetPasswordRequest,
    UserCreate,
    UserListItem,
    UserUpdate,
    UserUpdateResponse,
)
from app.schemas.validators import LIKE_ESCAPE, escape_like

router = APIRouter(prefix="/users", tags=["Users"])
logger = logging.getLogger("app.users")  # ids only: never emails, passwords or tokens

EMAIL_TAKEN = "A user with this email address is already registered."
MAX_USERS_PER_HOUSEHOLD = 50  # SEC-F27: bounds what one household can store; the other quotas are in app/core/quotas.py (#169)
LAST_OWNER = "A household needs at least one active owner."
CONCURRENT = "The change conflicts with another one made at the same time. Reload and try again."


def _item(user: User) -> dict:
    return {
        "id": user.id, "email": user.email, "role": user.role, "is_active": user.is_active,
        "must_change_password": user.must_change_password, "member_id": user.member_id,
        "member_name": user.member.name, "created_at": user.created_at,
    }


def _lock_household(db: Session, owner: User) -> None:
    """Serializes the changes of one household's users (PostgreSQL row lock; SQLite is single-writer), so two
    owners cannot demote or deactivate each other at the same time and leave no active owner. The caller is
    re-read after the lock: an owner demoted or deactivated while this request waited does nothing more."""
    db.query(Household).filter(Household.id == owner.household_id).with_for_update().one()
    db.refresh(owner)
    if owner.role != ROLE_OWNER or not owner.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an owner can do this.")


def _target(db: Session, owner: User, user_id: int) -> User:
    user = (db.query(User).options(joinedload(User.member))
            .filter(User.id == user_id, User.household_id == owner.household_id).first())
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


def _household_member(db: Session, owner: User, member_id: int) -> Member:
    member = db.query(Member).filter(Member.id == member_id, Member.household_id == owner.household_id).first()
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    return member


def _active_owners(db: Session, household_id: int) -> int:
    return db.query(User).filter(User.household_id == household_id, User.role == ROLE_OWNER,
                                 User.is_active.is_(True)).count()


def _is_last_active_owner(db: Session, user: User) -> bool:
    return user.role == ROLE_OWNER and user.is_active and _active_owners(db, user.household_id) <= 1


@router.get("", response_model=List[UserListItem])
def list_users(owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    users = (db.query(User).options(joinedload(User.member))
             .filter(User.household_id == owner.household_id).order_by(User.id.asc()).all())
    return [_item(u) for u in users]


@router.post("", response_model=UserListItem, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(rate_limit_user_admin)])
def create_user(req: UserCreate, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    _lock_household(db, owner)
    email = req.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN)
    if db.query(User).filter(User.household_id == owner.household_id).count() >= MAX_USERS_PER_HOUSEHOLD:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This household reached the maximum number of users.")

    if req.member_id is not None:
        member = _household_member(db, owner, req.member_id)
        if member.user is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This member already has a user.")
    else:
        if db.query(Member).filter(Member.household_id == owner.household_id,
                                   Member.name.ilike(escape_like(req.new_member_name), escape=LIKE_ESCAPE)).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="A member with this name already exists in your household.")
        ensure_below(db, Member, owner.household_id, settings.MAX_MEMBERS_PER_HOUSEHOLD, MEMBER_LIMIT)
        member = Member(household_id=owner.household_id, name=req.new_member_name, is_child=req.new_member_is_child)
        db.add(member)
        db.flush()

    user = User(household_id=owner.household_id, member_id=member.id, email=email,
                password_hash=hash_password(req.password), role=req.role, must_change_password=True)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # lost a race on the unique email, the Member link or the Member name
        taken = db.query(User).filter(User.email == email).first() is not None
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN if taken else CONCURRENT)
    db.refresh(user)
    logger.info("user created: id=%s household=%s by=%s role=%s", user.id, user.household_id, owner.id, user.role)
    return _item(user)


@router.patch("/{user_id}", response_model=UserUpdateResponse)
def update_user(user_id: int, req: UserUpdate, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    _lock_household(db, owner)
    user = _target(db, owner, user_id)

    if req.role is not None and req.role != user.role:
        if req.role != ROLE_OWNER and _is_last_active_owner(db, user):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=LAST_OWNER)
        user.role = req.role

    if req.is_active is not None and req.is_active != user.is_active:
        if not req.is_active:
            if user.id == owner.id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                    detail="You cannot deactivate your own account.")
            if _is_last_active_owner(db, user):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=LAST_OWNER)
            # Deactivation ends every session of the user for good: reactivating them must not revive a token.
            user.token_version = User.token_version + 1
        user.is_active = req.is_active

    freed = None
    if req.member_id is not None and req.member_id != user.member_id:
        member = _household_member(db, owner, req.member_id)
        if member.user is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This member already has a user.")
        if user.member.is_temporary:
            freed = MemberRef(id=user.member.id, name=user.member.name)
        user.member_id = member.id

    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # lost a race on the Member link
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CONCURRENT)
    db.expire(user)
    user = _target(db, owner, user_id)
    logger.info("user updated: id=%s household=%s by=%s", user.id, user.household_id, owner.id)
    return UserUpdateResponse(**_item(user), freed_temporary_member=freed)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(rate_limit_user_admin)])
def reset_password(user_id: int, req: ResetPasswordRequest, owner: User = Depends(require_owner),
                   db: Session = Depends(get_db)):
    """Sets a temporary password: the user must change it at the next login and every older token stops working."""
    user = _target(db, owner, user_id)
    if user.id == owner.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Use the change password option for your own account.")
    user.password_hash = hash_password(req.password)
    user.must_change_password = True
    user.token_version = User.token_version + 1  # atomic in SQL, as in change-password
    db.commit()
    logger.info("user password reset: id=%s household=%s by=%s", user.id, user.household_id, owner.id)
    return None


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, owner: User = Depends(require_owner), db: Session = Depends(get_db)):
    """Removes the login; the family member stays (and can be linked to another user)."""
    _lock_household(db, owner)
    user = _target(db, owner, user_id)
    if user.id == owner.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account.")
    if _is_last_active_owner(db, user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=LAST_OWNER)
    db.delete(user)
    db.commit()
    logger.info("user deleted: id=%s household=%s by=%s", user_id, owner.household_id, owner.id)
    return None
