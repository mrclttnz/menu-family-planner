"""Invite codes (S71, GH#152, SEC-F21): generation, cleanup and reading. Registration uses them from S72.

Rules (decided with the user, 2026-12-12): a batch of 20 single-use codes is created when no code was created
in the last 10 days; every code is valid for 20 days and is deleted once expired, used or not (so up to 40
codes can be valid together). There is no scheduler: `ensure_invite_codes` is called at startup, after a
successful login and by the CLI, and does nothing (one cheap read) when nothing is due.

Codes are 16 characters from a 32 symbol alphabet (80 bits) drawn with `secrets`. They are stored in
plaintext on purpose and must never be logged: log counts only.
"""
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, exists, select, text, update
from sqlalchemy.orm import Session

from app.models.invite import InviteCode

logger = logging.getLogger("app.invites")

BATCH_SIZE = 20
BATCH_INTERVAL = timedelta(days=10)
VALIDITY = timedelta(days=20)
CODE_LENGTH = 16
# No 0/O/1/I: codes are read aloud and typed by hand.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_ADVISORY_LOCK_KEY = 152_001  # PostgreSQL advisory lock shared by every process running the maintenance
RETRY_AFTER_FAILURE_SECONDS = 600  # SEC-F35: after a failed maintenance, the next attempt waits this long
_retry_not_before: Optional[float] = None  # time.monotonic() value, per process; deliberately unlocked: a race at the window edge costs one extra attempt
_process_lock = threading.Lock()  # SQLite (single process, dev only) and a cheap guard on PostgreSQL

STATE_AVAILABLE, STATE_USED, STATE_EXPIRED = "available", "used", "expired"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """SQLite hands datetimes back naive: every stored value is UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(raw: str) -> str:
    """What a person typed (spaces, dashes, lower case) -> the stored form."""
    return "".join(ch for ch in raw.upper() if ch in ALPHABET)


def format_code(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def generate_batch(db: Session, count: int = BATCH_SIZE, now: Optional[datetime] = None) -> list[InviteCode]:
    """Adds `count` codes (not committed) and returns them."""
    now = now or utcnow()
    seen: set[str] = set()
    while len(seen) < count:
        seen.add(new_code())
    rows = [InviteCode(code=code, created_at=now, expires_at=now + VALIDITY) for code in seen]
    db.add_all(rows)
    return rows


def purge_expired(db: Session, now: Optional[datetime] = None) -> int:
    """Deletes every code past its expiry, used or not (not committed). Returns how many."""
    return db.execute(delete(InviteCode).where(InviteCode.expires_at <= (now or utcnow()))).rowcount or 0


def ensure_invite_codes(db: Session, now: Optional[datetime] = None) -> tuple[int, int]:
    """Purges the expired codes and creates a batch when none was created in the last 10 days.
    Idempotent and safe under concurrency. Returns (created, purged)."""
    now = now or utcnow()
    purge_due = db.scalar(select(exists().where(InviteCode.expires_at <= now)))
    batch_due = not db.scalar(select(exists().where(InviteCode.created_at > now - BATCH_INTERVAL)))
    if not purge_due and not batch_due:
        return 0, 0
    with _process_lock:
        if db.get_bind().dialect.name == "postgresql":
            # Held until commit: a second process waits here, then re-reads and finds the batch already there.
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY})
        purged = purge_expired(db, now)
        created = 0
        if not db.scalar(select(exists().where(InviteCode.created_at > now - BATCH_INTERVAL))):
            created = len(generate_batch(db, BATCH_SIZE, now))
        db.commit()
    if created or purged:
        logger.info("invite codes: created=%s purged=%s", created, purged)  # counts only, never the codes
    return created, purged


def ensure_invite_codes_safely(db: Session) -> None:
    """For callers that must not fail because of the maintenance (login, startup). After a failure it does nothing
    for 10 minutes (SEC-F35): a persistent error (read-only database, permissions) costs one attempt and one stack
    trace per window, not one per login."""
    global _retry_not_before
    if _retry_not_before is not None and time.monotonic() < _retry_not_before:
        return
    try:
        ensure_invite_codes(db)
        _retry_not_before = None
    except Exception:  # noqa: BLE001 - a login must never fail because of the invite codes
        db.rollback()
        _retry_not_before = time.monotonic() + RETRY_AFTER_FAILURE_SECONDS
        logger.exception("invite code maintenance failed, next attempt in %s s", RETRY_AFTER_FAILURE_SECONDS)


def consume_code(db: Session, raw: str, now: Optional[datetime] = None) -> Optional[int]:
    """Marks a code used and returns its id, or None when it is unknown, expired or already used (S72).

    One conditional UPDATE, not a read followed by a write: of two requests racing on the same code exactly one
    updates the row (on PostgreSQL the second waits for the first transaction, then re-evaluates `used_at IS NULL`
    and updates nothing). Not committed: the caller commits it together with the registration, or rolls back and
    the code stays usable."""
    now = now or utcnow()
    code = normalize_code(raw)
    if not code:
        return None
    result = db.execute(
        update(InviteCode)
        .where(InviteCode.code == code, InviteCode.used_at.is_(None), InviteCode.expires_at > now)
        .values(used_at=now)
        .execution_options(synchronize_session=False))  # SQLite hands naive datetimes: no Python-side evaluation
    if result.rowcount != 1:
        return None
    return db.scalar(select(InviteCode.id).where(InviteCode.code == code))


def state_of(code: InviteCode, now: Optional[datetime] = None) -> str:
    if code.used_at is not None:
        return STATE_USED
    return STATE_EXPIRED if as_utc(code.expires_at) <= (now or utcnow()) else STATE_AVAILABLE


def list_codes(db: Session) -> list[InviteCode]:
    return list(db.scalars(select(InviteCode).order_by(InviteCode.expires_at.asc(), InviteCode.id.asc())))
