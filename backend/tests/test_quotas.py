"""#169 (follow-up of SEC-F21): per-household quotas on members, dishes and tags.

The limits are constants imported by name into each module, so the tests lower them where they are used: the
behaviour at the limit is what matters, not creating 5000 rows."""
import pytest

from app.core import quotas
from app.core.config import Settings, settings
from app.services import dishes_import_export as importer

API = "/api/v1"
HEADER = "title,description,notes,status,source_type,courses,tags,source_reference,source_url\n"


def _statuses_and_course(client, headers):
    status = next(s for s in client.get(f"{API}/taxonomies/statuses", headers=headers).json() if s["code"] == "to_try")
    course = next(c for c in client.get(f"{API}/taxonomies/courses", headers=headers).json() if c["name"] == "Primo")
    return status["id"], course["id"]


def _new_dish(client, headers, title):
    status_id, course_id = _statuses_and_course(client, headers)
    return client.post(f"{API}/dishes", headers=headers,
                       json={"title": title, "status_id": status_id, "course_ids": [course_id]})


def _import(client, headers, csv_text, mode="skip"):
    return client.post(f"{API}/dishes/import", headers=headers, data={"mode": mode},
                       files={"file": ("dishes.csv", csv_text.encode(), "text/csv")})


def test_the_default_limits_are_generous_for_a_family_and_the_messages_name_the_resource():
    assert (Settings().MAX_USERS_PER_HOUSEHOLD, Settings().MAX_MEMBERS_PER_HOUSEHOLD, Settings().MAX_DISHES_PER_HOUSEHOLD,
            Settings().MAX_TAGS_PER_HOUSEHOLD) == (50, 50, 5000, 500)
    assert Settings().MAX_DISHES_PER_HOUSEHOLD >= importer.MAX_IMPORT_ROWS
    assert "members" in quotas.MEMBER_LIMIT and "dishes" in quotas.DISH_LIMIT and "tags" in quotas.TAG_LIMIT


def test_the_limits_come_from_the_environment_and_must_be_at_least_one(monkeypatch):
    monkeypatch.setenv("MAX_USERS_PER_HOUSEHOLD", "7")
    monkeypatch.setenv("MAX_MEMBERS_PER_HOUSEHOLD", "12")
    monkeypatch.setenv("MAX_DISHES_PER_HOUSEHOLD", "300")
    monkeypatch.setenv("MAX_TAGS_PER_HOUSEHOLD", "40")
    configured = Settings()
    assert (configured.MAX_USERS_PER_HOUSEHOLD, configured.MAX_MEMBERS_PER_HOUSEHOLD, configured.MAX_DISHES_PER_HOUSEHOLD,
            configured.MAX_TAGS_PER_HOUSEHOLD) == (7, 12, 300, 40)
    for name in ("MAX_USERS_PER_HOUSEHOLD", "MAX_MEMBERS_PER_HOUSEHOLD", "MAX_DISHES_PER_HOUSEHOLD", "MAX_TAGS_PER_HOUSEHOLD"):
        monkeypatch.setenv(name, "0")
        with pytest.raises(ValueError, match=f"{name} must be >= 1"):
            Settings()
        monkeypatch.delenv(name)


def test_the_import_messages_report_the_configured_limit(monkeypatch):
    monkeypatch.setattr(settings, "MAX_DISHES_PER_HOUSEHOLD", 7)
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 9)
    assert "(7)" in quotas.dish_limit_import_message() and "(9)" in quotas.tag_limit_import_message()


def test_a_household_at_the_member_limit_cannot_add_members(client, auth_headers, monkeypatch):
    # The registration already created one member (the owner's).
    monkeypatch.setattr(settings, "MAX_MEMBERS_PER_HOUSEHOLD", 3)
    assert client.post(f"{API}/members", headers=auth_headers, json={"name": "Anna"}).status_code == 201
    assert client.post(f"{API}/members", headers=auth_headers, json={"name": "Luca"}).status_code == 201
    res = client.post(f"{API}/members", headers=auth_headers, json={"name": "Marta"})
    assert res.status_code == 409 and res.json()["detail"] == quotas.MEMBER_LIMIT
    names = [m["name"] for m in client.get(f"{API}/members", headers=auth_headers).json()]
    assert "Marta" not in names and len(names) == 3


def test_the_member_limit_is_per_household(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_MEMBERS_PER_HOUSEHOLD", 2)
    assert client.post(f"{API}/members", headers=auth_headers, json={"name": "Anna"}).status_code == 201
    assert client.post(f"{API}/members", headers=auth_headers, json={"name": "Luca"}).status_code == 409
    other = client.post(f"{API}/auth/register", json={"name": "Altri", "email": "altri@example.com", "password": "Password123!"})
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert client.post(f"{API}/members", headers=other_headers, json={"name": "Luca"}).status_code == 201


def test_editing_and_deleting_members_still_works_at_the_limit(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_MEMBERS_PER_HOUSEHOLD", 2)
    member_id = client.post(f"{API}/members", headers=auth_headers, json={"name": "Anna"}).json()["id"]
    assert client.put(f"{API}/members/{member_id}", headers=auth_headers, json={"name": "Anna Maria"}).status_code == 200
    assert client.delete(f"{API}/members/{member_id}", headers=auth_headers).status_code in (200, 204)
    assert client.post(f"{API}/members", headers=auth_headers, json={"name": "Luca"}).status_code == 201


def test_creating_a_user_with_a_new_member_counts_towards_the_member_limit(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_MEMBERS_PER_HOUSEHOLD", 1)
    res = client.post(f"{API}/users", headers=auth_headers, json={
        "email": "nuovo@example.com", "password": "Password123!", "role": "member", "new_member_name": "Nuovo"})
    assert res.status_code == 409 and res.json()["detail"] == quotas.MEMBER_LIMIT
    assert [u["email"] for u in client.get(f"{API}/users", headers=auth_headers).json()] == ["rossi@example.com"]


def test_a_household_at_the_dish_limit_cannot_create_dishes(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DISHES_PER_HOUSEHOLD", 2)
    assert _new_dish(client, auth_headers, "Pasta").status_code == 201
    assert _new_dish(client, auth_headers, "Risotto").status_code == 201
    res = _new_dish(client, auth_headers, "Lasagne")
    assert res.status_code == 409 and res.json()["detail"] == quotas.DISH_LIMIT
    assert len(client.get(f"{API}/dishes", headers=auth_headers).json()) == 2


def test_import_creates_dishes_up_to_the_limit_and_reports_the_rest(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DISHES_PER_HOUSEHOLD", 3)
    assert _new_dish(client, auth_headers, "Pasta").status_code == 201
    csv_text = HEADER + "".join(f"Piatto {n},,,Da provare,,Primo,,,\n" for n in range(1, 5))
    res = _import(client, auth_headers, csv_text)
    body = res.json()
    assert body["created"] == 2 and len(body["errors"]) == 2
    assert all(e["error"] == quotas.dish_limit_import_message() for e in body["errors"])
    titles = {d["title"] for d in client.get(f"{API}/dishes", headers=auth_headers).json()}
    assert titles == {"Pasta", "Piatto 1", "Piatto 2"}


def test_import_updates_existing_dishes_even_at_the_limit(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DISHES_PER_HOUSEHOLD", 1)
    assert _new_dish(client, auth_headers, "Pasta").status_code == 201
    res = _import(client, auth_headers, HEADER + "Pasta,Nuova descrizione,,Da provare,,Primo,,,\n", mode="update")
    assert res.json()["updated"] == 1 and res.json()["errors"] == []


def test_a_household_at_the_tag_limit_cannot_create_tags(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 2)
    assert client.post(f"{API}/taxonomies/tags", headers=auth_headers, json={"name": "veloce"}).status_code == 201
    assert client.post(f"{API}/taxonomies/tags", headers=auth_headers, json={"name": "estate"}).status_code == 201
    res = client.post(f"{API}/taxonomies/tags", headers=auth_headers, json={"name": "inverno"})
    assert res.status_code == 409 and res.json()["detail"] == quotas.TAG_LIMIT


def test_import_does_not_create_tags_past_the_limit_and_leaves_no_trace(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 2)
    csv_text = HEADER + "A,,,Da provare,,Primo,t1,,\n" + 'B,,,Da provare,,Primo,"t2,t3",,\n' + "C,,,Da provare,,Primo,t1,,\n"
    body = _import(client, auth_headers, csv_text).json()
    assert body["created"] == 2  # A (t1) and C (t1 again, no new tag); B would add t2 and t3: over the limit
    assert [e["error"] for e in body["errors"]] == [quotas.tag_limit_import_message()]
    tags = {t["name"] for t in client.get(f"{API}/taxonomies/tags", headers=auth_headers).json()}
    assert tags == {"t1"}


@pytest.mark.parametrize("path, body", [
    ("/members", {"name": "Anna"}),
    ("/taxonomies/tags", {"name": "veloce"}),
])
def test_below_the_limit_nothing_changes(client, auth_headers, path, body):
    assert client.post(f"{API}{path}", headers=auth_headers, json=body).status_code == 201


def _tagged_dish(client, headers, title, tags):
    status_id, course_id = _statuses_and_course(client, headers)
    return client.post(f"{API}/dishes", headers=headers, json={
        "title": title, "status_id": status_id, "course_ids": [course_id], "tags": [{"name": t} for t in tags]})


def _tag_names(client, headers):
    return {t["name"] for t in client.get(f"{API}/taxonomies/tags", headers=headers).json()}


def test_a_dish_cannot_create_tags_past_the_limit(client, auth_headers, monkeypatch):
    """The main way tags are created is the dish form: it must respect the tag quota too."""
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 2)
    assert _tagged_dish(client, auth_headers, "Pasta", ["veloce", "estate"]).status_code == 201
    res = _tagged_dish(client, auth_headers, "Risotto", ["inverno"])
    assert res.status_code == 409 and res.json()["detail"] == quotas.TAG_LIMIT
    assert _tag_names(client, auth_headers) == {"veloce", "estate"}
    assert [d["title"] for d in client.get(f"{API}/dishes", headers=auth_headers).json()] == ["Pasta"]


def test_existing_tags_can_still_be_attached_at_the_limit(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 2)
    assert _tagged_dish(client, auth_headers, "Pasta", ["veloce", "estate"]).status_code == 201
    res = _tagged_dish(client, auth_headers, "Risotto", ["VELOCE", "estate"])  # same tags, any case
    assert res.status_code == 201 and {t["name"] for t in res.json()["tags"]} == {"veloce", "estate"}


def test_updating_a_dish_cannot_create_tags_past_the_limit(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 1)
    dish = _tagged_dish(client, auth_headers, "Pasta", ["veloce"]).json()
    res = client.put(f"{API}/dishes/{dish['id']}", headers=auth_headers,
                     json={"tags": [{"name": "veloce"}, {"name": "estate"}]})
    assert res.status_code == 409 and res.json()["detail"] == quotas.TAG_LIMIT
    assert _tag_names(client, auth_headers) == {"veloce"}
    kept = client.get(f"{API}/dishes/{dish['id']}", headers=auth_headers).json()
    assert {t["name"] for t in kept["tags"]} == {"veloce"}  # the failed update changed nothing


def test_a_new_dish_at_the_limit_is_refused_also_in_update_mode(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DISHES_PER_HOUSEHOLD", 1)
    assert _new_dish(client, auth_headers, "Pasta").status_code == 201
    body = _import(client, auth_headers, HEADER + "Risotto,,,Da provare,,Primo,,,\n", mode="update").json()
    assert body["created"] == 0 and [e["error"] for e in body["errors"]] == [quotas.dish_limit_import_message()]


def test_an_update_row_that_would_add_tags_past_the_limit_is_refused(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_TAGS_PER_HOUSEHOLD", 1)
    assert _tagged_dish(client, auth_headers, "Pasta", ["veloce"]).status_code == 201
    body = _import(client, auth_headers, HEADER + 'Pasta,,,Da provare,,Primo,"veloce,estate",,\n', mode="update").json()
    assert body["updated"] == 0 and [e["error"] for e in body["errors"]] == [quotas.tag_limit_import_message()]
    assert _tag_names(client, auth_headers) == {"veloce"}
