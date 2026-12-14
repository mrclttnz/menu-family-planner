"""S78 (GH#186): superadmin identity. Separate table and token kind, CLI-only creation, login throttling."""
import io
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import superadmin as cli
from app.core.admin_auth import ADMIN_TOKEN_MINUTES, issue_admin_token
from app.core.config import settings
from app.core.security import hash_password
from app.models.admin import AdminUser

API = "/api/v1"
GOOD_PW = "Correct-horse-12"
WRONG_PW = "wrong-pw-1234"
NEW_PW = "Another-pw-34567"


@pytest.fixture
def admin(db_session):
    row = AdminUser(email="root@example.com", password_hash=hash_password(GOOD_PW))
    db_session.add(row)
    db_session.commit()
    return row


def _login(client, email="root@example.com", pw=GOOD_PW):
    return client.post(f"{API}/admin/auth/login", json={"email": email, "password": pw})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_a_short_lived_admin_token_and_records_the_login(client, admin, db_session):
    res = _login(client, "  Root@Example.com ")
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"access_token", "token_type", "admin"}
    assert set(body["admin"]) == {"id", "email", "last_login_at"}
    claims = jwt.decode(body["access_token"], settings.SECRET_KEY, algorithms=[settings.ALGORITHM], audience="admin")
    assert claims["typ"] == "admin" and claims["aud"] == "admin" and claims["sub"] == str(admin.id) and "uid" not in claims
    assert claims["exp"] - claims["iat"] == ADMIN_TOKEN_MINUTES * 60
    db_session.refresh(admin)
    assert admin.last_login_at is not None
    me = client.get(f"{API}/admin/auth/me", headers=_bearer(body["access_token"]))
    assert me.status_code == 200 and me.json()["email"] == "root@example.com"


@pytest.mark.parametrize("email,pw", [("root@example.com", WRONG_PW), ("nobody@example.com", GOOD_PW)])
def test_wrong_password_and_unknown_email_get_the_same_401(client, admin, email, pw):
    res = _login(client, email, pw)
    assert res.status_code == 401 and res.json()["detail"] == "Incorrect email or password."


def test_inactive_admin_cannot_log_in_and_a_live_token_stops_working(client, admin, db_session):
    token = _login(client).json()["access_token"]
    admin.is_active = False
    db_session.commit()
    assert _login(client).status_code == 401
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(token)).status_code == 401


def test_token_version_bump_ends_old_sessions(client, admin, db_session):
    token = _login(client).json()["access_token"]
    admin.token_version += 1
    db_session.commit()
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(token)).status_code == 401


def test_admin_routes_refuse_missing_malformed_and_expired_tokens(client, admin):
    assert client.get(f"{API}/admin/auth/me").status_code == 401
    assert client.get(f"{API}/admin/auth/me", headers=_bearer("not-a-token")).status_code == 401
    expired = jwt.encode({"sub": str(admin.id), "typ": "admin", "ver": 0,
                          "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                         settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(expired)).status_code == 401


def test_a_household_token_is_refused_on_admin_routes(client, auth_headers, admin):
    # Household tokens have no `typ`; even one whose `sub` equals an admin id must not pass.
    assert client.get(f"{API}/admin/auth/me", headers=auth_headers).status_code == 401
    forged = jwt.encode({"sub": str(admin.id), "ver": 0, "uid": 1,
                         "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                        settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(forged)).status_code == 401


@pytest.mark.parametrize("path", ["/auth/me", "/members", "/dishes", "/users", "/taxonomies/tags", "/calendar"])
def test_an_admin_token_is_refused_on_household_routes(client, admin, path):
    res = client.get(f"{API}{path}", headers=_bearer(issue_admin_token(admin)))
    assert res.status_code == 401


def test_an_admin_token_cannot_be_made_a_household_token_by_matching_ids(client, auth_headers, admin, db_session):
    # Household 1 / user 1 exist (auth_headers); an admin token must not resolve them even with the same numbers.
    token = issue_admin_token(admin)
    assert admin.id == 1
    assert client.get(f"{API}/auth/me", headers=_bearer(token)).status_code == 401


def test_admin_login_is_throttled_per_account_and_does_not_touch_the_household_login(client, admin):
    for _ in range(settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT):
        assert _login(client, pw=WRONG_PW).status_code == 401
    blocked = _login(client, pw=WRONG_PW)
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    # the household login bucket of the same email string is separate
    res = client.post(f"{API}/auth/login", json={"email": "root@example.com", "password": WRONG_PW})
    assert res.status_code == 401


def test_admin_login_is_throttled_per_ip(client, admin, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", 1000)
    codes = [_login(client, f"u{i}@example.com", WRONG_PW).status_code
             for i in range(settings.AUTH_RATE_LIMIT_PER_MINUTE + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {401}


def test_successful_login_clears_the_failed_attempts(client, admin, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_PER_MINUTE", 1000)  # the per-IP bucket is not under test
    for _ in range(settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT - 1):
        _login(client, pw=WRONG_PW)
    assert _login(client).status_code == 200
    assert _login(client, pw=WRONG_PW).status_code == 401  # bucket was cleared, not 429


# --- CLI ----------------------------------------------------------------------------------------------------

@pytest.fixture
def cli_db(db_session, monkeypatch):
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    return db_session


def _stdin(monkeypatch, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))


def test_cli_create_stores_a_hash_and_the_new_admin_can_log_in(cli_db, client, monkeypatch, capsys):
    _stdin(monkeypatch, GOOD_PW + "\n")
    assert cli.main(["create", "--email", " New@Example.com ", "--password-stdin"]) == 0
    row = cli_db.query(AdminUser).one()
    assert row.email == "new@example.com" and row.password_hash != GOOD_PW and row.is_active
    assert GOOD_PW not in capsys.readouterr().out
    assert _login(client, "new@example.com").status_code == 200


def test_cli_create_refuses_a_duplicate_a_short_password_and_a_bad_email(cli_db, admin, monkeypatch, capsys):
    _stdin(monkeypatch, GOOD_PW + "\n")
    assert cli.main(["create", "--email", "root@example.com", "--password-stdin"]) == 1
    _stdin(monkeypatch, "short\n")
    assert cli.main(["create", "--email", "other@example.com", "--password-stdin"]) == 2
    assert cli.main(["create", "--email", "not-an-email", "--password-stdin"]) == 2
    assert cli_db.query(AdminUser).count() == 1
    assert "at least" in capsys.readouterr().err


def test_cli_interactive_password_must_be_repeated_identically(cli_db, monkeypatch, capsys):
    answers = iter([GOOD_PW, "different-password-9"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(answers))
    assert cli.main(["create", "--email", "x@example.com"]) == 2
    assert cli_db.query(AdminUser).count() == 0
    assert "differ" in capsys.readouterr().err


def test_cli_reset_password_ends_old_sessions(cli_db, client, admin, monkeypatch):
    token = _login(client).json()["access_token"]
    _stdin(monkeypatch, NEW_PW + "\n")
    assert cli.main(["reset-password", "--email", "root@example.com", "--password-stdin"]) == 0
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(token)).status_code == 401
    assert _login(client).status_code == 401
    assert _login(client, pw=NEW_PW).status_code == 200


def test_cli_deactivate_and_activate(cli_db, client, admin):
    cli_db.add(AdminUser(email="second@example.com", password_hash=hash_password(GOOD_PW)))  # not the last one
    cli_db.commit()
    token = _login(client).json()["access_token"]
    assert cli.main(["deactivate", "--email", "root@example.com"]) == 0
    assert _login(client).status_code == 401
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(token)).status_code == 401
    assert cli.main(["activate", "--email", "root@example.com"]) == 0
    assert _login(client).status_code == 200


def test_cli_unknown_email_and_list(cli_db, admin, capsys):
    assert cli.main(["deactivate", "--email", "nobody@example.com"]) == 1
    assert cli.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "root@example.com" in out and "active" in out and "never" in out
    assert GOOD_PW not in out and "password_hash" not in out


# --- Review follow-ups (SEC-F38, SEC-F42, SEC-F44, audit log) ----------------------------------------------

@pytest.mark.parametrize("weak", ["            ", "password1234", "aaaaaaaaaaaaaaaa", "  PassWord1234  "])
def test_cli_refuses_whitespace_common_and_repetitive_passwords(cli_db, monkeypatch, capsys, weak):
    _stdin(monkeypatch, weak + "\n")
    assert cli.main(["create", "--email", "weak@example.com", "--password-stdin"]) == 2
    assert cli_db.query(AdminUser).count() == 0
    assert capsys.readouterr().err.startswith("Error:")


def test_cli_refuses_to_deactivate_the_last_active_admin(cli_db, admin, capsys):
    assert cli.main(["deactivate", "--email", "root@example.com"]) == 1
    assert "last active superadmin" in capsys.readouterr().err
    assert cli_db.query(AdminUser).filter(AdminUser.email == "root@example.com").one().is_active
    cli_db.add(AdminUser(email="second@example.com", password_hash=hash_password(GOOD_PW)))
    cli_db.commit()
    assert cli.main(["deactivate", "--email", "root@example.com"]) == 0


def test_cli_database_error_prints_one_line_without_parameters(db_session, monkeypatch, capsys):
    from sqlalchemy.exc import OperationalError

    class Broken:
        def query(self, *a, **k):
            raise OperationalError("SELECT secret-hash-value", {"password_hash": "$2b$04$leak"}, Exception("no such table"))

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(cli, "SessionLocal", lambda: Broken())
    assert cli.main(["list"]) == 1
    err = capsys.readouterr().err
    assert "OperationalError" in err and "leak" not in err and "secret-hash-value" not in err


def test_a_token_with_any_typ_claim_is_refused_on_household_routes(client, auth_headers):
    from app.core.security import create_access_token
    me = client.get(f"{API}/auth/me", headers=auth_headers).json()
    token = create_access_token(subject=1, extra_claims={"uid": me["user"]["id"], "ver": 0, "typ": "other"})
    assert client.get(f"{API}/auth/me", headers=_bearer(token)).status_code == 401


def test_admin_logins_are_logged_by_id_and_failures_without_the_email(client, admin, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="app.admin"):
        _login(client)
        _login(client, pw=WRONG_PW)
        _login(client, "ghost@example.com")
    text = caplog.text
    assert f"admin login ok: id={admin.id}" in text
    assert "known_account=True" in text and "known_account=False" in text
    assert "root@example.com" not in text and "ghost@example.com" not in text and WRONG_PW not in text


# --- SEC-F42: audience, SEC-F37: dedicated limiter, CLI race --------------------------------------------------

def test_the_audience_separates_the_two_token_kinds_even_without_the_claim_checks():
    from app.core.security import create_access_token, decode_access_token
    household = create_access_token(subject=1, extra_claims={"uid": 1, "ver": 0})
    admin_token = create_access_token(subject=1, extra_claims={"typ": "admin", "aud": "admin", "ver": 0})
    assert decode_access_token(household) is not None and decode_access_token(admin_token) is None
    assert decode_access_token(admin_token, audience="admin") is not None
    assert decode_access_token(household, audience="admin") is None
    other = create_access_token(subject=1, extra_claims={"aud": "someone-else"})
    assert decode_access_token(other, audience="admin") is None


def test_an_admin_typ_token_without_the_audience_is_refused(client, admin):
    token = jwt.encode({"sub": str(admin.id), "typ": "admin", "ver": 0,
                        "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                       settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    assert client.get(f"{API}/admin/auth/me", headers=_bearer(token)).status_code == 401


def test_admin_login_failures_of_one_ip_do_not_lock_out_another_ip():
    from fastapi import HTTPException

    from app.core.rate_limit import reserve_admin_login_attempt
    limit = settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT
    for _ in range(limit):
        reserve_admin_login_attempt("root@example.com", "203.0.113.7")
    with pytest.raises(HTTPException) as blocked:
        reserve_admin_login_attempt("root@example.com", "203.0.113.7")
    assert blocked.value.status_code == 429
    reserve_admin_login_attempt("root@example.com", "198.51.100.9")  # the real admin, elsewhere: not locked


def test_admin_login_attempts_spread_over_many_ips_hit_the_global_cap():
    from fastapi import HTTPException

    from app.core.rate_limit import ADMIN_GLOBAL_FACTOR, reserve_admin_login_attempt
    cap = settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT * ADMIN_GLOBAL_FACTOR
    for i in range(cap):
        reserve_admin_login_attempt("root@example.com", f"10.{i // 250}.{i % 250}.1")
    with pytest.raises(HTTPException) as blocked:
        reserve_admin_login_attempt("root@example.com", "10.99.99.99")
    assert blocked.value.status_code == 429


def test_household_traffic_cannot_evict_the_admin_counters():
    from app.core.rate_limit import account_limiter, admin_account_limiter
    assert admin_account_limiter is not account_limiter
    assert admin_account_limiter.max_keys < account_limiter.max_keys


def test_cli_create_reports_a_lost_race_on_the_unique_email(db_session, monkeypatch, capsys):
    from sqlalchemy.exc import IntegrityError
    monkeypatch.setattr(cli, "SessionLocal", lambda: db_session)
    _stdin(monkeypatch, GOOD_PW + "\n")

    def lost_race():
        raise IntegrityError("INSERT INTO admin_users", {}, Exception("UNIQUE constraint failed"))

    monkeypatch.setattr(db_session, "commit", lost_race)
    assert cli.main(["create", "--email", "race@example.com", "--password-stdin"]) == 1
    assert "already exists" in capsys.readouterr().err
