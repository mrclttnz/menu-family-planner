"""#59 / SEC-01: parametrized anti-IDOR sweep over every `/api/v1` route that takes a path parameter.

Routes are enumerated from the OpenAPI schema (FastAPI wraps included routers, so `app.routes` is not flat).
For each route, household B's token is used on household A's IDs and must get 404 (or 403). Routes with
several IDs are also tried with B's own IDs and ONE foreign ID (cross-tenant mix), so a child lookup that
forgot the household filter cannot hide behind a 404 on the parent. After the foreign call, household A's data
must be unchanged. A control call with B's own IDs and token on the same request must NOT be 404/403/422, so
a malformed request can never make the check pass vacuously.

A new route with path parameters that is not in `ROUTE_BODIES` (nor in `EXEMPT`, with a reason) fails
`test_every_id_route_is_covered`: add it to the registry, or justify it in `EXEMPT`.
"""
import re
from datetime import date

import pytest

from app.main import app

API = "/api/v1"

# (METHOD, path template) -> JSON body (callable of the ids dict) or None. Bodies are valid for A so that the
# control call gets past validation.
ROUTE_BODIES = {
    ("GET", "/members/{member_id}"): None,
    ("PUT", "/members/{member_id}"): lambda i: {"name": "Renamed"},
    ("DELETE", "/members/{member_id}"): None,
    ("PUT", "/taxonomies/statuses/{status_id}"): lambda i: {"custom_label": "Custom"},
    ("PUT", "/taxonomies/tags/{tag_id}"): lambda i: {"name": "Renamed"},
    ("DELETE", "/taxonomies/tags/{tag_id}"): None,
    ("GET", "/dishes/{dish_id}"): None,
    ("PUT", "/dishes/{dish_id}"): lambda i: {"title": "Renamed"},
    ("DELETE", "/dishes/{dish_id}"): None,
    ("PUT", "/dishes/{dish_id}/preferences/{member_id}"): lambda i: {"rating": "favorite"},
    ("GET", "/dishes/{dish_id}/notes"): None,
    ("DELETE", "/calendar/slots/{slot_id}"): None,
    ("PATCH", "/calendar/slots/{slot_id}/notes"): lambda i: {"notes": "n"},
    ("POST", "/calendar/slots/{slot_id}/dishes"): lambda i: {"dish_id": i["dish_id"]},
    ("PATCH", "/calendar/slots/{slot_id}/dishes/{dish_id}"): lambda i: {"notes": "n"},
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}"): None,
    ("POST", "/calendar/slots/{slot_id}/dishes/{dish_id}/notes"): lambda i: {"note": "n"},
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}/notes/{note_id}"): None,
    ("POST", "/calendar/slots/{slot_id}/dishes/{dish_id}/ratings"): lambda i: {"member_id": i["member_id"], "rating": "thumbs_up"},
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}/ratings/{member_id}"): None,
    ("PUT", "/attendance/{meal_slot_id}/members/{member_id}"): lambda i: {"is_attending": False},
}

# Path-parameter routes that are legitimately not tenant-scoped. (METHOD, path template) -> reason.
# (The SPA catch-all `/{full_path}` is outside /api/v1 and therefore outside this sweep.)
EXEMPT: dict[tuple[str, str], str] = {}

# Mixed-ID cases where a 200 is accepted: the DELETE is idempotent, scoped by the caller's own slot/assignment, so a
# foreign child ID simply matches nothing (no-op, nothing of A's is read or changed; the snapshot check below
# enforces it). (METHOD, path template, foreign key) -> reason.
IDEMPOTENT_NOOP = {
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}", "dish_id"): "removing an unassigned dish from own slot is a no-op by design",
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}/notes/{note_id}", "note_id"): "unknown note on own assignment is a no-op",
    ("DELETE", "/calendar/slots/{slot_id}/dishes/{dish_id}/ratings/{member_id}", "member_id"): "unknown rating on own assignment is a no-op",
}

# Path parameter name -> key in the ids dict built from household A's data.
PARAM_IDS = {
    "member_id": "member_id", "status_id": "status_id", "tag_id": "tag_id", "dish_id": "dish_id",
    "slot_id": "slot_id", "meal_slot_id": "slot_id", "note_id": "note_id",
}


def _api_id_routes():
    """(METHOD, template-without-prefix) for every /api/v1 operation that has path parameters."""
    found = []
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            if any(p["in"] == "path" for p in op.get("parameters", [])):
                found.append((method.upper(), path))
    return found


def _strip(path):
    return path[len(API):] if path.startswith(API) else path


API_ROUTES = [(m, _strip(p)) for m, p in _api_id_routes() if p.startswith(API)]


def _register(client, name, email):
    res = client.post(f"{API}/auth/register", json={"name": name, "email": email, "password": "Password123!"})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture
def household_b(client, auth_headers):
    return _register(client, "Famiglia B", "b@example.com")


def _world(client, h):
    """One of everything in the household behind headers `h`."""
    member = client.post(f"{API}/members", headers=h, json={"name": "Leo"}).json()
    status_id = client.get(f"{API}/taxonomies/statuses", headers=h).json()[0]["id"]
    course_id = client.get(f"{API}/taxonomies/courses", headers=h).json()[0]["id"]
    tag = client.post(f"{API}/taxonomies/tags", headers=h, json={"name": "veg"})
    assert tag.status_code == 201, tag.text
    dish = client.post(f"{API}/dishes", headers=h, json={"title": "Pasta", "status_id": status_id, "course_ids": [course_id]})
    assert dish.status_code == 201, dish.text
    today = date.today().isoformat()
    slots = client.get(f"{API}/calendar?start_date={today}&end_date={today}", headers=h).json()
    slot_id = next(s for s in slots if s["meal_type"]["code"] == "lunch")["id"]
    assigned = client.post(f"{API}/calendar/slots/{slot_id}/dishes", headers=h, json={"dish_id": dish.json()["id"]})
    assert assigned.status_code == 200, assigned.text
    note = client.post(f"{API}/calendar/slots/{slot_id}/dishes/{dish.json()['id']}/notes", headers=h, json={"note": "x"})
    assert note.status_code in (200, 201), note.text
    notes = [n for sd in note.json()["dishes"] for n in sd["notes_list"]]
    rating = client.post(f"{API}/calendar/slots/{slot_id}/dishes/{dish.json()['id']}/ratings", headers=h,
                         json={"member_id": member["id"], "rating": "thumbs_up"})
    assert rating.status_code == 200, rating.text
    return {"member_id": member["id"], "status_id": status_id, "tag_id": tag.json()["id"], "dish_id": dish.json()["id"],
            "slot_id": slot_id, "note_id": notes[-1]["id"]}


@pytest.fixture
def ids_a(client, auth_headers):
    return _world(client, auth_headers)


@pytest.fixture
def ids_b(client, household_b):
    return _world(client, household_b)


def _snapshot(client, h, ids):
    """Everything household A can read, to prove B's calls left it untouched."""
    today = date.today().isoformat()
    urls = [f"{API}/members", f"{API}/dishes", f"{API}/dishes/{ids['dish_id']}", f"{API}/dishes/{ids['dish_id']}/notes",
            f"{API}/taxonomies/tags", f"{API}/taxonomies/statuses",
            f"{API}/calendar?start_date={today}&end_date={today}", f"{API}/attendance?start_date={today}&end_date={today}"]
    out = {}
    for u in urls:
        res = client.get(u, headers=h)
        assert res.status_code == 200, (u, res.text)
        out[u] = res.json()
    return out


def _call(client, headers, method, template, ids):
    url = API + re.sub(r"\{(\w+)\}", lambda m: str(ids[PARAM_IDS[m.group(1)]]), template)
    body = ROUTE_BODIES[(method, template)]
    kwargs = {"json": body(ids)} if body else {}
    return client.request(method, url, headers=headers, **kwargs)


def test_every_id_route_is_covered():
    """Fails when a route with path parameters is added without an anti-IDOR rule (or an explained exemption)."""
    uncovered = [r for r in API_ROUTES if r not in ROUTE_BODIES and r not in EXEMPT]
    assert not uncovered, f"routes with path IDs not covered by ROUTE_BODIES/EXEMPT in {__file__}: {uncovered}"
    assert all(EXEMPT[k] for k in EXEMPT), "every exemption needs a reason"


def test_registry_has_no_stale_entries():
    known = set(API_ROUTES)
    assert not [r for r in ROUTE_BODIES if r not in known], "ROUTE_BODIES lists routes that no longer exist"


def _param_keys(template):
    return sorted({PARAM_IDS[m] for m in re.findall(r"\{(\w+)\}", template)})


def _cases():
    """(method, template, foreign key or None). None = every ID foreign; else B's IDs with just that key foreign."""
    out = []
    for m, t in ROUTE_BODIES:
        out.append((m, t, None))
        keys = _param_keys(t)
        if len(keys) > 1:
            out.extend((m, t, k) for k in keys)
    return out


@pytest.mark.parametrize("method,template,foreign_key", _cases())
def test_foreign_household_gets_404_on_every_id_route(client, auth_headers, household_b, ids_a, ids_b,
                                                      method, template, foreign_key):
    before = _snapshot(client, auth_headers, ids_a)
    ids = ids_a if foreign_key is None else {**ids_b, foreign_key: ids_a[foreign_key]}

    res_b = _call(client, household_b, method, template, ids)
    assert _snapshot(client, auth_headers, ids_a) == before, f"{method} {template}: household A's data changed"
    allowed = (200, 403, 404) if (method, template, foreign_key) in IDEMPOTENT_NOOP else (403, 404)
    assert res_b.status_code in allowed, (
        f"{method} {template} (foreign={foreign_key or 'all'}): household B got {res_b.status_code} {res_b.text[:200]}")

    # Control: B's own IDs as the owner must get past auth/validation/lookup (guards against a vacuous 404).
    res_own = _call(client, household_b, method, template, ids_b)
    assert res_own.status_code not in (401, 403, 404, 422), (
        f"{method} {template}: owner got {res_own.status_code} {res_own.text[:200]}")


def test_openapi_enumeration_misses_no_route():
    """OpenAPI skips `include_in_schema=False` routes: cross-check against the routers' own route lists."""
    real = set()
    for r in app.routes:
        if type(r).__name__ != "_IncludedRouter":
            continue
        prefix = r.include_context.prefix
        if not prefix.startswith(API):
            continue
        for route in r.original_router.routes:
            if "{" in route.path:
                real.update((m, _strip(prefix + route.path)) for m in route.methods - {"HEAD"})
    assert real == set(API_ROUTES), f"routes missing from the OpenAPI enumeration: {real - set(API_ROUTES)}"
