"""Per-household quotas (GH#169, follow-up of SEC-F21): what one household can store.

Registration needs an invite code since S72, but a registered household could still fill the database with members,
dishes and tags. The limits are settings (`MAX_USERS_PER_HOUSEHOLD`, `MAX_MEMBERS_PER_HOUSEHOLD`,
`MAX_DISHES_PER_HOUSEHOLD`, `MAX_TAGS_PER_HOUSEHOLD`, defaults 50, 50, 5000 and 500, each >= 1) read at every check, so
a change needs only a restart. The users limit is applied in `POST /users` (S36, SEC-F27). The check is a count before the
insert, so two simultaneous requests can overshoot by a few rows: the aim is a bound, not an exact cap.
"""
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings

MEMBER_LIMIT = "This household reached the maximum number of members."
DISH_LIMIT = "This household reached the maximum number of dishes."
USER_LIMIT = "This household reached the maximum number of users."
TAG_LIMIT = "This household reached the maximum number of tags."


def dish_limit_import_message() -> str:
    """Import rows are reported in Italian like every other import message."""
    return f"La famiglia ha raggiunto il numero massimo di piatti ({settings.MAX_DISHES_PER_HOUSEHOLD}): riga non importata."


def tag_limit_import_message() -> str:
    return f"La famiglia raggiungerebbe il numero massimo di tag ({settings.MAX_TAGS_PER_HOUSEHOLD}): riga non importata."


def count_rows(db: Session, model, household_id: int) -> int:
    return db.query(func.count(model.id)).filter(model.household_id == household_id).scalar()


def ensure_count_below(count: int, limit: int, message: str) -> None:
    """409 when `count` has already reached `limit` (for callers that count once and then add several rows)."""
    if count >= limit:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def ensure_below(db: Session, model, household_id: int, limit: int, message: str) -> None:
    """409 when the household already has `limit` rows of `model` (anything with a `household_id` column)."""
    ensure_count_below(count_rows(db, model, household_id), limit, message)
