"""S33 / #11: weekly default attendance (apply-and-overwrite model).

Defaults are stored as default absences per (member, weekday, meal type) and copied into `attendances`
on explicit request. Compatibility evaluation is not involved at all.
"""
from datetime import date, timedelta

API = "/api/v1"
MONDAY = date(2026, 11, 2)  # weekday() == 0
SUNDAY = MONDAY + timedelta(days=6)


def _members(client, h, *names):
    return {n: client.post(f"{API}/members", headers=h, json={"name": n}).json()["id"] for n in names}


def _meal_types(client, h):
    return {m["code"]: m for m in client.get(f"{API}/taxonomies/meal-types", headers=h).json()}


def _put_defaults(client, h, absences):
    return client.put(f"{API}/attendance/defaults", headers=h, json={"absences": absences})


def _apply(client, h, start=MONDAY, end=SUNDAY):
    return client.post(f"{API}/attendance/apply-defaults", headers=h,
                       json={"start_date": start.isoformat(), "end_date": end.isoformat()})


def _matrix(client, h, start=MONDAY, end=SUNDAY):
    res = client.get(f"{API}/attendance?start_date={start}&end_date={end}", headers=h)
    assert res.status_code == 200, res.text
    return res.json()


def _absent(slot):
    return {m["member_id"] for m in slot["members"] if not m["is_attending"]}


def _slot(matrix, d, meal_type_id):
    return next(s for s in matrix if s["date"] == d.isoformat() and s["meal_type_id"] == meal_type_id)


def _entry(member_id, weekday, meal_type_id):
    return {"member_id": member_id, "weekday": weekday, "meal_type_id": meal_type_id}


# --- AC3: persistence, empty by default ---------------------------------------------------------------------

def test_empty_defaults_lists_active_meal_types_only(client, auth_headers):
    res = client.get(f"{API}/attendance/defaults", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["absences"] == []
    assert [m["code"] for m in body["meal_types"]] == ["lunch", "dinner"]


def test_put_then_get_roundtrip_and_replace(client, auth_headers):
    ids = _members(client, auth_headers, "Papa", "Leo")
    mt = _meal_types(client, auth_headers)
    lunch, dinner = mt["lunch"]["id"], mt["dinner"]["id"]
    res = _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch), _entry(ids["Papa"], 4, dinner)])
    assert res.status_code == 200, res.text
    got = client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"]
    assert {(a["member_id"], a["weekday"], a["meal_type_id"]) for a in got} == {
        (ids["Leo"], 0, lunch), (ids["Papa"], 4, dinner)}

    # PUT replaces the whole grid; duplicates are tolerated
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 2, dinner), _entry(ids["Leo"], 2, dinner)])
    got = client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"]
    assert [(a["member_id"], a["weekday"], a["meal_type_id"]) for a in got] == [(ids["Leo"], 2, dinner)]

    _put_defaults(client, auth_headers, [])
    assert client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"] == []


def test_put_validation(client, auth_headers):
    ids = _members(client, auth_headers, "Papa")
    mt = _meal_types(client, auth_headers)
    lunch = mt["lunch"]["id"]
    assert _put_defaults(client, auth_headers, [_entry(ids["Papa"], 7, lunch)]).status_code == 422
    assert _put_defaults(client, auth_headers, [_entry(ids["Papa"], -1, lunch)]).status_code == 422
    # AC4: non default-active meal type rejected
    assert _put_defaults(client, auth_headers, [_entry(ids["Papa"], 0, mt["brunch"]["id"])]).status_code == 400
    assert _put_defaults(client, auth_headers, [_entry(ids["Papa"], 0, 99999)]).status_code == 400
    assert _put_defaults(client, auth_headers, [_entry(99999, 0, lunch)]).status_code == 404
    res = client.put(f"{API}/attendance/defaults", headers=auth_headers, json={"absences": [], "x": 1})
    assert res.status_code == 422
    # a failed PUT leaves the stored grid untouched
    _put_defaults(client, auth_headers, [_entry(ids["Papa"], 0, lunch)])
    _put_defaults(client, auth_headers, [_entry(ids["Papa"], 0, lunch), _entry(99999, 1, lunch)])
    assert len(client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"]) == 1


def test_removing_a_member_removes_its_default_rows(client, auth_headers):
    ids = _members(client, auth_headers, "Papa", "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch), _entry(ids["Papa"], 1, lunch)])
    assert client.delete(f"{API}/members/{ids['Leo']}", headers=auth_headers).status_code == 204
    got = client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"]
    assert [a["member_id"] for a in got] == [ids["Papa"]]


# --- AC5/8/9/10: apply ---------------------------------------------------------------------------------------

def test_apply_creates_slots_and_copies_defaults(client, auth_headers):
    ids = _members(client, auth_headers, "Papa", "Leo")
    mt = _meal_types(client, auth_headers)
    lunch, dinner = mt["lunch"]["id"], mt["dinner"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch), _entry(ids["Papa"], 6, dinner)])

    res = _apply(client, auth_headers)  # no slot exists yet: past/any range allowed (AC10)
    assert res.status_code == 200, res.text
    assert len(res.json()) == 14

    matrix = _matrix(client, auth_headers)
    assert len(matrix) == 14
    assert _absent(_slot(matrix, MONDAY, lunch)) == {ids["Leo"]}
    assert _absent(_slot(matrix, MONDAY, dinner)) == set()
    assert _absent(_slot(matrix, SUNDAY, dinner)) == {ids["Papa"]}
    assert _absent(_slot(matrix, SUNDAY, lunch)) == set()


def test_apply_overwrites_manual_absences_and_clears_them_when_default_is_present(client, auth_headers):
    ids = _members(client, auth_headers, "Papa", "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch)])
    _matrix(client, auth_headers)  # creates default slots
    slot = _slot(_matrix(client, auth_headers), MONDAY, lunch)
    tuesday = _slot(_matrix(client, auth_headers), MONDAY + timedelta(days=1), lunch)
    # manual: Papa absent Monday lunch (not in defaults), Leo absent Tuesday lunch
    client.put(f"{API}/attendance/{slot['meal_slot_id']}/members/{ids['Papa']}", headers=auth_headers, json={"is_attending": False})
    client.put(f"{API}/attendance/{tuesday['meal_slot_id']}/members/{ids['Leo']}", headers=auth_headers, json={"is_attending": False})

    assert _apply(client, auth_headers).status_code == 200
    matrix = _matrix(client, auth_headers)
    assert _absent(_slot(matrix, MONDAY, lunch)) == {ids["Leo"]}  # Papa's manual absence overwritten
    assert _absent(_slot(matrix, MONDAY + timedelta(days=1), lunch)) == set()  # Leo's manual absence cleared


def test_apply_fills_missing_default_slots_even_when_the_day_has_other_slots(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    mt = _meal_types(client, auth_headers)
    lunch, dinner = mt["lunch"]["id"], mt["dinner"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, dinner)])
    # Monday has only a manual brunch slot: the calendar helper would not create lunch/dinner
    created = client.post(f"{API}/calendar/slots", headers=auth_headers,
                          json={"date": MONDAY.isoformat(), "meal_type_id": mt["brunch"]["id"]})
    assert created.status_code == 201, created.text

    assert _apply(client, auth_headers, MONDAY, MONDAY).status_code == 200
    matrix = _matrix(client, auth_headers, MONDAY, MONDAY)
    assert {s["meal_type_id"] for s in matrix} == {lunch, dinner, mt["brunch"]["id"]}
    assert _absent(_slot(matrix, MONDAY, dinner)) == {ids["Leo"]}


def test_apply_is_idempotent_and_does_not_duplicate_slots(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch)])
    _apply(client, auth_headers)
    assert _apply(client, auth_headers).status_code == 200
    matrix = _matrix(client, auth_headers)
    assert len(matrix) == 14
    assert _absent(_slot(matrix, MONDAY, lunch)) == {ids["Leo"]}


def test_apply_never_touches_non_default_meal_types(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    mt = _meal_types(client, auth_headers)
    brunch = mt["brunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, mt["lunch"]["id"])])
    slot = client.post(f"{API}/calendar/slots", headers=auth_headers,
                       json={"date": MONDAY.isoformat(), "meal_type_id": brunch}).json()
    client.put(f"{API}/attendance/{slot['id']}/members/{ids['Leo']}", headers=auth_headers, json={"is_attending": False})

    _apply(client, auth_headers, MONDAY, MONDAY)
    assert _absent(_slot(_matrix(client, auth_headers, MONDAY, MONDAY), MONDAY, brunch)) == {ids["Leo"]}


def test_apply_without_saved_defaults_makes_everybody_present(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _matrix(client, auth_headers)
    slot = _slot(_matrix(client, auth_headers), MONDAY, lunch)
    client.put(f"{API}/attendance/{slot['meal_slot_id']}/members/{ids['Leo']}", headers=auth_headers, json={"is_attending": False})
    _apply(client, auth_headers)
    assert _absent(_slot(_matrix(client, auth_headers), MONDAY, lunch)) == set()


def test_apply_range_validation(client, auth_headers):
    assert _apply(client, auth_headers, SUNDAY, MONDAY).status_code == 400
    assert _apply(client, auth_headers, MONDAY, MONDAY + timedelta(days=32)).status_code == 400
    assert _apply(client, auth_headers, MONDAY, MONDAY + timedelta(days=31)).status_code == 200  # boundary: 32 days
    res = client.post(f"{API}/attendance/apply-defaults", headers=auth_headers,
                      json={"start_date": MONDAY.isoformat(), "end_date": MONDAY.isoformat(), "x": 1})
    assert res.status_code == 422


def test_applied_absence_feeds_the_calendar_headcount(client, auth_headers):
    """AC11: the calendar (and so compatibility) sees the copied rows without any change to it."""
    ids = _members(client, auth_headers, "Papa", "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch)])
    _apply(client, auth_headers)
    cal = client.get(f"{API}/calendar?start_date={MONDAY}&end_date={MONDAY}", headers=auth_headers).json()
    slot = next(s for s in cal if s["meal_type"]["id"] == lunch)
    assert slot["attendee_count"] == 2  # + the owner's own member created by register (S35)
    assert slot["absent_member_ids"] == [ids["Leo"]]


# --- AC6: preview --------------------------------------------------------------------------------------------

def _preview(client, h, start=MONDAY, end=SUNDAY):
    return client.get(f"{API}/attendance/defaults/preview?start_date={start}&end_date={end}", headers=h)


def test_preview_empty_when_nothing_recorded_and_no_defaults(client, auth_headers):
    _members(client, auth_headers, "Papa")
    assert _preview(client, auth_headers).json() == {"has_existing_absences": False, "rows": []}


def test_preview_shows_current_and_resulting_absences_of_default_meal_types_only(client, auth_headers):
    ids = _members(client, auth_headers, "Papa", "Leo")
    mt = _meal_types(client, auth_headers)
    lunch, dinner = mt["lunch"]["id"], mt["dinner"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch), _entry(ids["Papa"], 2, dinner)])
    _apply(client, auth_headers)  # create slots; defaults now recorded
    slot = _slot(_matrix(client, auth_headers), MONDAY, lunch)
    client.put(f"{API}/attendance/{slot['meal_slot_id']}/members/{ids['Papa']}", headers=auth_headers, json={"is_attending": False})
    brunch = client.post(f"{API}/calendar/slots", headers=auth_headers,
                         json={"date": MONDAY.isoformat(), "meal_type_id": mt["brunch"]["id"]}).json()
    client.put(f"{API}/attendance/{brunch['id']}/members/{ids['Papa']}", headers=auth_headers, json={"is_attending": False})

    res = _preview(client, auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["has_existing_absences"] is True
    by_key = {(r["date"], r["meal_type_id"]): r for r in body["rows"]}
    # Monday lunch: Leo (default) + Papa (manual) now; defaults would leave only Leo
    mon_lunch = by_key[(MONDAY.isoformat(), lunch)]
    assert [m["member_name"] for m in mon_lunch["current_absent"]] == ["Leo", "Papa"]
    assert [m["member_name"] for m in mon_lunch["default_absent"]] == ["Leo"]
    # Wednesday dinner already equals the defaults (recorded by the earlier apply): not listed
    assert ((MONDAY + timedelta(days=2)).isoformat(), dinner) not in by_key
    # only the changing default meal; nothing for the manual brunch
    assert len(body["rows"]) == 1


def test_preview_lists_nothing_when_applying_would_not_change_anything(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch)])
    _apply(client, auth_headers)
    assert _preview(client, auth_headers).json() == {"has_existing_absences": True, "rows": []}


def test_preview_includes_meals_without_slot_where_defaults_would_apply(client, auth_headers):
    ids = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 4, lunch)])
    body = _preview(client, auth_headers).json()
    assert body["has_existing_absences"] is False  # nothing recorded: apply would not ask for confirmation
    assert [(r["date"], r["current_absent"], [m["member_id"] for m in r["default_absent"]]) for r in body["rows"]] == [
        ((MONDAY + timedelta(days=4)).isoformat(), [], [ids["Leo"]])]


def test_preview_range_validation(client, auth_headers):
    assert _preview(client, auth_headers, SUNDAY, MONDAY).status_code == 400
    assert _preview(client, auth_headers, MONDAY, MONDAY + timedelta(days=32)).status_code == 400


# --- AC12: tenant isolation ---------------------------------------------------------------------------------

def _household_b(client):
    res = client.post(f"{API}/auth/register", json={"name": "Famiglia B", "email": "b@example.com", "password": "Password123!"})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_tenant_isolation(client, auth_headers):
    ids_a = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids_a["Leo"], 0, lunch)])
    _apply(client, auth_headers)

    hb = _household_b(client)
    ids_b = _members(client, hb, "Zoe")
    assert client.get(f"{API}/attendance/defaults", headers=hb).json()["absences"] == []
    # B cannot use A's member
    assert _put_defaults(client, hb, [_entry(ids_a["Leo"], 0, lunch)]).status_code == 404
    # B's own PUT/apply never alters A
    _put_defaults(client, hb, [_entry(ids_b["Zoe"], 0, lunch)])
    _apply(client, hb)
    a_defaults = client.get(f"{API}/attendance/defaults", headers=auth_headers).json()["absences"]
    assert [(x["member_id"], x["weekday"]) for x in a_defaults] == [(ids_a["Leo"], 0)]
    assert _absent(_slot(_matrix(client, auth_headers), MONDAY, lunch)) == {ids_a["Leo"]}
    # a manual absence on Tuesday lunch makes each household's preview non-empty (it differs from the defaults)
    tuesday = MONDAY + timedelta(days=1)
    for h, member_id in ((auth_headers, ids_a["Leo"]), (hb, ids_b["Zoe"])):
        slot = _slot(_matrix(client, h), tuesday, lunch)
        client.put(f"{API}/attendance/{slot['meal_slot_id']}/members/{member_id}", headers=h, json={"is_attending": False})
    preview_b = _preview(client, hb).json()
    assert {m["member_id"] for r in preview_b["rows"] for m in r["current_absent"] + r["default_absent"]} == {ids_b["Zoe"]}
    preview_a = _preview(client, auth_headers).json()
    assert {m["member_id"] for r in preview_a["rows"] for m in r["current_absent"] + r["default_absent"]} == {ids_a["Leo"]}


def test_endpoints_require_auth(client):
    assert client.get(f"{API}/attendance/defaults").status_code in (401, 403)
    assert client.put(f"{API}/attendance/defaults", json={"absences": []}).status_code in (401, 403)
    assert client.post(f"{API}/attendance/apply-defaults",
                       json={"start_date": MONDAY.isoformat(), "end_date": MONDAY.isoformat()}).status_code in (401, 403)


def test_apply_response_matches_the_attendance_matrix(client, auth_headers):
    """The batched response of apply must equal what GET /attendance reports for the same range."""
    ids = _members(client, auth_headers, "Papa", "Leo")
    mt = _meal_types(client, auth_headers)
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, mt["lunch"]["id"]), _entry(ids["Papa"], 3, mt["dinner"]["id"])])
    applied = _apply(client, auth_headers).json()
    assert applied == _matrix(client, auth_headers)


def test_concurrent_slot_creation_returns_409_and_writes_nothing(client, auth_headers, monkeypatch):
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    ids = _members(client, auth_headers, "Leo")
    lunch = _meal_types(client, auth_headers)["lunch"]["id"]
    _put_defaults(client, auth_headers, [_entry(ids["Leo"], 0, lunch)])

    def boom(self, *a, **kw):
        raise IntegrityError("INSERT", {}, Exception("uq_household_date_meal_type"))

    monkeypatch.setattr(Session, "flush", boom)
    res = _apply(client, auth_headers)
    assert res.status_code == 409
    monkeypatch.undo()
    assert _absent(_slot(_matrix(client, auth_headers, MONDAY, MONDAY), MONDAY, lunch)) == set()
