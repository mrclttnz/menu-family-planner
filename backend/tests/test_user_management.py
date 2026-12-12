"""S36 (GH#5): an owner manages the users of the household. Owner only, scoped by household."""
import logging

import pytest

from app.core.config import settings
from app.models.household import Member, User

API = "/api/v1"
PASSWORD = "Password123!"
TEMP = "TempPassword1!"


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _register(client, email="anna@example.com", name="Famiglia Rossi"):
    res = client.post(f"{API}/auth/register", json={"name": name, "email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    return res.json()


@pytest.fixture
def owner(client):
    data = _register(client)
    return {"h": _h(data["access_token"]), "id": data["user"]["id"], "member_id": data["user"]["member_id"],
            "household_id": data["household"]["id"]}


def _create(client, h, email, role="member", **choice):
    choice = choice or {"new_member_name": email.split("@")[0].title()}
    return client.post(f"{API}/users", headers=h, json={"email": email, "password": TEMP, "role": role, **choice})


def _login(client, email, password=TEMP):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def _member_user(client, owner, email="marta@example.com", role="member"):
    """Creates a user, logs it in and changes the temporary password: a normal session of that user."""
    created = _create(client, owner["h"], email, role)
    assert created.status_code == 201, created.text
    token = _login(client, email).json()["access_token"]
    res = client.post(f"{API}/auth/change-password", headers=_h(token),
                      json={"current_password": TEMP, "new_password": PASSWORD})
    assert res.status_code == 200
    return {"h": _h(res.json()["access_token"]), "id": created.json()["id"], "email": email,
            "member_id": created.json()["member_id"]}


# --- who may do what --------------------------------------------------------------------------------------

def test_owner_lists_the_users_of_the_household(client, owner):
    _create(client, owner["h"], "marta@example.com", new_member_name="Marta")
    users = client.get(f"{API}/users", headers=owner["h"]).json()
    assert [(u["email"], u["role"], u["member_name"]) for u in users] == [
        ("anna@example.com", "owner", "Famiglia Rossi"), ("marta@example.com", "member", "Marta")]
    assert "password_hash" not in users[0] and "token_version" not in users[0]


def test_a_member_user_cannot_manage_users_at_all(client, owner):
    marta = _member_user(client, owner)
    target = owner["id"]
    calls = [
        ("GET", "/users", None),
        ("POST", "/users", {"email": "x@example.com", "password": TEMP, "new_member_name": "X"}),
        ("PATCH", f"/users/{target}", {"role": "member"}),
        ("POST", f"/users/{target}/reset-password", {"password": TEMP}),
        ("DELETE", f"/users/{target}", None),
    ]
    for method, path, body in calls:
        res = client.request(method, API + path, headers=marta["h"], **({"json": body} if body else {}))
        assert res.status_code == 403, (method, path, res.status_code)
    # Nothing happened: the owner is still the owner and there is still only one other user.
    assert [u["role"] for u in client.get(f"{API}/users", headers=owner["h"]).json()] == ["owner", "member"]


def test_a_member_user_cannot_escalate_to_owner(client, owner):
    marta = _member_user(client, owner)
    res = client.patch(f"{API}/users/{marta['id']}", headers=marta["h"], json={"role": "owner"})
    assert res.status_code == 403
    assert client.get(f"{API}/auth/me", headers=marta["h"]).json()["user"]["role"] == "member"


def test_user_management_requires_authentication(client):
    assert client.get(f"{API}/users").status_code == 401


def test_owner_cannot_see_or_touch_users_of_another_household(client, owner):
    other = _register(client, "b@example.com", "Famiglia B")
    other_user = other["user"]["id"]
    assert [u["email"] for u in client.get(f"{API}/users", headers=owner["h"]).json()] == ["anna@example.com"]
    assert client.patch(f"{API}/users/{other_user}", headers=owner["h"], json={"role": "member"}).status_code == 404
    assert client.delete(f"{API}/users/{other_user}", headers=owner["h"]).status_code == 404
    reset = client.post(f"{API}/users/{other_user}/reset-password", headers=owner["h"], json={"password": TEMP})
    assert reset.status_code == 404
    # The other household's owner still logs in with the old password.
    assert _login(client, "b@example.com", PASSWORD).status_code == 200


# --- create -----------------------------------------------------------------------------------------------

def test_create_user_with_a_new_member(client, owner):
    res = client.post(f"{API}/users", headers=owner["h"], json={
        "email": "Marta@Example.com ", "password": TEMP, "new_member_name": " Marta ", "new_member_is_child": False})
    assert res.status_code == 201
    body = res.json()
    assert (body["email"], body["role"], body["must_change_password"], body["member_name"]) == (
        "marta@example.com", "member", True, "Marta")
    members = {m["name"]: m for m in client.get(f"{API}/members", headers=owner["h"]).json()}
    assert members["Marta"]["has_user"] is True and members["Marta"]["is_temporary"] is False


def test_create_user_for_an_existing_member_keeps_its_data(client, owner):
    leo = client.post(f"{API}/members", headers=owner["h"], json={"name": "Leo", "is_child": True}).json()
    res = _create(client, owner["h"], "leo@example.com", member_id=leo["id"])
    assert res.status_code == 201 and res.json()["member_id"] == leo["id"]
    assert [m["name"] for m in client.get(f"{API}/members", headers=owner["h"]).json()].count("Leo") == 1


def test_new_user_logs_in_with_the_temporary_password_and_must_change_it(client, owner):
    _create(client, owner["h"], "marta@example.com")
    login = _login(client, "marta@example.com")
    assert login.status_code == 200 and login.json()["user"]["must_change_password"] is True
    token = login.json()["access_token"]
    assert client.get(f"{API}/members", headers=_h(token)).status_code == 403  # gate (S35)
    res = client.post(f"{API}/auth/change-password", headers=_h(token),
                      json={"current_password": TEMP, "new_password": PASSWORD})
    fresh = _h(res.json()["access_token"])
    # Then the whole household is theirs (issue AC 3).
    assert client.get(f"{API}/members", headers=fresh).status_code == 200
    assert client.get(f"{API}/auth/me", headers=fresh).json()["id"] == owner["household_id"]


def test_create_rejects_bad_requests(client, owner):
    other = _register(client, "b@example.com", "Famiglia B")
    foreign_member = other["user"]["member_id"]
    good = {"email": "m@example.com", "password": TEMP}
    cases = {
        "neither member choice": ({**good}, 422),
        "both member choices": ({**good, "member_id": owner["member_id"], "new_member_name": "X"}, 422),
        "blank new name": ({**good, "new_member_name": "   "}, 422),
        "short password": ({**good, "password": "short", "new_member_name": "X"}, 422),
        "72 byte limit": ({**good, "password": "é" * 40, "new_member_name": "X"}, 422),
        "bad role": ({**good, "role": "admin", "new_member_name": "X"}, 422),
        "unknown field": ({**good, "new_member_name": "X", "is_active": False}, 422),
        "member of another household": ({**good, "member_id": foreign_member}, 404),
        "member that already has a user": ({**good, "member_id": owner["member_id"]}, 409),
        "email already used": ({"email": "anna@example.com", "password": TEMP, "new_member_name": "X"}, 409),
        "email used in another household": ({"email": "b@example.com", "password": TEMP, "new_member_name": "X"}, 409),
        "email used, other case": ({"email": "ANNA@example.com", "password": TEMP, "new_member_name": "X"}, 409),
        "member name taken": ({**good, "new_member_name": "famiglia rossi"}, 409),
    }
    before = client.get(f"{API}/users", headers=owner["h"]).json()
    members_before = client.get(f"{API}/members", headers=owner["h"]).json()
    for label, (body, expected) in cases.items():
        res = client.post(f"{API}/users", headers=owner["h"], json=body)
        assert res.status_code == expected, (label, res.status_code, res.text)
    assert client.get(f"{API}/users", headers=owner["h"]).json() == before  # nothing created by any of them
    assert client.get(f"{API}/members", headers=owner["h"]).json() == members_before


def test_owner_can_create_another_owner(client, owner):
    assert _create(client, owner["h"], "second@example.com", role="owner").json()["role"] == "owner"


# --- update: role, active flag, relink --------------------------------------------------------------------

def test_the_last_active_owner_cannot_be_demoted_or_deactivated_but_two_owners_can_swap(client, owner):
    second = _member_user(client, owner, "second@example.com", role="member")
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"role": "member"}).status_code == 409
    # Promote the second user, then the first owner may step down.
    assert client.patch(f"{API}/users/{second['id']}", headers=owner["h"], json={"role": "owner"}).status_code == 200
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"role": "member"}).status_code == 200
    # Now `second` is the only owner: nobody can demote them, including themselves.
    res = client.patch(f"{API}/users/{second['id']}", headers=second["h"], json={"role": "member"})
    assert res.status_code == 409
    # The former owner lost the rights at once.
    assert client.get(f"{API}/users", headers=owner["h"]).status_code == 403


def test_an_inactive_owner_does_not_count_as_an_active_owner(client, owner):
    second = _member_user(client, owner, "second@example.com", role="owner")
    assert client.patch(f"{API}/users/{second['id']}", headers=owner["h"], json={"is_active": False}).status_code == 200
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"role": "member"}).status_code == 409


def test_deactivated_user_cannot_log_in_and_the_token_dies_at_once_then_can_be_reactivated(client, owner):
    marta = _member_user(client, owner)
    assert client.patch(f"{API}/users/{marta['id']}", headers=owner["h"], json={"is_active": False}).status_code == 200
    assert client.get(f"{API}/members", headers=marta["h"]).status_code == 401
    assert _login(client, marta["email"], PASSWORD).status_code == 401
    assert client.patch(f"{API}/users/{marta['id']}", headers=owner["h"], json={"is_active": True}).status_code == 200
    assert _login(client, marta["email"], PASSWORD).status_code == 200
    # Reactivation does not revive the session that was ended by the deactivation.
    assert client.get(f"{API}/members", headers=marta["h"]).status_code == 401
    # The member (and so its data) was never touched.
    assert marta["member_id"] in {m["id"] for m in client.get(f"{API}/members", headers=owner["h"]).json()}


def test_an_owner_cannot_deactivate_or_delete_their_own_account(client, owner):
    _member_user(client, owner, "second@example.com", role="owner")
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"is_active": False}).status_code == 400
    assert client.delete(f"{API}/users/{owner['id']}", headers=owner["h"]).status_code == 400
    assert client.get(f"{API}/auth/me", headers=owner["h"]).status_code == 200


def test_role_change_takes_effect_on_the_next_request(client, owner):
    marta = _member_user(client, owner)
    assert client.get(f"{API}/users", headers=marta["h"]).status_code == 403
    client.patch(f"{API}/users/{marta['id']}", headers=owner["h"], json={"role": "owner"})
    assert client.get(f"{API}/users", headers=marta["h"]).status_code == 200  # same token, no new login


def test_update_rejects_empty_or_unknown_fields(client, owner):
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={}).status_code == 422
    res = client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"email": "new@example.com"})
    assert res.status_code == 422
    assert client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"role": "root"}).status_code == 422
    assert client.patch(f"{API}/users/9999", headers=owner["h"], json={"role": "member"}).status_code == 404


def test_relinking_a_user_to_another_member_frees_a_temporary_one(client, owner, db_session):
    # What migration 0003 leaves behind: the owner is linked to a temporary member, the real one has no user.
    anna = client.post(f"{API}/members", headers=owner["h"], json={"name": "Anna"}).json()
    temp = db_session.get(Member, owner["member_id"])
    temp.name, temp.is_temporary = "Famiglia Rossi (TEMPORANEO)", True
    db_session.commit()

    res = client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"member_id": anna["id"]})

    assert res.status_code == 200
    assert res.json()["member_id"] == anna["id"] and res.json()["member_name"] == "Anna"
    assert res.json()["freed_temporary_member"] == {"id": owner["member_id"], "name": "Famiglia Rossi (TEMPORANEO)"}
    members = {m["id"]: m for m in client.get(f"{API}/members", headers=owner["h"]).json()}
    assert members[owner["member_id"]]["has_user"] is False and members[anna["id"]]["has_user"] is True
    # Nothing is deleted behind the owner's back: that is a separate, confirmed step (DELETE /members/{id}).
    assert client.delete(f"{API}/members/{owner['member_id']}", headers=owner["h"]).status_code == 204


def test_relinking_away_from_a_normal_member_frees_nothing_to_delete(client, owner):
    anna = client.post(f"{API}/members", headers=owner["h"], json={"name": "Anna"}).json()
    res = client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json={"member_id": anna["id"]})
    assert res.status_code == 200 and res.json()["freed_temporary_member"] is None


def test_relink_rejections(client, owner):
    other = _register(client, "b@example.com", "Famiglia B")
    marta = _member_user(client, owner)
    patch = lambda body: client.patch(f"{API}/users/{owner['id']}", headers=owner["h"], json=body)  # noqa: E731
    assert patch({"member_id": marta["member_id"]}).status_code == 409  # already has a user
    assert patch({"member_id": other["user"]["member_id"]}).status_code == 404  # another household
    assert patch({"member_id": 99999}).status_code == 404
    assert client.get(f"{API}/auth/me", headers=owner["h"]).json()["user"]["member_id"] == owner["member_id"]


# --- reset password ---------------------------------------------------------------------------------------

def test_reset_password_sets_a_temporary_one_and_revokes_the_old_sessions(client, owner):
    marta = _member_user(client, owner)
    res = client.post(f"{API}/users/{marta['id']}/reset-password", headers=owner["h"], json={"password": "ResetPass123!"})
    assert res.status_code == 204
    assert client.get(f"{API}/members", headers=marta["h"]).status_code == 401  # old token revoked
    assert _login(client, marta["email"], PASSWORD).status_code == 401  # old password
    login = _login(client, marta["email"], "ResetPass123!")
    assert login.status_code == 200 and login.json()["user"]["must_change_password"] is True
    assert client.get(f"{API}/members", headers=_h(login.json()["access_token"])).status_code == 403


def test_reset_password_validation_and_self(client, owner):
    marta = _member_user(client, owner)
    url = f"{API}/users/{marta['id']}/reset-password"
    assert client.post(url, headers=owner["h"], json={"password": "short"}).status_code == 422
    assert client.post(url, headers=owner["h"], json={"password": "é" * 40}).status_code == 422
    assert client.post(url, headers=owner["h"], json={"password": TEMP, "x": 1}).status_code == 422
    own = client.post(f"{API}/users/{owner['id']}/reset-password", headers=owner["h"], json={"password": TEMP})
    assert own.status_code == 400
    assert _login(client, marta["email"], PASSWORD).status_code == 200  # untouched by the rejected calls


# --- delete -----------------------------------------------------------------------------------------------

def test_delete_user_removes_the_login_and_frees_the_member(client, owner):
    marta = _member_user(client, owner)
    assert client.delete(f"{API}/users/{marta['id']}", headers=owner["h"]).status_code == 204
    assert client.get(f"{API}/members", headers=marta["h"]).status_code == 401
    assert _login(client, marta["email"], PASSWORD).status_code == 401
    members = {m["id"]: m for m in client.get(f"{API}/members", headers=owner["h"]).json()}
    assert marta["member_id"] in members and members[marta["member_id"]]["has_user"] is False
    # The member can get a new user, and the email can be used again.
    again = _create(client, owner["h"], marta["email"], member_id=marta["member_id"])
    assert again.status_code == 201


def test_the_last_active_owner_cannot_be_deleted(client, owner, db_session):
    second = _member_user(client, owner, "second@example.com", role="owner")
    # `second` deletes the first owner (allowed: not the last), then nobody may delete `second`.
    assert client.delete(f"{API}/users/{owner['id']}", headers=second["h"]).status_code == 204
    assert client.delete(f"{API}/users/{second['id']}", headers=second["h"]).status_code == 400
    assert db_session.query(User).filter(User.household_id == owner["household_id"]).count() == 1


# --- listing of members ----------------------------------------------------------------------------------

def test_member_list_tells_which_members_have_a_user_and_which_are_temporary(client, owner, db_session):
    client.post(f"{API}/members", headers=owner["h"], json={"name": "Leo", "is_child": True})
    db_session.get(Member, owner["member_id"]).is_temporary = True
    db_session.commit()
    by_name = {m["name"]: m for m in client.get(f"{API}/members", headers=owner["h"]).json()}
    assert (by_name["Leo"]["has_user"], by_name["Leo"]["is_temporary"]) == (False, False)
    assert (by_name["Famiglia Rossi"]["has_user"], by_name["Famiglia Rossi"]["is_temporary"]) == (True, True)


# --- logs -------------------------------------------------------------------------------------------------

def test_user_management_logs_ids_never_secrets(client, owner, caplog):
    with caplog.at_level(logging.INFO, logger="app.users"):
        created = _create(client, owner["h"], "secretmail@example.com", new_member_name="Marta").json()
        client.post(f"{API}/users/{created['id']}/reset-password", headers=owner["h"], json={"password": "ResetSecret1!"})
        client.delete(f"{API}/users/{created['id']}", headers=owner["h"])
    text = "\n".join(r.getMessage() for r in caplog.records if r.name == "app.users")
    assert "user created" in text and "password reset" in text and "user deleted" in text
    for secret in ("secretmail", TEMP, "ResetSecret1!", "Bearer"):
        assert secret not in text


def test_an_owner_demoted_while_a_request_was_waiting_does_nothing_more(client, owner, db_session):
    """The caller's role is re-read after the household lock: a stale `owner` object must not act."""
    from fastapi import HTTPException
    from sqlalchemy import text

    from app.routers.users import _lock_household
    second = _member_user(client, owner, "second@example.com", role="owner")
    stale = db_session.get(User, second["id"])  # what a request authenticated earlier still holds
    assert stale.role == "owner"
    db_session.execute(text("UPDATE users SET role = 'member' WHERE id = :i"), {"i": second["id"]})  # demoted meanwhile

    with pytest.raises(HTTPException) as err:
        _lock_household(db_session, stale)
    assert err.value.status_code == 403


def test_user_creation_and_password_reset_are_rate_limited_per_client(client, owner):
    """SEC-F27: each call costs a bcrypt at production cost."""
    from app.core.rate_limit import USER_ADMIN_LIMIT_PER_MINUTE
    target = _member_user(client, owner)["id"]
    codes = [client.post(f"{API}/users/{target}/reset-password", headers=owner["h"], json={"password": TEMP}).status_code
             for _ in range(USER_ADMIN_LIMIT_PER_MINUTE + 3)]
    assert codes[:USER_ADMIN_LIMIT_PER_MINUTE - 1] == [204] * (USER_ADMIN_LIMIT_PER_MINUTE - 1)  # one used by setup
    assert codes[-1] == 429
    res = _create(client, owner["h"], "late@example.com")
    assert res.status_code == 429 and "Retry-After" in res.headers


def test_a_household_cannot_grow_past_the_user_cap(client, owner, monkeypatch):
    monkeypatch.setattr(settings, "MAX_USERS_PER_HOUSEHOLD", 3)
    assert _create(client, owner["h"], "a@example.com").status_code == 201
    assert _create(client, owner["h"], "b@example.com").status_code == 201
    res = _create(client, owner["h"], "c@example.com")
    assert res.status_code == 409 and "maximum number of users" in res.json()["detail"]
    assert len(client.get(f"{API}/users", headers=owner["h"]).json()) == 3


def test_a_member_user_reads_the_family_but_cannot_add_edit_or_remove_members(client, owner):
    marta = _member_user(client, owner)
    own = marta["member_id"]
    assert client.get(f"{API}/members", headers=marta["h"]).status_code == 200
    assert client.get(f"{API}/members/{own}", headers=marta["h"]).status_code == 200
    calls = [
        ("POST", "/members", {"name": "Nonna"}),
        ("PUT", f"/members/{own}", {"name": "Renamed"}),
        ("DELETE", f"/members/{own}", None),
    ]
    for method, path, body in calls:
        res = client.request(method, API + path, headers=marta["h"], **({"json": body} if body else {}))
        assert res.status_code == 403, (method, path, res.status_code)
        assert res.json()["detail"] == "Only an owner can do this."
    names = [m["name"] for m in client.get(f"{API}/members", headers=marta["h"]).json()]
    assert "Nonna" not in names and "Renamed" not in names and "Marta" in names


def test_an_owner_still_manages_members(client, owner):
    created = client.post(f"{API}/members", headers=owner["h"], json={"name": "Nonna"})
    assert created.status_code == 201
    mid = created.json()["id"]
    assert client.put(f"{API}/members/{mid}", headers=owner["h"], json={"is_child": False}).status_code == 200
    assert client.delete(f"{API}/members/{mid}", headers=owner["h"]).status_code == 204
