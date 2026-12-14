"""S34 (ADR-0001): Alembic revisions and the deploy-time bootstrap (app.core.db_bootstrap).

Every test runs on SQLite and, with TEST_POSTGRES_URL set, on PostgreSQL 16 (Issue #60: this replaces the
manual PostgreSQL check of S34).
"""
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from dialects import DIALECTS, index_definitions, is_unique_lower_trim_index
from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401
from app.core.database import Base
from app.core.db_bootstrap import (
    BASELINE_REVISION,
    DatabaseBootstrapError,
    _ensure_members_household_unique,
    alembic_config,
    assert_schema_current,
    current_revision,
    head_revision,
    include_object,
    upgrade_database,
)

FUNCTIONAL_INDEX = "uq_dishes_household_lower_title"


@pytest.fixture(params=DIALECTS)
def make_engine(request, tmp_path):
    """Engine factory on a fresh, empty database of the parametrized dialect."""
    if request.param == "postgresql":
        factory = request.getfixturevalue("postgres_engine_factory")
        yield lambda name=None: factory()
        return

    engines = []

    def _make(name="db.sqlite"):
        engine = create_engine(f"sqlite:///{tmp_path / name}")
        engines.append(engine)
        return engine

    yield _make
    for engine in engines:
        engine.dispose()


def _create_legacy_tables(engine):
    """Tables of a pre-Alembic (pre-S34) app: the current models minus everything added by revisions after 0001.

    The bootstrap's legacy fix-up still re-creates the missing tables from the current models before stamping
    0001, which is why revision 0002 must tolerate an already existing table (see its upgrade())."""
    post_baseline = {"default_attendances", "users"}  # S33, S35
    tables = [t for t in Base.metadata.sorted_tables if t.name not in post_baseline]
    Base.metadata.create_all(bind=engine, tables=tables)


def _fingerprint(engine):
    """Comparable description of the whole schema (tables, columns, FKs, unique constraints, indexes)."""
    insp = inspect(engine)
    result = {}
    for table in sorted(insp.get_table_names()):
        if table == "alembic_version":
            continue
        result[table] = {
            "columns": sorted((c["name"], str(c["type"]), c["nullable"]) for c in insp.get_columns(table)),
            "pk": sorted(insp.get_pk_constraint(table)["constrained_columns"]),
            "fks": sorted(
                (tuple(f["constrained_columns"]), f["referred_table"], f["options"].get("ondelete"))
                for f in insp.get_foreign_keys(table)
            ),
            "uniques": sorted(tuple(u["column_names"]) for u in insp.get_unique_constraints(table)),
            "indexes": sorted(index_definitions(engine, table).items()),
        }
    return result


def _diff(engine):
    with engine.connect() as conn:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True, "include_object": include_object}), Base.metadata)


def _exec(engine, sql, **params):
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def test_fresh_database_reaches_head_and_matches_the_models(make_engine):
    engine = make_engine()
    upgrade_database(engine)

    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
    assert _diff(engine) == []
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    # Not compared by autogenerate (include_object): check its definition directly.
    assert is_unique_lower_trim_index(index_definitions(engine, "dishes").get(FUNCTIONAL_INDEX))


def test_upgrade_is_idempotent(make_engine):
    engine = make_engine()
    upgrade_database(engine)
    before = _fingerprint(engine)
    upgrade_database(engine)
    assert _fingerprint(engine) == before


def test_downgrade_to_base_then_upgrade_again_round_trips(make_engine):
    engine = make_engine()
    upgrade_database(engine)
    expected = _fingerprint(engine)

    with engine.begin() as conn:
        command.downgrade(alembic_config(conn), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

    upgrade_database(engine)
    assert _fingerprint(engine) == expected


def test_legacy_database_is_stamped_and_ends_identical_to_a_fresh_one(make_engine):
    fresh, legacy = make_engine("fresh.sqlite"), make_engine("legacy.sqlite")
    upgrade_database(fresh)
    _create_legacy_tables(legacy)  # what the pre-S34 app did at startup: no alembic_version
    assert "alembic_version" not in inspect(legacy).get_table_names()

    upgrade_database(legacy)

    with legacy.connect() as conn:
        assert current_revision(conn) == head_revision()
    assert _fingerprint(legacy) == _fingerprint(fresh)


def test_legacy_database_with_missing_late_columns_and_tables_is_repaired_and_keeps_data(make_engine):
    fresh, legacy = make_engine("fresh.sqlite"), make_engine("legacy.sqlite")
    upgrade_database(fresh)
    _create_legacy_tables(legacy)
    _exec(legacy, "INSERT INTO households (name, email, password_hash, created_at, updated_at) "
                  "VALUES ('H', 'h@example.com', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(legacy, "ALTER TABLE dish_statuses DROP COLUMN is_default")
    for table in ("meal_slot_dish_ratings", "dish_tags", "tags"):
        _exec(legacy, f"DROP TABLE {table}")

    upgrade_database(legacy)

    assert _fingerprint(legacy).keys() == _fingerprint(fresh).keys()
    # Only nullability/default drift is left (ALTER TABLE ADD COLUMN cannot add NOT NULL): nothing missing.
    ops = [op for d in _diff(legacy) for op in (d if isinstance(d, list) else [d])]
    assert all(op[0].startswith("modify") for op in ops)
    with legacy.connect() as conn:
        # S35: the household credential moved to its owner user (0003) and is emptied on the household.
        assert conn.execute(text("SELECT email FROM users")).scalar() == "h@example.com"
        assert conn.execute(text("SELECT email FROM households")).scalar() is None
        assert current_revision(conn) == head_revision()


def test_legacy_database_missing_late_tables_gets_them_from_the_models(make_engine):
    """Issue #110: missing late tables come from create_all (models), not from raw DDL, so their integer
    primary keys are generated on both dialects (the old raw `SERIAL` DDL gave id NULL on SQLite)."""
    legacy = make_engine()
    _create_legacy_tables(legacy)
    for table in ("meal_slot_dish_ratings", "dish_tags", "tags"):
        _exec(legacy, f"DROP TABLE {table}")
    _exec(legacy, "INSERT INTO households (name, email, password_hash, created_at, updated_at) "
                  "VALUES ('H', 'h@example.com', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")

    upgrade_database(legacy)

    from sqlalchemy.orm import sessionmaker

    from app.services.seed_defaults import seed_household_statuses, seed_system_lookups
    session = sessionmaker(bind=legacy)()
    seed_system_lookups(session)
    seed_household_statuses(session, 1)
    session.close()
    _exec(legacy, "INSERT INTO meal_slots (household_id, date, meal_type_id, sort_order, created_at, updated_at) "
                  "VALUES (1, '2026-01-01', (SELECT MIN(id) FROM meal_types), 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(legacy, "INSERT INTO dishes (household_id, status_id, title, created_at, updated_at) "
                  "VALUES (1, (SELECT MIN(id) FROM dish_statuses), 'Pasta', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(legacy, "INSERT INTO meal_slot_dishes (meal_slot_id, dish_id, sort_order) VALUES (1, 1, 1)")
    for name in ("Anna", "Bruno"):
        _exec(legacy, "INSERT INTO members (household_id, name, is_child, created_at, updated_at) "
                      "VALUES (1, :n, FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", n=name)
        _exec(legacy, "INSERT INTO meal_slot_dish_ratings (meal_slot_dish_id, member_id, rating, created_at) "
                      "VALUES (1, (SELECT MAX(id) FROM members), 'like', CURRENT_TIMESTAMP)")
        _exec(legacy, "INSERT INTO tags (household_id, name, color, created_at) "
                      "VALUES (1, :n, '#16a34a', CURRENT_TIMESTAMP)", n=name)
    with legacy.connect() as conn:
        for table in ("meal_slot_dish_ratings", "tags"):
            ids = [r[0] for r in conn.execute(text(f"SELECT id FROM {table}"))]
            assert all(isinstance(i, int) for i in ids) and len(set(ids)) == 2, table
        assert current_revision(conn) == head_revision()


def test_legacy_database_with_an_unrecoverable_gap_is_not_stamped(make_engine):
    legacy = make_engine()
    _create_legacy_tables(legacy)
    _exec(legacy, "ALTER TABLE members DROP COLUMN avatar_color")  # no legacy fix-up restores this

    with pytest.raises(DatabaseBootstrapError, match="NOT stamped"):
        upgrade_database(legacy)

    assert "alembic_version" not in inspect(legacy).get_table_names()


def test_baseline_revision_id_is_the_stamp_target():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(alembic_config())
    assert script.get_revision(BASELINE_REVISION) is not None
    assert script.get_revision(BASELINE_REVISION).down_revision is None


def test_assert_schema_current_rejects_empty_and_accepts_head(make_engine):
    engine = make_engine()
    with pytest.raises(DatabaseBootstrapError, match="db_bootstrap"):
        assert_schema_current(engine)
    upgrade_database(engine)
    assert_schema_current(engine)


def test_legacy_database_with_duplicate_dishes_requires_explicit_consent(make_engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app.core.config import settings
    from app.services.seed_defaults import seed_household_statuses, seed_system_lookups

    legacy = make_engine()
    _create_legacy_tables(legacy)
    _exec(legacy, "INSERT INTO households (name, email, password_hash, created_at, updated_at) "
                  "VALUES ('H', 'h@example.com', 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    session = sessionmaker(bind=legacy)()
    seed_system_lookups(session)
    seed_household_statuses(session, 1)
    session.close()
    _exec(legacy, f"DROP INDEX {FUNCTIONAL_INDEX}")
    for title in ("Lasagna", " lasagna "):
        _exec(legacy, "INSERT INTO dishes (household_id, status_id, title, created_at, updated_at) "
                      "VALUES (1, (SELECT MIN(id) FROM dish_statuses), :t, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", t=title)

    monkeypatch.setattr(settings, "ALLOW_LEGACY_DEDUP", False)
    with pytest.raises(DatabaseBootstrapError, match="ALLOW_LEGACY_DEDUP"):
        upgrade_database(legacy)
    with legacy.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM dishes")).scalar() == 2  # untouched
    assert "alembic_version" not in inspect(legacy).get_table_names()

    monkeypatch.setattr(settings, "ALLOW_LEGACY_DEDUP", True)
    upgrade_database(legacy)
    with legacy.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM dishes")).scalar() == 1


def test_revision_0002_tolerates_a_legacy_database_that_already_has_the_table(make_engine):
    """Real legacy path: create_all (current models, table included) -> stamp 0001 -> upgrade must not fail."""
    engine = make_engine()
    Base.metadata.create_all(bind=engine)
    upgrade_database(engine)
    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
    assert "default_attendances" in inspect(engine).get_table_names()


def test_revision_0002_keeps_existing_data_up_and_down(make_engine):
    """AC13: a populated database at 0001 reaches head without losing rows, and downgrades back."""
    engine = make_engine()
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "0001")
    _exec(engine, "INSERT INTO households (id, name, email, password_hash, created_at, updated_at) "
                  "VALUES (1, 'Casa', 'c@example.com', 'x', '2026-01-01', '2026-01-01')")
    _exec(engine, "INSERT INTO members (id, household_id, name, is_child, created_at, updated_at) "
                  "VALUES (1, 1, 'Leo', FALSE, '2026-01-01', '2026-01-01')")

    upgrade_database(engine)
    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
        assert conn.execute(text("SELECT COUNT(*) FROM members")).scalar_one() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM default_attendances")).scalar_one() == 0

    with engine.begin() as conn:
        command.downgrade(alembic_config(conn), "0001")
    assert "default_attendances" not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM members")).scalar_one() == "Leo"


# --- Revision 0003 (S35, GH#5): users ---------------------------------------------------------------------

def _at_0002_with_households(engine):
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "0002")
    ts = "'2026-01-01', '2026-01-01'"
    _exec(engine, "INSERT INTO households (id, name, email, password_hash, created_at, updated_at) VALUES "
                  f"(1, 'Rossi', 'rossi@example.com', 'hash-1', {ts}), "
                  f"(2, 'Bianchi', 'Bianchi@Example.com ', 'hash-2', {ts}), "
                  f"(3, 'Verdi', 'verdi@example.com', 'hash-3', {ts}), "
                  f"(4, 'Neri', 'neri@example.com', 'hash-4', {ts})")
    _exec(engine, "INSERT INTO members (id, household_id, name, is_child, created_at, updated_at) VALUES "
                  f"(10, 1, 'Anna', FALSE, {ts}), "                       # household 1: exactly one member
                  f"(30, 3, 'Luca', FALSE, {ts}), (31, 3, 'Sara', FALSE, {ts}), "  # household 3: several
                  f"(40, 4, 'Neri (TEMPORANEO)', FALSE, {ts}), (41, 4, 'Paolo', FALSE, {ts})")  # household 4: name taken
    if engine.dialect.name == "postgresql":
        # Explicit ids do not advance the sequences: do it, or the ids the backfill generates would collide.
        for table in ("households", "members"):
            _exec(engine, f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT MAX(id) FROM {table}))")


def test_revision_0003_backfills_one_owner_per_household(make_engine):
    engine = make_engine()
    _at_0002_with_households(engine)

    upgrade_database(engine)

    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
        users = {r.household_id: r for r in conn.execute(text(
            "SELECT household_id, member_id, email, password_hash, role, is_active, must_change_password, "
            "token_version FROM users"))}
        member_name = {r.id: r.name for r in conn.execute(text("SELECT id, name FROM members"))}
        assert set(users) == {1, 2, 3, 4}
        for u in users.values():
            assert (u.role, u.is_active, u.must_change_password, u.token_version) == ("owner", True, False, 0)
        # Same email (normalized) and the same hash: existing logins keep working.
        assert [users[h].email for h in (1, 2, 3, 4)] == [
            "rossi@example.com", "bianchi@example.com", "verdi@example.com", "neri@example.com"]
        assert [users[h].password_hash for h in (1, 2, 3, 4)] == ["hash-1", "hash-2", "hash-3", "hash-4"]
        # Exactly one member: linked. None or several: a new member named after the household, never a guess.
        assert users[1].member_id == 10
        assert member_name[users[2].member_id] == "Bianchi (TEMPORANEO)"
        assert users[3].member_id not in (30, 31) and member_name[users[3].member_id] == "Verdi (TEMPORANEO)"
        assert member_name[users[4].member_id] == "Neri (TEMPORANEO 2)"  # the first label was already taken
        temporary = {r.id for r in conn.execute(text("SELECT id FROM members WHERE is_temporary"))}
        assert temporary == {users[h].member_id for h in (2, 3, 4)}  # only the ones the migration created
        assert len({u.member_id for u in users.values()}) == 4
        # Existing members are untouched; the old credential is empty (no second login path).
        assert conn.execute(text("SELECT COUNT(*) FROM members")).scalar_one() == 8
        assert conn.execute(text(
            "SELECT COUNT(*) FROM households WHERE email IS NOT NULL OR password_hash IS NOT NULL")).scalar_one() == 0


def test_revision_0003_is_idempotent_for_a_legacy_database_that_already_has_the_table(make_engine):
    """Real legacy path: create_all (current models, `users` included) -> stamp 0001 -> upgrade."""
    engine = make_engine()
    Base.metadata.create_all(bind=engine)
    _exec(engine, "INSERT INTO households (id, name, email, password_hash, created_at, updated_at) "
                  "VALUES (1, 'Casa', 'c@example.com', 'x', '2026-01-01', '2026-01-01')")

    upgrade_database(engine)

    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
        assert conn.execute(text("SELECT email, role FROM users")).one() == ("c@example.com", "owner")
        assert conn.execute(text("SELECT email FROM households")).scalar_one() is None
        assert conn.execute(text("SELECT COUNT(*) FROM members")).scalar_one() == 1


def test_revision_0003_downgrade_restores_the_household_credential(make_engine):
    engine = make_engine()
    _at_0002_with_households(engine)
    upgrade_database(engine)

    with engine.begin() as conn:
        command.downgrade(alembic_config(conn), "0002")

    assert "users" not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, email, password_hash FROM households ORDER BY id")).all()
        assert rows == [(1, "rossi@example.com", "hash-1"), (2, "bianchi@example.com", "hash-2"),
                        (3, "verdi@example.com", "hash-3"), (4, "neri@example.com", "hash-4")]
        assert conn.execute(text("SELECT COUNT(*) FROM members")).scalar_one() == 8  # backfilled members stay


def test_revision_0003_empties_the_credential_of_a_household_that_already_has_a_user(make_engine):
    """Legacy path where `users` already holds the owner: the old household credential is still emptied."""
    engine = make_engine()
    _at_0002_with_households(engine)
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "0003")
        command.downgrade(alembic_config(conn), "0002")  # credentials back on the households, users dropped
    # `users` back (empty), as the legacy bootstrap path does: unique pair on members first (PostgreSQL), then create_all.
    _ensure_members_household_unique(engine)
    Base.metadata.create_all(bind=engine)
    _exec(engine, "INSERT INTO users (household_id, member_id, email, password_hash, role, is_active, "
                  "must_change_password, token_version, created_at, updated_at) "
                  "SELECT household_id, id, 'rossi@example.com', 'hash-1', 'owner', TRUE, FALSE, 0, "
                  "'2026-01-01', '2026-01-01' FROM members WHERE id = 10")
    upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text(
            "SELECT COUNT(*) FROM households WHERE email IS NOT NULL OR password_hash IS NOT NULL")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM users WHERE household_id = 1")).scalar_one() == 1


def test_revision_0003_keeps_children_of_households_when_foreign_keys_are_enforced(tmp_path):
    """SQLite recreates `households` (batch) to make two columns nullable: with `PRAGMA foreign_keys=ON` the
    DROP of the old table would cascade-delete every member. The bootstrap engine has no such listener, which
    is what keeps production safe; this pins that the data survives even if a connection did enforce them."""
    from sqlalchemy import event
    engine = create_engine(f"sqlite:///{tmp_path / 'fk.sqlite'}")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    try:
        _at_0002_with_households(engine)
        upgrade_database(engine)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM households")).scalar_one() == 4
            assert conn.execute(text("SELECT COUNT(*) FROM members WHERE id IN (10, 30, 31, 40, 41)")).scalar_one() == 5
            assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 4
    finally:
        engine.dispose()


def _engine_enforcing_foreign_keys(make_engine):
    """SQLite does not enforce foreign keys by default (the app engine turns them on): do it for this one."""
    from sqlalchemy import event
    engine = make_engine()
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_connection, _):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    return engine


def test_a_user_cannot_be_linked_to_a_member_of_another_household(make_engine):
    """SEC-F24: the database itself refuses it (composite foreign key), not only the application."""
    from sqlalchemy.exc import IntegrityError
    engine = _engine_enforcing_foreign_keys(make_engine)
    _at_0002_with_households(engine)
    upgrade_database(engine)
    ts = "'2026-01-01', '2026-01-01'"
    with pytest.raises(IntegrityError):  # member 10 belongs to household 1
        _exec(engine, "INSERT INTO users (household_id, member_id, email, password_hash, role, is_active, "
                      "must_change_password, token_version, created_at, updated_at) "
                      f"VALUES (2, 10, 'x@example.com', 'h', 'member', TRUE, FALSE, 0, {ts})")


def test_revision_0003_refuses_household_emails_that_collide_once_normalized(make_engine):
    """SEC-F25: stop before changing anything, naming the emails."""
    engine = make_engine()
    with engine.begin() as conn:
        command.upgrade(alembic_config(conn), "0002")
    ts = "'2026-01-01', '2026-01-01'"
    _exec(engine, "INSERT INTO households (id, name, email, password_hash, created_at, updated_at) VALUES "
                  f"(1, 'A', 'dup@example.com', 'h1', {ts}), (2, 'B', 'DUP@example.com ', 'h2', {ts})")

    with pytest.raises(Exception, match="dup@example.com"):
        upgrade_database(engine)

    with engine.connect() as conn:
        assert current_revision(conn) == "0002"
        assert conn.execute(text("SELECT COUNT(*) FROM households WHERE email IS NOT NULL")).scalar_one() == 2
    assert "users" not in inspect(engine).get_table_names()


def test_sqlite_upgrade_fails_and_rolls_back_when_it_leaves_a_dangling_foreign_key(tmp_path):
    """SEC-F24: with foreign keys off during the revisions, the bootstrap checks them afterwards."""
    engine = create_engine(f"sqlite:///{tmp_path / 'dangling.sqlite'}")
    try:
        with engine.begin() as conn:
            command.upgrade(alembic_config(conn), "0002")
        _exec(engine, "INSERT INTO members (id, household_id, name, is_child, created_at, updated_at) "
                      "VALUES (1, 99, 'Orfano', FALSE, '2026-01-01', '2026-01-01')")  # household 99 does not exist

        with pytest.raises(DatabaseBootstrapError, match="Foreign key check failed"):
            upgrade_database(engine)

        with engine.connect() as conn:
            assert current_revision(conn) == "0002"
        assert "users" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_revision_0004_adds_is_temporary_to_a_database_that_ran_the_earlier_0003(make_engine):
    """S36 edited 0003 after it was merged: a database already stamped 0003 without the column must heal."""
    engine = make_engine()
    upgrade_database(engine)
    _exec(engine, "ALTER TABLE members DROP COLUMN is_temporary")
    _exec(engine, "UPDATE alembic_version SET version_num = '0003'")  # what the earlier 0003 left behind

    upgrade_database(engine)

    with engine.connect() as conn:
        assert current_revision(conn) == head_revision()
        assert conn.execute(text("SELECT COUNT(*) FROM members WHERE is_temporary")).scalar_one() == 0
    assert "is_temporary" in {c["name"] for c in inspect(engine).get_columns("members")}
    upgrade_database(engine)  # and it is idempotent


# --- Revision 0005 (S71, GH#152): invite_codes ------------------------------------------------------------

def test_revision_0005_creates_invite_codes_and_downgrades_without_touching_other_tables(make_engine):
    engine = make_engine()
    upgrade_database(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("invite_codes")}
    assert cols == {"id", "code", "created_at", "expires_at", "used_at", "used_by_household_id"}
    assert any(ix["unique"] and ix["column_names"] == ["code"] for ix in inspect(engine).get_indexes("invite_codes"))

    with engine.connect() as conn:
        command.downgrade(alembic_config(conn), "0004")
        conn.commit()
    names = set(inspect(engine).get_table_names())
    assert "invite_codes" not in names and {"users", "households", "members"} <= names
    upgrade_database(engine)
    assert "invite_codes" in inspect(engine).get_table_names()


def test_revision_0005_keeps_the_rows_of_a_populated_database_and_is_idempotent(make_engine):
    engine = make_engine()
    with engine.connect() as conn:
        command.upgrade(alembic_config(conn), "0004")
        conn.commit()
    _exec(engine, "INSERT INTO households (id, name, created_at, updated_at) VALUES (1, 'Rossi', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM households")).scalar_one() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM invite_codes")).scalar_one() == 0
    upgrade_database(engine)  # a second run is a no-op


def test_deleting_the_household_of_a_used_code_keeps_the_code_row(make_engine):
    """`used_by_household_id` is ON DELETE SET NULL: no household deletion is ever blocked by a code."""
    engine = make_engine()
    if engine.dialect.name == "sqlite":
        pytest.skip("foreign keys are enforced per connection by the application engine only; checked on PostgreSQL")
    upgrade_database(engine)
    _exec(engine, "INSERT INTO households (id, name, created_at, updated_at) VALUES (1, 'Rossi', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(engine, "INSERT INTO invite_codes (id, code, created_at, expires_at, used_at, used_by_household_id) "
                  "VALUES (1, 'AAAABBBBCCCCDDDD', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1)")
    _exec(engine, "DELETE FROM households WHERE id = 1")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT used_by_household_id FROM invite_codes WHERE id = 1")).scalar_one() is None


# --- Revision 0006 (S78, GH#186): admin_users -------------------------------------------------------------

def test_revision_0006_creates_admin_users_and_downgrades_without_touching_other_tables(make_engine):
    engine = make_engine()
    upgrade_database(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("admin_users")}
    assert cols == {"id", "email", "password_hash", "is_active", "token_version", "last_login_at",
                    "created_at", "updated_at"}
    assert any(ix["unique"] and ix["column_names"] == ["email"] for ix in inspect(engine).get_indexes("admin_users"))

    with engine.connect() as conn:
        command.downgrade(alembic_config(conn), "0005")
        conn.commit()
    names = set(inspect(engine).get_table_names())
    assert "admin_users" not in names and {"users", "households", "invite_codes"} <= names
    upgrade_database(engine)
    assert "admin_users" in inspect(engine).get_table_names()


def test_revision_0006_is_idempotent_on_the_legacy_path_and_keeps_existing_users(make_engine):
    engine = make_engine()
    with engine.connect() as conn:
        command.upgrade(alembic_config(conn), "0005")
        conn.commit()
    _exec(engine, "INSERT INTO households (id, name, created_at, updated_at) VALUES (1, 'Rossi', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(engine, "INSERT INTO members (id, household_id, name, is_child, is_temporary, created_at, updated_at) "
                  "VALUES (1, 1, 'Anna', false, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(engine, "INSERT INTO users (id, household_id, member_id, email, password_hash, role, is_active, must_change_password, "
                  "token_version, created_at, updated_at) VALUES (1, 1, 1, 'a@example.com', 'x', 'owner', true, false, 0, "
                  "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM admin_users")).scalar_one() == 0
    upgrade_database(engine)  # a second run is a no-op
    # the table already exists (legacy `create_all` path): the revision is skipped, not failed
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0005')"))
        conn.commit()
        command.upgrade(alembic_config(conn), "0006")
        conn.commit()
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0006"


# --- Revision 0007 (S79, GH#186): users.last_login_at -----------------------------------------------------

def test_revision_0007_adds_users_last_login_at_and_downgrades_keeping_users(make_engine):
    engine = make_engine()
    upgrade_database(engine)
    assert "last_login_at" in {c["name"] for c in inspect(engine).get_columns("users")}
    with engine.connect() as conn:
        command.downgrade(alembic_config(conn), "0006")
        conn.commit()
    assert "last_login_at" not in {c["name"] for c in inspect(engine).get_columns("users")}
    assert "admin_users" in inspect(engine).get_table_names()
    upgrade_database(engine)
    assert "last_login_at" in {c["name"] for c in inspect(engine).get_columns("users")}


def test_revision_0007_keeps_users_leaves_last_login_empty_and_is_skipped_when_the_column_exists(make_engine):
    engine = make_engine()
    with engine.connect() as conn:
        command.upgrade(alembic_config(conn), "0006")
        conn.commit()
    _exec(engine, "INSERT INTO households (id, name, created_at, updated_at) VALUES (1, 'Rossi', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(engine, "INSERT INTO members (id, household_id, name, is_child, is_temporary, created_at, updated_at) "
                  "VALUES (1, 1, 'Anna', false, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    _exec(engine, "INSERT INTO users (id, household_id, member_id, email, password_hash, role, is_active, must_change_password, "
                  "token_version, created_at, updated_at) VALUES (1, 1, 1, 'a@example.com', 'x', 'owner', true, false, 0, "
                  "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 1
        assert conn.execute(text("SELECT last_login_at FROM users WHERE id = 1")).scalar_one() is None  # no backfill
        # the column already exists (legacy `create_all` path): the revision is skipped, not failed
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0006')"))
        conn.commit()
        command.upgrade(alembic_config(conn), "0007")
        conn.commit()
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0007"
