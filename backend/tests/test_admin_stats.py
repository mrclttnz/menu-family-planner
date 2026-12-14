"""S79 (GH#186): superadmin statistics. Aggregates only, never the families' own text."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.core.admin_auth import issue_admin_token
from app.core.security import hash_password
from app.models.admin import AdminUser
from app.models.household import User
from app.services import admin_stats
from tests.dialects import ON_BOTH_DIALECTS

API = "/api/v1"
PW = "Password123!"


def _today():
    return datetime.now(timezone.utc).date()

SENTINELS = ["SentinelDishTitle", "SentinelMember", "SentinelNote", "SentinelDesc", "SentinelTag",
             "sentinel-owner@example.com", "sentinel-second@example.com", "SentinelUserMember"]


@pytest.fixture(autouse=True)
def _no_overview_cache(monkeypatch):
    monkeypatch.setattr(admin_stats, "OVERVIEW_CACHE_SECONDS", 0)  # tests change the data between calls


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
    today, old = _today(), _today() - timedelta(days=90)
    _plan(client, h1, today.isoformat(), "SentinelDishTitle", notes="SentinelNote")
    _plan(client, h1, old.isoformat(), "SentinelDishTitle 2")
    member = client.post(f"{API}/members", headers=h1, json={"name": "SentinelMember"}).json()
    client.post(f"{API}/users", headers=h1, json={"email": "sentinel-second@example.com", "password": "TempPass123!",
                                                  "member_id": member["id"]})
    h2 = _register(client, "Seconda", "seconda@example.com")
    return {"today": today, "old": old, "h1": h1, "h2": h2}


@ON_BOTH_DIALECTS
def test_both_routes_need_an_admin_token(client, auth_headers):
    for path in ("/admin/overview", "/admin/households"):
        assert client.get(f"{API}{path}").status_code == 401
        assert client.get(f"{API}{path}", headers=auth_headers).status_code == 401  # a household token


@ON_BOTH_DIALECTS
def test_households_listing_counts_and_meal_dates(client, world, admin_headers):
    res = client.get(f"{API}/admin/households", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2 and [i["id"] for i in body["items"]] == sorted(i["id"] for i in body["items"])
    first, second = body["items"]
    assert first["name"] == "Famiglia Rossi" and second["name"] == "Seconda"
    assert (first["users_total"], first["owners"], first["member_users"]) == (2, 1, 1)
    assert (first["users_active"], first["users_inactive"]) == (2, 0)
    assert first["dishes"] == 2 and first["tags"] == 1 and first["members"] == 2  # owner + the extra one
    assert first["planned_meals"] == 2 and first["planned_meals_last_4_weeks"] == 1
    assert first["first_meal_date"] == world["old"].isoformat() and first["last_meal_date"] == world["today"].isoformat()
    assert first["last_login_at"] is not None  # set at registration
    assert (second["dishes"], second["planned_meals"], second["first_meal_date"]) == (0, 0, None)
    assert (second["users_total"], second["owners"]) == (1, 1)


@ON_BOTH_DIALECTS
def test_a_slot_without_dishes_is_not_a_planned_meal(client, auth_headers, admin_headers):
    day = _today().isoformat()
    client.get(f"{API}/calendar?start_date={day}&end_date={day}", headers=auth_headers)  # creates empty slots
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert item["planned_meals"] == 0 and item["first_meal_date"] is None


@ON_BOTH_DIALECTS
def test_deactivated_users_are_counted_as_inactive(client, world, admin_headers, db_session):
    user = db_session.query(User).filter(User.email == "sentinel-second@example.com").one()
    user.is_active = False
    db_session.commit()
    first = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert (first["users_total"], first["users_active"], first["users_inactive"]) == (2, 1, 1)


@ON_BOTH_DIALECTS
def test_pagination(client, world, admin_headers):
    page = client.get(f"{API}/admin/households?page=2&page_size=1", headers=admin_headers).json()
    assert page["total"] == 2 and page["page"] == 2 and [i["name"] for i in page["items"]] == ["Seconda"]
    assert client.get(f"{API}/admin/households?page_size=101", headers=admin_headers).status_code == 422
    assert client.get(f"{API}/admin/households?page=0", headers=admin_headers).status_code == 422
    assert client.get(f"{API}/admin/households?page=9", headers=admin_headers).json()["items"] == []


@ON_BOTH_DIALECTS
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


@ON_BOTH_DIALECTS
def test_login_updates_last_login(client, world, admin_headers, db_session):
    user = db_session.query(User).filter(User.email == "rossi@example.com").one()
    user.last_login_at = None
    db_session.commit()
    assert client.post(f"{API}/auth/login", json={"email": "rossi@example.com", "password": PW}).status_code == 200
    first = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert first["last_login_at"] is not None


@ON_BOTH_DIALECTS
def test_responses_hold_no_text_entered_by_the_families(client, world, admin_headers):
    texts = [json.dumps(client.get(f"{API}{p}", headers=admin_headers).json())
             for p in ("/admin/overview", "/admin/households", "/admin/households?page_size=100")]
    for blob in texts:
        for sentinel in SENTINELS + ["rossi@example.com", "seconda@example.com", "Leo"]:
            assert sentinel not in blob
    # the household name is the only family-entered text
    assert "Famiglia Rossi" in texts[1]


@ON_BOTH_DIALECTS
def test_response_fields_are_exactly_the_documented_ones(client, world, admin_headers):
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert set(item) == {"id", "name", "created_at", "users_total", "owners", "member_users", "users_active",
                         "users_inactive", "members", "dishes", "tags", "planned_meals", "first_meal_date",
                         "last_meal_date", "planned_meals_last_4_weeks", "last_login_at"}
    assert set(client.get(f"{API}/admin/overview", headers=admin_headers).json()) == {
        "households", "households_inactive", "households_no_access_data", "inactive_after_days", "users_total", "owners", "member_users",
        "users_active", "users_inactive", "members", "dishes", "tags", "planned_meals", "first_meal_date",
        "last_meal_date", "planned_meals_last_4_weeks", "generated_at"}


def _add_dish_to_slot(client, h, day, title):
    status_id = client.get(f"{API}/taxonomies/statuses", headers=h).json()[0]["id"]
    course_id = client.get(f"{API}/taxonomies/courses", headers=h).json()[0]["id"]
    dish = client.post(f"{API}/dishes", headers=h, json={"title": title, "status_id": status_id, "course_ids": [course_id]})
    assert dish.status_code == 201, dish.text
    slots = client.get(f"{API}/calendar?start_date={day}&end_date={day}", headers=h).json()
    slot_id = next(s for s in slots if s["meal_type"]["code"] == "lunch")["id"]
    assert client.post(f"{API}/calendar/slots/{slot_id}/dishes", headers=h, json={"dish_id": dish.json()["id"]}).status_code == 200


@ON_BOTH_DIALECTS
def test_a_slot_with_several_dishes_is_one_planned_meal(client, auth_headers, admin_headers):
    day = _today().isoformat()
    _add_dish_to_slot(client, auth_headers, day, "First")
    _add_dish_to_slot(client, auth_headers, day, "Second")  # same lunch slot: the join must not double count
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert (item["dishes"], item["planned_meals"], item["planned_meals_last_4_weeks"]) == (2, 1, 1)
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert (body["planned_meals"], body["planned_meals_last_4_weeks"]) == (1, 1)


@pytest.mark.parametrize("days_ago,counted", [(0, True), (27, True), (28, False), (-1, False)])
@ON_BOTH_DIALECTS
def test_the_four_week_window_covers_today_and_the_27_days_before(client, auth_headers, admin_headers, days_ago, counted):
    day = (_today() - timedelta(days=days_ago)).isoformat()  # -1 is tomorrow: a future meal is not "last 4 weeks"
    _add_dish_to_slot(client, auth_headers, day, "Edge")
    item = client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][0]
    assert item["planned_meals"] == 1
    assert item["planned_meals_last_4_weeks"] == (1 if counted else 0)


@pytest.mark.parametrize("days_ago,inactive", [(29, False), (31, True)])
@ON_BOTH_DIALECTS
def test_the_inactive_cutoff_is_30_days(client, auth_headers, admin_headers, db_session, days_ago, inactive):
    for u in db_session.query(User).all():
        u.last_login_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    db_session.commit()
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert body["households_inactive"] == (1 if inactive else 0) and body["households_no_access_data"] == 0


@ON_BOTH_DIALECTS
def test_overview_members_and_deactivated_users(client, world, admin_headers, db_session):
    db_session.query(User).filter(User.email == "sentinel-second@example.com").one().is_active = False
    db_session.commit()
    body = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert body["members"] == 3 and body["users_inactive"] == 1 and body["users_active"] == 2


@ON_BOTH_DIALECTS
def test_page_has_an_upper_bound_instead_of_overflowing(client, admin_headers):
    assert client.get(f"{API}/admin/households?page={10**30}", headers=admin_headers).status_code == 422
    assert client.get(f"{API}/admin/households?page=1000000", headers=admin_headers).status_code == 200


@ON_BOTH_DIALECTS
def test_the_page_queries_are_limited_to_the_households_of_the_page(client, world, admin_headers):
    second = client.get(f"{API}/admin/households?page=2&page_size=1", headers=admin_headers).json()["items"][0]
    assert second["name"] == "Seconda" and (second["dishes"], second["planned_meals"], second["members"]) == (0, 0, 1)


@ON_BOTH_DIALECTS
def test_a_failing_last_access_write_never_fails_the_request_or_the_login(client, world, db_session, monkeypatch):
    from sqlalchemy.exc import OperationalError
    user = db_session.query(User).filter(User.email == "rossi@example.com").one()
    user.last_login_at = None
    db_session.commit()
    real_commit = db_session.commit

    def failing_commit():
        raise OperationalError("UPDATE users", {}, Exception("database is locked"))

    monkeypatch.setattr(db_session, "commit", failing_commit)
    assert client.get(f"{API}/members", headers=world["h1"]).status_code == 200
    assert client.post(f"{API}/auth/login", json={"email": "rossi@example.com", "password": PW}).status_code == 200
    monkeypatch.setattr(db_session, "commit", real_commit)


@ON_BOTH_DIALECTS
def test_the_last_access_refresh_leaves_updated_at_alone(client, world, db_session):
    user = db_session.query(User).filter(User.email == "rossi@example.com").one()
    user.last_login_at = None
    db_session.commit()
    before = user.updated_at
    assert client.get(f"{API}/members", headers=world["h1"]).status_code == 200
    db_session.refresh(user)
    assert user.last_login_at is not None and user.updated_at == before



@ON_BOTH_DIALECTS
def test_overview_is_cached_for_a_few_seconds_and_says_when_it_was_made(client, world, admin_headers, monkeypatch):
    monkeypatch.setattr(admin_stats, "OVERVIEW_CACHE_SECONDS", 30)
    first = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    _plan(client, world["h2"], _today().isoformat(), "Cached")
    again = client.get(f"{API}/admin/overview", headers=admin_headers).json()
    assert again == first and again["dishes"] == 2  # the new dish is not there yet
    assert client.get(f"{API}/admin/households", headers=admin_headers).json()["items"][1]["dishes"] == 1  # list is live
    admin_stats.clear_cache()
    assert client.get(f"{API}/admin/overview", headers=admin_headers).json()["dishes"] == 3


@ON_BOTH_DIALECTS
def test_the_statistics_routes_are_rate_limited_per_ip(client, admin_headers):
    from app.core.rate_limit import ADMIN_API_LIMIT_PER_MINUTE
    codes = [client.get(f"{API}/admin/overview", headers=admin_headers).status_code
             for _ in range(ADMIN_API_LIMIT_PER_MINUTE + 1)]
    assert set(codes[:-1]) == {200} and codes[-1] == 429
