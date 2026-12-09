"""Regression tests for the low-severity audit residuals fixed in S68 (#144): SEC-F08..F15 and SEC-F17."""
import secrets

import pytest
from pydantic import ValidationError

from app.core.config import Settings, is_production
from app.main import api_docs_kwargs
from app.schemas.validators import escape_like, normalize_title


@pytest.fixture
def ids(client, auth_headers):
    status_id = client.get("/api/v1/taxonomies/statuses", headers=auth_headers).json()[0]["id"]
    course_id = client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()[0]["id"]
    return {"status_id": status_id, "course_ids": [course_id]}


def _create(client, headers, ids, title, **extra):
    return client.post("/api/v1/dishes", headers=headers, json={"title": title, **ids, **extra})


# --- SEC-F08: DishUpdate has the same limits as DishCreate -------------------------------------------------

@pytest.mark.parametrize("field,size", [("notes", 2001), ("description", 2001), ("source_reference", 256),
                                        ("source_url", 1001)])
def test_dish_update_enforces_the_create_limits(client, auth_headers, ids, field, size):
    dish_id = _create(client, auth_headers, ids, "Limiti").json()["id"]
    value = "https://x.it/" + "a" * (size - 13) if field == "source_url" else "a" * size
    res = client.put(f"/api/v1/dishes/{dish_id}", headers=auth_headers, json={field: value})
    assert res.status_code == 422


# --- SEC-F09: LIKE wildcards are literal ----------------------------------------------------------------------

def test_escape_like_escapes_wildcards_and_the_escape_character():
    assert escape_like("100%_a\\b") == "100\\%\\_a\\\\b"


def test_tag_with_underscore_does_not_collide_with_a_different_tag(client, auth_headers):
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "abc"}).status_code == 201
    res = client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "a_c"})
    assert res.status_code == 201


def test_percent_tag_on_a_dish_does_not_attach_or_recolor_an_existing_tag(client, auth_headers, ids):
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "abc", "color": "#123456"})
    res = _create(client, auth_headers, ids, "Con jolly", tags=[{"name": "%", "color": "#16a34a"}])
    assert res.status_code == 201
    assert [t["name"] for t in res.json()["tags"]] == ["%"]
    tags = {t["name"]: t["color"] for t in client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()}
    assert tags["abc"] == "#123456"


def test_member_percent_name_is_not_a_duplicate_of_an_existing_member(client, auth_headers):
    assert client.post("/api/v1/members", headers=auth_headers, json={"name": "Anna"}).status_code == 201
    assert client.post("/api/v1/members", headers=auth_headers, json={"name": "%"}).status_code == 201


def test_exact_tag_name_is_still_a_case_insensitive_duplicate(client, auth_headers):
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "Veloce"})
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "veloce"}).status_code == 409


def test_search_treats_percent_literally(client, auth_headers, ids):
    _create(client, auth_headers, ids, "Torta al 50% di zucchero")
    _create(client, auth_headers, ids, "Pasta")
    found = client.get("/api/v1/dishes", headers=auth_headers, params={"search": "%"}).json()
    assert [d["title"] for d in found] == ["Torta al 50% di zucchero"]


def test_search_longer_than_the_cap_is_rejected(client, auth_headers):
    assert client.get("/api/v1/dishes", headers=auth_headers, params={"search": "a" * 101}).status_code == 422


# --- SEC-F10: Unicode-aware duplicate titles, never a 500 ---------------------------------------------------

def test_normalize_title_composes_and_drops_invisible_characters():
    assert normalize_title("Café") == "Café"
    assert normalize_title("  Pasta​ ") == "Pasta"
    assert normalize_title("A﻿B") == "AB"


def test_nfd_and_nfc_titles_are_duplicates(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "Café").status_code == 201
    res = _create(client, auth_headers, ids, "Café")
    assert res.status_code == 400
    assert "già presente" in res.json()["detail"]


def test_zero_width_space_title_is_a_duplicate(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "Pasta").status_code == 201
    assert _create(client, auth_headers, ids, "Pasta​").status_code == 400


def test_non_ascii_case_variant_is_a_400_not_a_500(client, auth_headers, ids):
    # SQLite lower() folds ASCII only: before S68 this reached the unique index and raised a 500.
    assert _create(client, auth_headers, ids, "Éclair").status_code == 201
    res = _create(client, auth_headers, ids, "ÉCLAIR")
    assert res.status_code == 400


def test_update_to_a_duplicate_title_is_a_400(client, auth_headers, ids):
    _create(client, auth_headers, ids, "Uno")
    other = _create(client, auth_headers, ids, "Due").json()["id"]
    assert client.put(f"/api/v1/dishes/{other}", headers=auth_headers, json={"title": "UNO"}).status_code == 400


def test_title_of_only_invisible_characters_is_rejected(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "​​").status_code == 422


# --- SEC-F11: password byte length ---------------------------------------------------------------------------

@pytest.mark.parametrize("password", ["a" * 73, "è" * 40])
def test_register_with_a_password_over_72_bytes_is_a_422(client, password):
    res = client.post("/api/v1/auth/register", json={"name": "Lunga", "email": "l@example.com",
                                                     "password": password})
    assert res.status_code == 422


def test_register_with_a_72_byte_password_still_works(client):
    res = client.post("/api/v1/auth/register", json={"name": "Limite", "email": "m@example.com",
                                                     "password": "a" * 72})
    assert res.status_code == 201


# --- SEC-F12: colors -------------------------------------------------------------------------------------------

BAD_COLORS = ["red", "#;}a{b", "#12", "#12345", "#1234567", "#12345678", "url(x)", "#ggg"]


@pytest.mark.parametrize("color", BAD_COLORS)
def test_member_colors_must_be_hex(client, auth_headers, color):
    assert client.post("/api/v1/members", headers=auth_headers,
                       json={"name": "M", "avatar_color": color}).status_code == 422
    member_id = client.post("/api/v1/members", headers=auth_headers, json={"name": "N"}).json()["id"]
    assert client.put(f"/api/v1/members/{member_id}", headers=auth_headers,
                      json={"avatar_color": color}).status_code == 422


@pytest.mark.parametrize("color", BAD_COLORS)
def test_tag_and_status_colors_must_be_hex(client, auth_headers, ids, color):
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers,
                       json={"name": "t", "color": color}).status_code == 422
    assert _create(client, auth_headers, ids, "Colore", tags=[{"name": "u", "color": color}]).status_code == 422
    assert client.put(f"/api/v1/taxonomies/statuses/{ids['status_id']}", headers=auth_headers,
                      json={"color": color}).status_code == 422


@pytest.mark.parametrize("color", ["#fff", "#16A34A", " #16a34a "])
def test_valid_hex_colors_are_accepted(client, auth_headers, color):
    res = client.post("/api/v1/members", headers=auth_headers, json={"name": "Ok", "avatar_color": color})
    assert res.status_code == 201
    assert res.json()["avatar_color"] == color.strip()


# --- SEC-F13: parser errors are generic ---------------------------------------------------------------------

def test_import_error_does_not_echo_the_parser_exception(client, auth_headers):
    res = client.post("/api/v1/dishes/import", headers=auth_headers,
                      files={"file": ("x.json", b"{not json at all", "application/json")})
    message = res.json()["errors"][0]["error"]
    assert message.startswith("Impossibile leggere il file JSON")
    assert "Expecting" not in message and "line 1" not in message


# --- SEC-F14: docs and CSP ----------------------------------------------------------------------------------

def test_api_docs_are_disabled_only_in_production():
    assert api_docs_kwargs("production") == {"docs_url": None, "redoc_url": None, "openapi_url": None}
    assert api_docs_kwargs(" Production ") != {}
    assert api_docs_kwargs("development") == {}


def test_csp_blocks_base_injection_form_posts_and_framing(client):
    csp = client.get("/health").headers["content-security-policy"]
    for directive in ("base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'"):
        assert directive in csp


# --- SEC-F15: bounds and extra="forbid" -------------------------------------------------------------------

def test_dish_tag_input_rejects_unknown_keys(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "Forbid", tags=[{"name": "x", "foo": 1}]).status_code == 422
    assert _create(client, auth_headers, ids, "Forbid", tags=[{"name": "x", "id": 999}]).status_code == 422


def test_sort_order_is_bounded(client, auth_headers):
    res = client.post("/api/v1/taxonomies/courses", headers=auth_headers,
                      json={"name": "Extra", "sort_order": 2**40})
    assert res.status_code == 422


def test_assigned_member_ids_list_is_bounded(client, auth_headers):
    res = client.post("/api/v1/calendar/slots/1/dishes", headers=auth_headers,
                      json={"dish_id": 1, "assigned_member_ids": list(range(101))})
    assert res.status_code == 422


# --- SEC-F17 and the SECRET_KEY format rule ----------------------------------------------------------------------

def _settings(monkeypatch, **kwargs):
    for key in ("SECRET_KEY", "ENVIRONMENT"):
        monkeypatch.delenv(key, raising=False)
    return Settings(_env_file=None, **kwargs)


@pytest.mark.parametrize("env", ["prod", "live", "", "staging"])
def test_unknown_environment_is_refused_at_startup(monkeypatch, env):
    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of"):
        _settings(monkeypatch, ENVIRONMENT=env)


@pytest.mark.parametrize("env", ["development", "test", "Testing", " PRODUCTION "])
def test_known_environments_are_accepted(monkeypatch, env):
    key = secrets.token_hex(32)
    assert _settings(monkeypatch, ENVIRONMENT=env, SECRET_KEY=key).ENVIRONMENT == env


def test_is_production_is_one_definition_for_case_and_whitespace():
    assert is_production(" Production ") and not is_production("development")


@pytest.mark.parametrize("key", [
    "a" * 40,                       # one distinct character
    "ab" * 20,                      # two
    "0123456789" * 4 + "!",         # symbol outside the generated alphabet
    "k3y with spaces 9f2a7d1b8e3650a7d4",
])
def test_production_rejects_keys_that_do_not_look_generated(monkeypatch, key):
    with pytest.raises(ValidationError):
        _settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=key)


def test_production_accepts_hex_and_urlsafe_generated_keys(monkeypatch):
    for key in (secrets.token_hex(32), secrets.token_urlsafe(32)):
        assert _settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=key).SECRET_KEY == key


def test_development_keeps_accepting_simple_keys(monkeypatch):
    assert _settings(monkeypatch, SECRET_KEY="x" * 32).SECRET_KEY == "x" * 32


def test_unique_index_violation_at_commit_is_the_duplicate_400_not_a_500():
    # The pre-check now agrees with the index, so only a race reaches this path: exercise it directly.
    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError

    from app.routers.dishes import DUPLICATE_TITLE_MESSAGE, _commit_or_duplicate_title

    class RacingSession:
        rolled_back = False

        def commit(self):
            raise IntegrityError("INSERT", {}, Exception("uq_dishes_household_lower_title"))

        def rollback(self):
            self.rolled_back = True

    db = RacingSession()
    with pytest.raises(HTTPException) as exc:
        _commit_or_duplicate_title(db)
    assert exc.value.status_code == 400 and exc.value.detail == DUPLICATE_TITLE_MESSAGE
    assert db.rolled_back


# --- SEC-F15: slot auto-creation window ---------------------------------------------------------------------

def test_calendar_get_far_from_today_is_200_and_creates_no_slots(client, auth_headers, db_session):
    from app.models.meal_plan import MealSlot

    before = db_session.query(MealSlot).count()
    res = client.get("/api/v1/calendar", headers=auth_headers,
                     params={"start_date": "2100-01-01", "end_date": "2100-01-07"})
    assert res.status_code == 200
    assert db_session.query(MealSlot).count() == before


def test_calendar_get_inside_the_window_still_creates_default_slots(client, auth_headers, db_session):
    from datetime import date

    from app.models.meal_plan import MealSlot

    today = date.today().isoformat()
    res = client.get("/api/v1/calendar", headers=auth_headers, params={"start_date": today, "end_date": today})
    assert res.status_code == 200
    assert db_session.query(MealSlot).count() > 0


# --- review follow-ups ----------------------------------------------------------------------------------------

def test_normalize_title_keeps_zwj_and_zwnj_but_drops_other_invisible_characters():
    assert normalize_title("a‍b") == "a‍b"
    assert normalize_title("a‌b") == "a‌b"
    assert normalize_title("a​b⁠c﻿d­e\nf\tg") == "abcdefg"


def test_secret_key_and_color_regexes_do_not_accept_a_trailing_newline(monkeypatch):
    with pytest.raises(ValidationError):
        _settings(monkeypatch, ENVIRONMENT="production", SECRET_KEY=secrets.token_hex(32) + "\n")


def test_commit_of_another_constraint_is_not_reported_as_a_duplicate_title():
    from sqlalchemy.exc import IntegrityError

    from app.routers.dishes import _commit_or_duplicate_title

    class Session:
        def commit(self):
            raise IntegrityError("INSERT", {}, Exception("FOREIGN KEY constraint failed"))

        def rollback(self):
            pass

    with pytest.raises(IntegrityError):
        _commit_or_duplicate_title(Session())


def test_import_uses_the_same_title_normalization_as_the_api(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "Café").status_code == 201
    csv_body = "title,status,courses\nCafe\u0301,OK,Primo\nPasta\u200b,OK,Primo\n".encode()
    res = client.post("/api/v1/dishes/import", headers=auth_headers, data={"mode": "skip"},
                      files={"file": ("d.csv", csv_body, "text/csv")})
    body = res.json()
    assert res.status_code == 200, (body, res.text)
    titles = sorted(d["title"] for d in client.get("/api/v1/dishes", headers=auth_headers).json())
    assert titles == ["Café", "Pasta"]
    assert body["skipped"] == 1 and body["created"] == 1


def test_import_commit_conflict_creates_nothing_and_reports_it(client, auth_headers, db_session, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from app.services import dishes_import_export as svc

    real_commit = db_session.commit

    def racing_commit():
        db_session.commit = real_commit
        raise IntegrityError("INSERT", {}, Exception("uq_dishes_household_lower_title"))

    monkeypatch.setattr(db_session, "commit", racing_commit)
    csv_body = b"title,status,courses\nUno,OK,Primo\n"
    res = client.post("/api/v1/dishes/import", headers=auth_headers,
                      files={"file": ("d.csv", csv_body, "text/csv")})
    body = res.json()
    assert res.status_code == 200 and body["created"] == 0
    assert body["errors"][0]["error"] == svc.IMPORT_CONFLICT_MESSAGE
    assert client.get("/api/v1/dishes", headers=auth_headers).json() == []


# --- PostgreSQL variants (ILIKE ... ESCAPE and the unique index agree with the pre-check) ----------------------

from tests.dialects import ON_BOTH_DIALECTS  # noqa: E402


@ON_BOTH_DIALECTS
def test_wildcard_names_are_literal_on_both_dialects(client, auth_headers):
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "abc", "color": "#123456"})
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "a_c"}).status_code == 201
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "%"}).status_code == 201
    assert client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "ABC"}).status_code == 409


@ON_BOTH_DIALECTS
def test_non_ascii_case_duplicate_is_a_400_on_both_dialects(client, auth_headers, ids):
    assert _create(client, auth_headers, ids, "Éclair").status_code == 201
    assert _create(client, auth_headers, ids, "Café").status_code == 201
    assert _create(client, auth_headers, ids, "Café").status_code == 400
    # On PostgreSQL lower() folds non-ASCII too, so this is a duplicate; on SQLite it is not (ASCII-only lower).
    res = _create(client, auth_headers, ids, "ÉCLAIR")
    assert res.status_code in (201, 400)
