import atexit
import os
import shutil
import tempfile
import uuid

# Isolation from the real database: this MUST run before any `app.*` import,
# because app.core.database builds its engine from settings.DATABASE_URL at import
# time and the app lifespan (create_all + migrations + seeding) runs against it.
# Environment variables take precedence over `.env` in pydantic-settings, so
# forcing the variable here also overrides a real URL set in `.env` or the shell.
_TEST_DB_DIR = tempfile.mkdtemp(prefix="menu-design-tests-")
atexit.register(shutil.rmtree, _TEST_DB_DIR, ignore_errors=True)
_TEST_DB_URL = f"sqlite:///{os.path.join(_TEST_DB_DIR, 'lifespan.db')}"
os.environ["DATABASE_URL"] = _TEST_DB_URL

from app.core.db_bootstrap import upgrade_database

# The app lifespan no longer creates the schema (Alembic, ADR-0001): migrate the throwaway DB to head,
# exactly like the container entrypoint does. Every test run therefore exercises the migrations.
upgrade_database()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.core.database import Base, get_db
from app.core.database import engine as app_engine
from app.main import app
from app.services.seed_defaults import seed_system_lookups

# Safety net: never run the suite if the app engine is not the throwaway test DB.
assert str(app_engine.url) == _TEST_DB_URL, (
    "Test isolation failed: app engine points to a non-test database"
)

# Speed (#61): bcrypt at the production cost (12) takes ~0.25 s per hash and dominated the suite (every
# `auth_headers` registers a household). Tests hash at the minimum cost instead; production is untouched
# (`test_production_bcrypt_cost_is_12_outside_the_test_suite` checks it in a fresh interpreter). The login dummy hash is rebuilt at the
# same cost, as in production, so unknown-email logins stay comparable to real ones.
from app.core import security as _security  # noqa: E402

_security.BCRYPT_ROUNDS = 4
_security._DUMMY_HASH = _security.hash_password("dummy-password-for-timing-equalization")

# Use in-memory SQLite for fast, isolated tests
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def _reset_auth_rate_limiter():
    """Limiter state is process-global: start every test with an empty window."""
    from app.core.rate_limit import account_limiter, admin_account_limiter, auth_limiter
    auth_limiter.reset()
    account_limiter.reset()
    admin_account_limiter.reset()
    from app.services import admin_stats
    admin_stats.clear_cache()  # the overview is cached per process: never carry it into the next test
    from app.services import invites
    invites._retry_not_before = None  # SEC-F35 backoff is process-global too
    yield
    auth_limiter.reset()
    account_limiter.reset()
    admin_account_limiter.reset()
    admin_stats.clear_cache()


@pytest.fixture(autouse=True)
def _auto_invite_code(request, monkeypatch):
    """S72: registration needs an invite code from the second household on. Most tests only need "a household":
    this shim adds a fresh, valid code to every `POST /auth/register` body that has none, through the same
    database session the `client` fixture uses. Tests of the invite flow itself carry the marker
    `own_invite_codes` and send exactly what they mean to send."""
    if request.node.get_closest_marker("own_invite_codes"):
        return
    from datetime import datetime, timezone

    from app.models.invite import InviteCode
    from app.services import invites

    real_post = TestClient.post

    def post(self, url, *args, **kwargs):
        body = kwargs.get("json")
        if str(url).endswith("/auth/register") and isinstance(body, dict) and "invite_code" not in body:
            gen = app.dependency_overrides.get(get_db, get_db)()
            db = next(gen)
            try:
                now = datetime.now(timezone.utc)
                code = invites.new_code()
                db.add(InviteCode(code=code, created_at=now, expires_at=now + invites.VALIDITY))
                db.commit()
            finally:
                gen.close()
            kwargs["json"] = {**body, "invite_code": code}
        return real_post(self, url, *args, **kwargs)

    monkeypatch.setattr(TestClient, "post", post)


@pytest.fixture
def postgres_engine_factory():
    """Makes engines on fresh, empty PostgreSQL databases created on the `TEST_POSTGRES_URL` server.

    Each call creates its own `menu_test_<random>` database (so a test can hold two independent ones,
    e.g. fresh vs legacy); all of them are dropped at teardown. The database named in the URL is only
    used to connect and is never written to. Without the URL the test is skipped, unless
    `REQUIRE_POSTGRES=1` (the CI job), where it fails."""
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        if os.environ.get("REQUIRE_POSTGRES") == "1":
            pytest.fail("REQUIRE_POSTGRES=1 but TEST_POSTGRES_URL is not set")
        pytest.skip("TEST_POSTGRES_URL not set (PostgreSQL variant)")
    base_url = make_url(url)
    # Safety net: tests create and drop databases, so refuse anything that does not look like a test server.
    if not base_url.drivername.startswith("postgresql") or "test" not in (base_url.database or ""):
        pytest.fail("TEST_POSTGRES_URL must be a postgresql URL whose database name contains 'test'")

    admin = create_engine(base_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    created = []

    def _make():
        name = f"menu_test_{uuid.uuid4().hex[:12]}"
        created.append([name, None])  # recorded before CREATE, so teardown drops it whatever fails next
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        created[-1][1] = pg_engine = create_engine(base_url.set(database=name), poolclass=NullPool)
        return pg_engine

    yield _make
    errors = []
    for name, pg_engine in created:  # every database is dropped even if another drop fails
        try:
            if pg_engine is not None:
                pg_engine.dispose()
            with admin.connect() as conn:
                conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        except Exception as exc:  # noqa: BLE001 - reported after the loop
            errors.append(f"{name}: {exc}")
    admin.dispose()
    if errors:
        pytest.fail("Could not drop test database(s): " + "; ".join(errors))


@pytest.fixture(scope="function")
def db_session(request):
    """SQLite in memory by default. Parametrized with `tests.dialects.ON_BOTH_DIALECTS`, the PostgreSQL
    variant runs on a fresh database migrated to Alembic head (the real production path)."""
    if getattr(request, "param", "sqlite") == "postgresql":
        pg_engine = request.getfixturevalue("postgres_engine_factory")()
        upgrade_database(pg_engine)
        session = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)()
        seed_system_lookups(session)
        try:
            yield session
        finally:
            session.close()
        return

    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    seed_system_lookups(session)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers(client):
    """Helper fixture to create a test household and return auth headers."""
    register_payload = {
        "name": "Famiglia Rossi",
        "email": "rossi@example.com",
        "password": "Password123!"
    }
    res = client.post("/api/v1/auth/register", json=register_payload)
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
