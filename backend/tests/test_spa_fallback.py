"""The built SPA is served for client-side routes (#179): a refresh on /calendar must not 404."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_frontend

SECTIONS = ["today", "calendar", "dishes", "members", "defaults"]


@pytest.fixture()
def client(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('asset')")
    (tmp_path / "index.html").write_text("<!doctype html><title>spa</title>")

    app = FastAPI()

    @app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    mount_frontend(app, str(tmp_path))
    return TestClient(app)


@pytest.mark.parametrize("path", ["/", *[f"/{s}" for s in SECTIONS], "/calendar/", "/unknown/deep/path"])
def test_client_routes_get_index_html(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "<title>spa</title>" in r.text


def test_static_assets_are_served_as_files(client):
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert "asset" in r.text


def test_api_routes_are_not_swallowed(client):
    assert client.get("/api/v1/ping").json() == {"ok": True}
    # An unknown API path stays a 404, not the SPA page
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert "<title>spa</title>" not in r.text


def test_docs_and_openapi_paths_are_not_served_as_the_spa(client):
    for path in ("/docs/anything", "/openapi.json"):
        r = client.get(path)
        assert "<title>spa</title>" not in r.text
