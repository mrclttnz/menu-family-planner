"""Latest access of a user (S79, GH#186): `users.last_login_at`, read only as a per-household maximum by the
superadmin statistics. It is bookkeeping: a failure to write it must never fail the request or the login."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.models.household import User

logger = logging.getLogger("app.last_access")

# A token lasts days, so the login alone would miss an active user: refreshed at most once per hour and user.
LAST_ACCESS_REFRESH = timedelta(hours=1)


def touch_last_access(db: Session, user_id: int, now: datetime | None = None) -> None:
    """Sets the latest access if it is missing or older than an hour, in one conditional UPDATE: parallel requests
    that all see a stale value write at most once, and `users.updated_at` is left alone (it is not "activity")."""
    now = now or datetime.now(timezone.utc)
    try:
        db.execute(update(User).where(User.id == user_id,
                                      or_(User.last_login_at.is_(None), User.last_login_at < now - LAST_ACCESS_REFRESH))
                   .values(last_login_at=now, updated_at=User.updated_at).execution_options(synchronize_session=False))
        db.commit()
    except Exception:  # noqa: BLE001 - bookkeeping only
        db.rollback()
        logger.warning("could not record the last access of user id=%s", user_id, exc_info=True)
