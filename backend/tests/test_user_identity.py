"""S35 (GH#5): per-person users. Login identity moved from the household to `users`; every user belongs to one
household and is linked to exactly one Member."""
import re

import pytest

from app.core.rate_limit import account_limiter
from app.core.security import create_access_token, hash_password
from app.models.household import ROLE_MEMBER, Household, Member, User

API = "/api/v1"
PASSWORD = "Password123!"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _register(client, email="anna@example.com", **extra):
    res = client.post(f"{API}/auth/register", json={"name": "Famiglia Rossi", "email": email, "password": PASSWORD, **extra})
    assert res.status_code == 201, res.text
    return res.json()


def _add_user(db, household_id, email, role=ROLE_MEMBER, member_name="Marta", **fields):
    """A second login in an existing household (the S36 API will do this): a new member plus its user."""
    member = Member(household_id=household_id, name=member_name)
    db.add(member)
    db.flush()
    user = User(household_id=household_id, member_id=member.id, email=email, password_hash=hash_password(PASSWORD),
                role=role, **fields)
    db.add(user)
    db.commit()
    return user


def _login(client, email, password=PASSWORD):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


# --- registration -----------------------------------------------------------------------------------------

def test_register_creates_household_owner_user_and_its_member(client, db_session):
    data = _register(client)
    user = data["user"]
    assert (user["email"], user["role"], user["is_active"], user["must_change_password"]) == (
        "anna@example.com", "owner", True, False)
    member = db_session.get(Member, user["member_id"])
    assert member.household_id == data["household"]["id"]
    assert member.name == "Famiglia Rossi"  # defaults to the household name
    household = db_session.get(Household, data["household"]["id"])
    assert household.email is None and household.password_hash is None  # no credential on the household


def test_register_uses_the_given_member_name(client, db_session):
    data = _register(client, member_name="  Anna  ")
    assert db_session.get(Member, data["user"]["member_id"]).name == "Anna"
    assert client.post(f"{API}/auth/register", json={
        "name": "Casa", "email": "x@example.com", "password": PASSWORD, "member_name": "   "}).status_code == 422


def test_register_duplicate_email_is_case_insensitive_and_creates_nothing(client, db_session):
    _register(client, "anna@example.com")
    households = db_session.query(Household).count()
    res = client.post(f"{API}/auth/register", json={"name": "Altra", "email": "ANNA@Example.com", "password": PASSWORD})
    assert res.status_code == 409
    assert db_session.query(Household).count() == households


# --- login and token --------------------------------------------------------------------------------------

def test_token_carries_household_user_and_version(client):
    from app.core.security import decode_access_token
    data = _register(client)
    claims = decode_access_token(data["access_token"])
    assert claims["sub"] == str(data["household"]["id"])
    assert (claims["uid"], claims["ver"]) == (data["user"]["id"], 0)


def test_token_without_user_claims_is_rejected(client):
    """Tokens issued before S35 (household only) stop working: everyone logs in again once."""
    data = _register(client)
    legacy = create_access_token(subject=data["household"]["id"])
    assert client.get(f"{API}/auth/me", headers=_bearer(legacy)).status_code == 401


@pytest.mark.parametrize("claims", [
    {"uid": 999, "ver": 0},              # unknown user
    {"uid": "abc", "ver": 0},            # malformed
    {"uid": True, "ver": 0},             # bool is not an id
    {"ver": 0},                          # missing uid
])
def test_token_with_bad_user_claims_is_rejected(client, claims):
    data = _register(client)
    token = create_access_token(subject=data["household"]["id"], extra_claims=claims)
    assert client.get(f"{API}/auth/me", headers=_bearer(token)).status_code == 401


def test_token_of_user_from_another_household_is_rejected(client):
    a, b = _register(client, "a@example.com"), _register(client, "b@example.com")
    forged = create_access_token(subject=b["household"]["id"], extra_claims={"uid": a["user"]["id"], "ver": 0})
    assert client.get(f"{API}/auth/me", headers=_bearer(forged)).status_code == 401


def test_each_user_logs_in_with_own_credentials_and_sees_the_whole_household(client, db_session):
    """Issue AC 3: two users of one household share all household data."""
    first = _register(client, "anna@example.com")
    second = _add_user(db_session, first["household"]["id"], "marta@example.com")
    res = _login(client, "marta@example.com")
    assert res.status_code == 200
    assert res.json()["user"]["id"] == second.id and res.json()["user"]["role"] == "member"
    anna, marta = _bearer(first["access_token"]), _bearer(res.json()["access_token"])

    created = client.post(f"{API}/members", headers=anna, json={"name": "Leo", "is_child": True})
    assert created.status_code == 201
    names = {m["name"] for m in client.get(f"{API}/members", headers=marta).json()}
    assert {"Leo", "Marta", "Famiglia Rossi"} <= names
    assert client.get(f"{API}/auth/me", headers=marta).json()["id"] == first["household"]["id"]


def test_login_of_a_deactivated_user_is_refused_like_a_wrong_password(client, db_session):
    data = _register(client)
    db_session.get(User, data["user"]["id"]).is_active = False
    db_session.commit()
    res = _login(client, "anna@example.com")
    assert res.status_code == 401
    assert res.json()["detail"] == _login(client, "anna@example.com", "wrong-password").json()["detail"]


def test_deactivated_user_token_stops_working_at_once(client, db_session):
    data = _register(client)
    headers = _bearer(data["access_token"])
    assert client.get(f"{API}/members", headers=headers).status_code == 200
    db_session.get(User, data["user"]["id"]).is_active = False
    db_session.commit()
    assert client.get(f"{API}/members", headers=headers).status_code == 401
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401


def test_legacy_household_credential_is_not_a_login(client, db_session):
    """A household that still carried the old email/hash (not emptied) must not be usable to log in."""
    household = Household(name="Vecchia", email="old@example.com", password_hash=hash_password(PASSWORD))
    db_session.add(household)
    db_session.commit()
    assert _login(client, "old@example.com").status_code == 401


# --- change password --------------------------------------------------------------------------------------

def _change(client, token, current=PASSWORD, new="NewPassword456!"):
    return client.post(f"{API}/auth/change-password", headers=_bearer(token),
                       json={"current_password": current, "new_password": new})


def test_change_password_revokes_old_tokens_and_returns_a_fresh_one(client):
    data = _register(client)
    old = data["access_token"]
    res = _change(client, old)
    assert res.status_code == 200
    fresh = res.json()["access_token"]
    assert client.get(f"{API}/auth/me", headers=_bearer(old)).status_code == 401
    assert client.get(f"{API}/auth/me", headers=_bearer(fresh)).status_code == 200
    assert _login(client, "anna@example.com").status_code == 401  # old password
    assert _login(client, "anna@example.com", "NewPassword456!").status_code == 200


def test_change_password_revokes_the_other_sessions_of_the_same_user(client):
    data = _register(client)
    other_session = _login(client, "anna@example.com").json()["access_token"]
    assert _change(client, data["access_token"]).status_code == 200
    assert client.get(f"{API}/auth/me", headers=_bearer(other_session)).status_code == 401


def test_token_version_is_bumped_in_sql_not_from_a_stale_copy(client, db_session):
    """SEC-F23: the increment happens in the UPDATE itself, so two concurrent changes cannot both write the
    same version (a read-modify-write in Python would send a literal)."""
    from sqlalchemy import event
    data = _register(client)
    statements = []

    @event.listens_for(db_session.get_bind(), "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    try:
        assert _change(client, data["access_token"]).status_code == 200
    finally:
        event.remove(db_session.get_bind(), "before_cursor_execute", _capture)
    updates = [s for s in statements if s.startswith("UPDATE users") and "token_version" in s]
    assert updates, statements
    assert re.search(r"token_version=\(?users\.token_version \+ [?%]", updates[0].replace(" = ", "=")), updates[0]


def test_change_password_does_not_touch_other_users(client, db_session):
    first = _register(client)
    _add_user(db_session, first["household"]["id"], "marta@example.com")
    marta = _login(client, "marta@example.com").json()["access_token"]
    assert _change(client, first["access_token"]).status_code == 200
    assert client.get(f"{API}/auth/me", headers=_bearer(marta)).status_code == 200


def test_change_password_rejects_wrong_current_same_and_weak_passwords(client):
    token = _register(client)["access_token"]
    assert _change(client, token, current="not-it").status_code == 400
    assert _change(client, token, new=PASSWORD).status_code == 400
    assert _change(client, token, new="short").status_code == 422
    assert _change(client, token, new="é" * 40).status_code == 422  # 80 bytes: bcrypt limit
    assert _login(client, "anna@example.com").status_code == 200  # nothing changed


def test_change_password_requires_authentication(client):
    res = client.post(f"{API}/auth/change-password", json={"current_password": PASSWORD, "new_password": "NewPassword456!"})
    assert res.status_code == 401


def test_change_password_current_password_guessing_is_throttled(client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", 3)
    token = _register(client)["access_token"]
    statuses = [_change(client, token, current=f"guess-{i}-password").status_code for i in range(5)]
    assert statuses[:3] == [400, 400, 400] and statuses[3:] == [429, 429]
    assert "Retry-After" in _change(client, token, current="again-guess").headers
    account_limiter.reset()
    assert _change(client, token).status_code == 200


def test_login_and_change_password_failures_do_not_lock_each_other(client, monkeypatch):
    """Someone holding a stale token must not be able to lock the owner out of login (and vice versa)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", 2)
    token = _register(client)["access_token"]
    assert _login(client, "anna@example.com", "wrong-one-1").status_code == 401
    assert _login(client, "anna@example.com", "wrong-one-2").status_code == 401
    assert _login(client, "anna@example.com", "wrong-one-3").status_code == 429
    assert _change(client, token).status_code == 200  # login bucket full, change-password has its own
    token = _login(client, "anna@example.com", "NewPassword456!")  # still throttled
    assert token.status_code == 429
    account_limiter.reset()
    fresh = _login(client, "anna@example.com", "NewPassword456!").json()["access_token"]
    assert _change(client, fresh, current="x-wrong-1", new="Another789!").status_code == 400
    assert _change(client, fresh, current="x-wrong-2", new="Another789!").status_code == 400
    assert _change(client, fresh, current="x-wrong-3", new="Another789!").status_code == 429
    assert _login(client, "anna@example.com", "NewPassword456!").status_code == 200


# --- forced password change -------------------------------------------------------------------------------

def test_user_with_a_temporary_password_can_only_change_it(client, db_session):
    data = _register(client)
    db_session.get(User, data["user"]["id"]).must_change_password = True
    db_session.commit()
    headers = _bearer(data["access_token"])

    assert client.get(f"{API}/members", headers=headers).status_code == 403
    assert client.get(f"{API}/dishes", headers=headers).status_code == 403
    me = client.get(f"{API}/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["user"]["must_change_password"] is True

    res = _change(client, data["access_token"])
    assert res.status_code == 200 and res.json()["user"]["must_change_password"] is False
    assert client.get(f"{API}/members", headers=_bearer(res.json()["access_token"])).status_code == 200


# --- members linked to a user -----------------------------------------------------------------------------

def test_member_with_a_user_cannot_be_deleted_but_one_without_can(client):
    data = _register(client)
    headers = _bearer(data["access_token"])
    res = client.delete(f"{API}/members/{data['user']['member_id']}", headers=headers)
    assert res.status_code == 409
    assert data["user"]["member_id"] in {m["id"] for m in client.get(f"{API}/members", headers=headers).json()}

    leo = client.post(f"{API}/members", headers=headers, json={"name": "Leo", "is_child": True}).json()
    assert client.delete(f"{API}/members/{leo['id']}", headers=headers).status_code == 204


# --- schema constraints -----------------------------------------------------------------------------------

def test_a_member_can_have_at_most_one_user_and_emails_are_unique(client, db_session):
    from sqlalchemy.exc import IntegrityError
    data = _register(client)
    second_household = _register(client, "b@example.com")
    with pytest.raises(IntegrityError):  # same member twice
        db_session.add(User(household_id=data["household"]["id"], member_id=data["user"]["member_id"],
                            email="dup-member@example.com", password_hash="x"))
        db_session.commit()
    db_session.rollback()
    member = Member(household_id=data["household"]["id"], name="Extra")
    db_session.add(member)
    db_session.flush()
    with pytest.raises(IntegrityError):  # same email in another household
        db_session.add(User(household_id=data["household"]["id"], member_id=member.id, email="b@example.com",
                            password_hash="x"))
        db_session.commit()
    db_session.rollback()
    assert second_household["user"]["email"] == "b@example.com"
