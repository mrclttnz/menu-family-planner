"""S79 (GH#186): superadmin statistics. Aggregates only, never the families' own text."""
import json
from datetime import date, timedelta

import pytest

from app.core.admin_auth import issue_admin_token
from app.core.security import hash_password
from app.models.admin import AdminUser
from app.models.household import User

API = "/api/v1"
PW = "Password123!"
SENTINELS = ["SentinelDishTitle", "SentinelMember", "SentinelNote", "SentinelDesc", "SentinelTag",
             "sentinel-owner@example.com", "sentinel-second@example.com", "SentinelUserMember"]


@pytest.fixture
def admin_headers(db_session):
    row = AdminUser(email="root@example.com", password_hash=hash_password(PW))
    db_session.add(row)
    db_session.commit()
    return {"Authorization": f"Bearer {issue_admin_token(row)}"}


def _register(client, name, email):
    res = client.post(f"{API}/auth/register", json={"name": name, "email": email, "password": PW})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _plan(client, h, day, title, notes=None):
    status_id = client.get(f"{API}/taxonomies/statuses", headers=h).json()[0]["id"]
    course_id = client.get(f"{API}/taxonomies/courses", headers=h).json()[0]["id"]
    dish = client.post(f"{API}/dishes", headers=h, json={"title": title, "status_id": status_id,
                                                         "course_ids": [course_id], "description": "SentinelDesc"})
    assert dish.status_code == 201, dish.text
    slots = client.get(f"{API}/calendar?start_date={day}&end_date={day}", headers=h).json()
    slot_id = next(s for s in slots if s["meal_type"]["code"] == "lunch")["id"]
    res = client.post(f"{API}/calendar/slots/{slot_id}/dishes", headers=h, json={"dish_id": dish.json()["id"]})
    assert res.status_code == 200, res.text
    if notes:
        client.patch(f"{API}/calendar/slots/{slot_id}/notes", headers=h, json={"notes": notes})
    return dish.json()["id"]


@pytest.fixture
def world(client, auth_headers):
    """Household 1 (rossi): 2 dishes planned on two dates, 1 tag, a second user. Household 2: nothing planned."""
    h1 = auth_headers
    client.post(f"{API}/taxonomies/tags", headers=h1, json={"name": "SentinelTag"})
    today, old = date.today(), date.today() - timedelta(days=90)
    _plan(client, h1, today.isoformat(), "SentinelDishTitle", notes="SentinelNote")
    _plan(client, h1, old.isoformat(), "SentinelDishTitle 2")
    member = client.post(f"{API}/members", headers=h1, json={"name": "SentinelMember"}).json()
    client.post(f"{API}/users", headers=h1, json={"email": "sentinel-second@example.com", "password": "TempPass123!",
                                                  "member_id": member["id"]})
    h2 = _register(client, "Seconda", "seconda@example.com")
    return {"today": today, "old": old, "h1": h1, "h2": h2}


def test_both_routes_need_an_admin_token(client, auth_headers):
    for path in ("/admin/overview", "/admin/households"):
        assert client.get(f"{API}{path}").status_code == 401
        assert client.get(f"{API}{path}", headers=auth_headers).status_code == 401  # a household token


def test_households_listing_counts_and_meal_dates(client, world, admin_headers):
    res = client.get(f"{API}/admin/households", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2 and [i["id"] for i in body["items"]] == sorted(i["id"] for i in body["items"])
    first, second = body["items"]
    assert first["name"] == "Famiglia Rossi" and second["name"] == "Seconda"
    assert (first["users_total"], first["owners"], first["member_users"]) == (2, 1, 1)
    assert (first["users_active"], first["users_inactive"]) == (2, 0)
    assert first["dishes"] == 2 and first["tags"] == 1 and first["members"] >= 2
    assert first["planned_meals"] == 2 and first["planned_meals_last_4_weeks"] == 1
    assert first["first_meal_date"] == world["old"].isoformat() and first["last_meal_date"] == world["today"].isoformat()
    assert first["last_login_at"] is not None  # set at registration
    assert (second["dishes"], second["planned_meals"], second["first_meal_date"]) == (0, 0, None)
    assert (second["users_total"], second["owners"]) == (1, 1)


def test_a_slot_without_dishes_is_not_a_planned_meal(client, auth_headers, admin_headers):
    day = date.today().isoformat()
    client.get(f"{API}/calendar?start_date={day}&end_date={day}", headers=auth_headers)  # creates empty slots
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert item["planned_meals"] == 0 and item["first_meal_date"] is None


def test_deactivated_users_are_counted_as_inactive(client, world, admin_headers, db_session):
    user = db_session.query(User).filter(User.email == "sentinel-second@example.com").one()
    user.is_active = False
    db_session.commit()
    first = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert (first["users_total"], first["users_active"], first["users_inactive"]) == (2, 1, 1)


def test_pagination(client, world, admin_headers):
    page = client.get(f"{API}/admin/households?page=2&page_size=1", headers=admin_headers).json()
    assert page["total"] == 2 and page["page"] == 2 and [i["name"] for i in page["items"]] == ["Seconda"]
    assert client.get(f"{API}/admin/households?page_size=101", headers=admin_headers).status_code == 422
    assert client.get(f"{API}/admin/households?page=0", headers=admin_headers).status_code == 422
    assert client.get(f"{API}/admin/households?page=9", headers=admin_headers).json()["items"] == []


def test_overview_totals(client, world, admin_headers, db_session):
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert body["households"] == 2 and body["users_total"] == 3 and body["owners"] == 2 and body["member_users"] == 1
    assert body["dishes"] == 2 and body["tags"] == 1 and body["planned_meals"] == 2
    assert body["planned_meals_last_4_weeks"] == 1
    assert body["first_meal_date"] == world["old"].isoformat() and body["last_meal_date"] == world["today"].isoformat()
    assert body["households_inactive"] == 0 and body["inactive_after_days"] == 30


def test_inactive_counts_only_households_with_an_old_access_and_no_data_is_reported_apart(
        client, world, admin_headers, db_session):
    from datetime import datetime, timezone
    users = db_session.query(User).order_by(User.id).all()
    for u in users:
        u.last_login_at = None
    db_session.commit()
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert (body["households_inactive"], body["households_no_access_data"]) == (0, 2)
    users[0].last_login_at = datetime.now(timezone.utc) - timedelta(days=31)
    db_session.commit()
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert (body["households_inactive"], body["households_no_access_data"]) == (1, 1)
    users[0].last_login_at = datetime.now(timezone.utc) - timedelta(days=5)
    db_session.commit()
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert (body["households_inactive"], body["households_no_access_data"]) == (0, 1)


def test_an_authenticated_request_refreshes_the_last_access_at_most_once_an_hour(
        client, world, admin_headers, db_session):
    from datetime import datetime, timezone
    user = db_session.query(User).filter(User.email == "rossi@example.com").one()
    old = datetime.now(timezone.utc) - timedelta(days=3)
    user.last_login_at = None
    db_session.commit()
    assert client.get(f"{API}/members", headers=world["h1"]).status_code == 200  # no login, only the token
    db_session.refresh(user)
    first = user.last_login_at
    assert first is not None
    assert client.get(f"{API}/members", headers=world["h1"]).status_code == 200
    db_session.refresh(user)
    assert user.last_login_at == first  # within the hour: no second write
    user.last_login_at = old
    db_session.commit()
    assert client.get(f"{API}/members", headers=world["h1"]).status_code == 200
    db_session.refresh(user)
    assert user.last_login_at is not None and user.last_login_at.replace(tzinfo=timezone.utc) > old + timedelta(days=2)


def test_login_updates_last_login(client, world, admin_headers, db_session):
    user = db_session.query(User).filter(User.email == "rossi@example.com").one()
    user.last_login_at = None
    db_session.commit()
    assert client.post(f"{API}/auth/login", json={"email": "rossi@example.com", "password": PW}).status_code == 200
    first = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert first["last_login_at"] is not None


def test_responses_hold_no_text_entered_by_the_families(client, world, admin_headers):
    texts = [json.dumps(client.get(f"{API}{p}", headers=admin_headers).json())
             for p in ("/admin/overview", "/admin/households", "/admin/households?page_size=100")]
    for blob in texts:
        for sentinel in SENTINELS + ["rossi@example.com", "seconda@example.com", "Leo"]:
            assert sentinel not in blob
    # the household name is the only family-entered text
    assert "Famiglia Rossi" in texts[1]


def test_response_fields_are_exactly_the_documented_ones(client, world, admin_headers):
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert set(item) == {"id", "name", "created_at", "users_total", "owners", "member_users", "users_active",
                         "users_inactive", "members", "dishes", "tags", "planned_meals", "first_meal_date",
                         "last_meal_date", "planned_meals_last_4_weeks", "last_login_at"}
    assert set(client.get(f"{API}/admin/overview", headers=admin_headers).json()) == {
        "households", "households_inactive", "households_no_access_data", "inactive_after_days", "users_total", "owners", "member_users",
        "users_active", "users_inactive", "members", "dishes", "tags", "planned_meals", "first_meal_date",
        "last_meal_date", "planned_meals_last_4_weeks", "generated_at"}
