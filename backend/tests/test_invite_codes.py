"""S71 (GH#152, SEC-F21): invite codes table, lazy generation and purge, login hook, CLI."""
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from dialects import ON_BOTH_DIALECTS
from sqlalchemy import func, select

from app.core import invites as cli
from app.models.invite import InviteCode
from app.services import invites

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)


def _count(db) -> int:
    return db.scalar(select(func.count()).select_from(InviteCode))


@pytest.fixture(autouse=True)
def _empty_table(db_session):
    # The login hook of other fixtures may have created a batch: every test here starts from nothing.
    db_session.query(InviteCode).delete()
    db_session.commit()


@ON_BOTH_DIALECTS
def test_first_call_creates_a_batch_of_20_valid_for_20_days(db_session):
    assert invites.ensure_invite_codes(db_session, T0) == (20, 0)
    rows = invites.list_codes(db_session)
    assert len(rows) == 20 and len({r.code for r in rows}) == 20
    for row in rows:
        assert len(row.code) == 16 and set(row.code) <= set(invites.ALPHABET)
        assert invites.as_utc(row.created_at) == T0
        assert invites.as_utc(row.expires_at) == T0 + timedelta(days=20)
        assert invites.state_of(row, T0) == invites.STATE_AVAILABLE


def test_nothing_is_created_again_before_10_days(db_session):
    invites.ensure_invite_codes(db_session, T0)
    assert invites.ensure_invite_codes(db_session, T0) == (0, 0)
    assert invites.ensure_invite_codes(db_session, T0 + timedelta(days=9, hours=23)) == (0, 0)
    assert _count(db_session) == 20


def test_a_second_batch_after_10_days_overlaps_the_first(db_session):
    invites.ensure_invite_codes(db_session, T0)
    assert invites.ensure_invite_codes(db_session, T0 + timedelta(days=10)) == (20, 0)
    now = T0 + timedelta(days=10)
    assert _count(db_session) == 40
    assert sum(invites.state_of(r, now) == invites.STATE_AVAILABLE for r in invites.list_codes(db_session)) == 40


def test_codes_are_deleted_20_days_after_creation_used_or_not(db_session):
    invites.ensure_invite_codes(db_session, T0)
    first = invites.list_codes(db_session)
    first_codes = {r.code for r in first}
    first[0].used_at = T0 + timedelta(days=1)
    db_session.commit()
    invites.ensure_invite_codes(db_session, T0 + timedelta(days=10))

    just_before = T0 + timedelta(days=20) - timedelta(seconds=1)
    assert invites.ensure_invite_codes(db_session, just_before) == (0, 0)  # used code kept until its expiry
    assert _count(db_session) == 40

    created, purged = invites.ensure_invite_codes(db_session, T0 + timedelta(days=20))
    assert purged == 20 and created == 20  # the first batch is gone, a third one was due
    remaining = {r.code for r in invites.list_codes(db_session)}
    assert not remaining & first_codes


def test_state_of_reports_used_expired_available(db_session):
    invites.generate_batch(db_session, 3, T0)
    db_session.commit()
    a, b, c = invites.list_codes(db_session)
    b.used_at = T0
    db_session.commit()
    now = T0 + timedelta(days=21)
    assert invites.state_of(a, now) == invites.STATE_EXPIRED
    assert invites.state_of(b, now) == invites.STATE_USED
    assert invites.state_of(c, T0 + timedelta(days=1)) == invites.STATE_AVAILABLE


def test_normalize_and_format():
    assert invites.normalize_code(" abcd-efgh 2345-jklm ") == "ABCDEFGH2345JKLM"
    assert invites.format_code("ABCDEFGH2345JKLM") == "ABCD-EFGH-2345-JKLM"


def test_codes_are_not_logged(db_session, caplog):
    with caplog.at_level(logging.DEBUG):
        invites.ensure_invite_codes(db_session, T0)
    assert "created=20" in caplog.text
    for row in invites.list_codes(db_session):
        assert row.code not in caplog.text


def _session_of(client):
    from app.core.database import get_db
    return next(client.app.dependency_overrides[get_db]())


def test_a_successful_login_creates_the_batch(client, auth_headers):
    db = _session_of(client)
    db.query(InviteCode).delete()
    db.commit()
    assert client.post("/api/v1/auth/login", json={"email": "rossi@example.com", "password": "Password123!"}).status_code == 200
    assert _count(_session_of(client)) == 20


def test_a_failed_login_does_not_create_codes(client, auth_headers):
    db = _session_of(client)
    db.query(InviteCode).delete()
    db.commit()
    assert client.post("/api/v1/auth/login", json={"email": "rossi@example.com", "password": "wrong-Pass-1"}).status_code == 401
    assert _count(db) == 0


def test_a_failure_of_the_maintenance_never_fails_the_login(client, auth_headers, monkeypatch, caplog):
    def boom(db, now=None):
        raise RuntimeError("database says no")
    monkeypatch.setattr(invites, "ensure_invite_codes", boom)
    res = client.post("/api/v1/auth/login", json={"email": "rossi@example.com", "password": "Password123!"})
    assert res.status_code == 200 and res.json()["access_token"]
    assert "invite code maintenance failed" in caplog.text


def test_the_codes_are_not_in_any_api_response(client, auth_headers):
    db = _session_of(client)
    invites.ensure_invite_codes(db)
    codes = {r.code for r in invites.list_codes(db)}
    for path in ("/api/v1/auth/me", "/api/v1/users", "/api/v1/members"):
        body = client.get(path, headers=auth_headers).text
        assert not any(c in body for c in codes)


def test_startup_creates_the_first_batch():
    from fastapi.testclient import TestClient

    from app.core.database import SessionLocal
    from app.main import app
    with SessionLocal() as db:
        db.query(InviteCode).delete()
        db.commit()
    with TestClient(app):
        pass
    with SessionLocal() as db:
        assert _count(db) == 20
        db.query(InviteCode).delete()
        db.commit()


def test_cli_list_shows_code_state_and_expiry(db_session, monkeypatch, capsys):
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    assert cli.main(["list"]) == 0  # runs the lazy maintenance first: the table was empty
    out = capsys.readouterr().out
    rows = invites.list_codes(db_session)
    assert len(rows) == 20
    assert "CODE" in out and "available" in out
    assert invites.format_code(rows[0].code) in out


def test_cli_list_with_no_codes_left_says_so(db_session, monkeypatch, capsys):
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(invites, "ensure_invite_codes", lambda db, now=None: (0, 0))
    cli.main(["list"])
    assert "No invite codes." in capsys.readouterr().out


def test_cli_generate_prints_and_stores_the_new_codes(db_session, monkeypatch, capsys):
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    assert cli.main(["generate", "--count", "3"]) == 0
    out = capsys.readouterr().out
    stored = invites.list_codes(db_session)
    assert len(stored) == 3 and all(invites.format_code(r.code) in out for r in stored)


@pytest.mark.parametrize("count", ["0", "101", "-1"])
def test_cli_generate_rejects_a_count_out_of_range(db_session, monkeypatch, count):
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    with pytest.raises(SystemExit):
        cli.main(["generate", "--count", count])
    assert _count(db_session) == 0


# --- SEC-F35 (#171): a persistent failure costs one attempt and one stack trace per window ------------------

def test_after_a_failure_the_maintenance_waits_before_trying_again(db_session, monkeypatch, caplog):
    attempts = []

    def boom(db, now=None):
        attempts.append(1)
        raise RuntimeError("read-only database")
    monkeypatch.setattr(invites, "ensure_invite_codes", boom)
    clock = [1000.0]
    monkeypatch.setattr(invites, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    with caplog.at_level(logging.ERROR, logger="app.invites"):
        for _ in range(5):  # five logins in a row
            invites.ensure_invite_codes_safely(db_session)
    assert len(attempts) == 1
    assert caplog.text.count("Traceback") == 1 and "next attempt in 600 s" in caplog.text

    clock[0] += invites.RETRY_AFTER_FAILURE_SECONDS - 1
    invites.ensure_invite_codes_safely(db_session)
    assert len(attempts) == 1  # still inside the window

    clock[0] += 1
    invites.ensure_invite_codes_safely(db_session)
    assert len(attempts) == 2  # the window passed: one more attempt


def test_a_success_clears_the_backoff(db_session, monkeypatch):
    calls = {"n": 0}
    real = invites.ensure_invite_codes

    def flaky(db, now=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("once")
        return real(db, now)
    monkeypatch.setattr(invites, "ensure_invite_codes", flaky)
    clock = [1000.0]
    monkeypatch.setattr(invites, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    invites.ensure_invite_codes_safely(db_session)  # fails, backoff starts
    clock[0] += invites.RETRY_AFTER_FAILURE_SECONDS
    invites.ensure_invite_codes_safely(db_session)  # succeeds
    assert invites._retry_not_before is None
    invites.ensure_invite_codes_safely(db_session)  # runs again at once
    assert calls["n"] == 3


def test_the_login_still_succeeds_while_the_maintenance_is_backing_off(client, auth_headers, monkeypatch):
    monkeypatch.setattr(invites, "ensure_invite_codes", lambda db, now=None: (_ for _ in ()).throw(RuntimeError("x")))
    for _ in range(3):
        res = client.post("/api/v1/auth/login", json={"email": "rossi@example.com", "password": "Password123!"})
        assert res.status_code == 200
