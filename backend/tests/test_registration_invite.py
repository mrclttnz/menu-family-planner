"""S72 (GH#152, SEC-F21): registration needs a single-use invite code, except for the first household of an empty
database. The auto-invite shim of conftest.py is off here (`own_invite_codes`): every body is exactly what is sent."""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models.household import Household, Member, User
from app.models.invite import InviteCode
from app.routers import auth as auth_router
from app.services import invites

pytestmark = pytest.mark.own_invite_codes
REGISTER = "/api/v1/auth/register"
REFUSED = {"detail": "A valid invite code is required."}


def _body(email="nuova@example.com", **extra):
    return {"name": "Famiglia Nuova", "email": email, "password": "Password123!", **extra}


def _make_code(db, *, age_days=0, used=False, code=None):
    now = datetime.now(timezone.utc) - timedelta(days=age_days)
    row = InviteCode(code=code or invites.new_code(), created_at=now, expires_at=now + invites.VALIDITY,
                     used_at=now if used else None)
    db.add(row)
    db.commit()
    return row.code


def _counts(db):
    return tuple(db.scalar(select(func.count()).select_from(m)) for m in (Household, User, Member))


@pytest.fixture
def first_household(client):
    """The one household of an empty database (no code needed)."""
    res = client.post(REGISTER, json=_body("prima@example.com"))
    assert res.status_code == 201
    return res


def test_the_first_household_of_an_empty_database_needs_no_code(client, db_session):
    assert _counts(db_session) == (0, 0, 0)
    assert client.post(REGISTER, json=_body()).status_code == 201


def test_an_unneeded_code_on_an_empty_database_is_not_consumed(client, db_session):
    code = _make_code(db_session)
    assert client.post(REGISTER, json=_body(invite_code=code)).status_code == 201
    assert db_session.scalar(select(InviteCode.used_at).where(InviteCode.code == code)) is None


def test_the_second_household_needs_a_code(client, db_session, first_household):
    before = _counts(db_session)
    res = client.post(REGISTER, json=_body("seconda@example.com"))
    assert res.status_code == 403 and res.json() == REFUSED
    assert _counts(db_session) == before


@pytest.mark.parametrize("kind", ["missing", "empty", "blank", "malformed", "unknown", "expired", "used"])
def test_a_refused_code_gives_the_same_answer_and_creates_nothing(client, db_session, first_household, kind):
    sent = {
        "missing": {},
        "empty": {"invite_code": ""},
        "blank": {"invite_code": "   "},
        "malformed": {"invite_code": "not a code!"},
        "unknown": {"invite_code": invites.new_code()},
        "expired": {"invite_code": _make_code(db_session, age_days=21)},
        "used": {"invite_code": _make_code(db_session, used=True)},
    }[kind]
    before = _counts(db_session)
    res = client.post(REGISTER, json=_body("seconda@example.com", **sent))
    assert res.status_code == 403 and res.json() == REFUSED
    assert _counts(db_session) == before


def test_a_valid_code_registers_once_and_records_the_household(client, db_session, first_household):
    code = _make_code(db_session)
    res = client.post(REGISTER, json=_body("seconda@example.com", invite_code=code))
    assert res.status_code == 201
    row = db_session.scalar(select(InviteCode).where(InviteCode.code == code))
    household_id = db_session.scalar(select(User.household_id).where(User.email == "seconda@example.com"))
    assert row.used_at is not None and row.used_by_household_id == household_id

    again = client.post(REGISTER, json=_body("terza@example.com", invite_code=code))
    assert again.status_code == 403 and again.json() == REFUSED
    assert db_session.scalar(select(User.id).where(User.email == "terza@example.com")) is None


def test_the_code_is_accepted_as_typed_by_a_person(client, db_session, first_household):
    _make_code(db_session, code="ABCDEFGH23456789")
    res = client.post(REGISTER, json=_body("seconda@example.com", invite_code=" abcd-efgh 2345-6789 "))
    assert res.status_code == 201


def test_a_registration_that_fails_does_not_spend_the_code(client, db_session, first_household):
    code = _make_code(db_session)
    taken = client.post(REGISTER, json=_body("prima@example.com", invite_code=code))
    assert taken.status_code == 409
    weak = client.post(REGISTER, json=_body("seconda@example.com", password="short", invite_code=code))
    assert weak.status_code == 422
    assert db_session.scalar(select(InviteCode.used_at).where(InviteCode.code == code)) is None
    assert client.post(REGISTER, json=_body("seconda@example.com", invite_code=code)).status_code == 201


def test_the_409_is_only_answered_to_a_caller_with_a_valid_code(client, db_session, first_household):
    res = client.post(REGISTER, json=_body("prima@example.com", invite_code=invites.new_code()))
    assert res.status_code == 403 and res.json() == REFUSED  # no hint that the email has an account


def test_no_password_hash_is_computed_for_a_refused_code(client, db_session, first_household, monkeypatch):
    def forbidden(_):
        raise AssertionError("bcrypt ran before the invite code was verified")
    monkeypatch.setattr(auth_router, "hash_password", forbidden)
    assert client.post(REGISTER, json=_body("seconda@example.com")).status_code == 403


def test_an_unknown_field_is_still_refused(client, first_household):
    assert client.post(REGISTER, json=_body("seconda@example.com", role="owner")).status_code == 422


def test_the_ip_rate_limit_still_applies(client, first_household):
    codes = [client.post(REGISTER, json=_body(f"x{n}@example.com")).status_code for n in range(12)]
    assert 429 in codes


def test_the_code_never_appears_in_logs_or_error_bodies(client, db_session, first_household, caplog):
    code = _make_code(db_session)
    with caplog.at_level(logging.DEBUG):
        taken = client.post(REGISTER, json=_body("prima@example.com", invite_code=code))
        ok = client.post(REGISTER, json=_body("seconda@example.com", invite_code=code))
        refused = client.post(REGISTER, json=_body("terza@example.com", invite_code=code))
    for res in (taken, ok, refused):
        assert code not in res.text
    assert code not in caplog.text


def test_a_code_is_refused_at_the_very_instant_it_expires(db_session):
    """Boundary: `expires_at > now` (not `>=`) in the conditional UPDATE."""
    now = datetime.now(timezone.utc)
    row = InviteCode(code=invites.new_code(), created_at=now - invites.VALIDITY, expires_at=now)
    db_session.add(row)
    db_session.commit()
    assert invites.consume_code(db_session, row.code, now) is None
    assert invites.consume_code(db_session, row.code, now - timedelta(seconds=1)) == row.id


def test_a_lost_race_on_the_email_leaves_the_code_usable(client, db_session, first_household, monkeypatch):
    """The unique email constraint fires at commit (two registrations of one email): 409, code not spent."""
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    code = _make_code(db_session)
    real_commit = Session.commit
    calls = {"n": 0}

    def commit(self):
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("INSERT", {}, Exception("duplicate email"))
        return real_commit(self)

    monkeypatch.setattr(Session, "commit", commit)
    res = client.post(REGISTER, json=_body("seconda@example.com", invite_code=code))
    assert res.status_code == 409
    monkeypatch.undo()
    assert db_session.scalar(select(InviteCode.used_at).where(InviteCode.code == code)) is None
    assert client.post(REGISTER, json=_body("seconda@example.com", invite_code=code)).status_code == 201


def test_the_registration_log_has_ids_and_never_the_code(client, db_session, first_household, caplog):
    code = _make_code(db_session)
    with caplog.at_level(logging.INFO, logger="app.auth"):
        client.post(REGISTER, json=_body("seconda@example.com", invite_code=code))
    assert "household registered" in caplog.text and "via=invite:" in caplog.text
    assert code not in caplog.text
