"""S30 / TG-2: characterization of app.core.migrations.run_auto_migrations on legacy-shaped databases.

Every test using `legacy_engine` runs on SQLite and, with TEST_POSTGRES_URL set, on PostgreSQL 16
(Issue #60). Missing tables are no longer created here (#110): the bootstrap's create_all does it.
"""
import pytest
from dialects import DIALECTS, index_definitions
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.migrations import run_auto_migrations
from app.services.seed_defaults import seed_household_statuses, seed_system_lookups

DEDUPE_INDEX = "uq_dishes_household_lower_title"


@pytest.fixture(params=DIALECTS)
def legacy_engine(request):
    """A database with the current schema. On SQLite FKs are not enforced (like the pre-pragma legacy DBs);
    PostgreSQL enforces them."""
    if request.param == "postgresql":
        engine = request.getfixturevalue("postgres_engine_factory")()
        Base.metadata.create_all(bind=engine)
        yield engine
        return
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


def _exec(engine, sql, **params):
    with engine.begin() as conn:
        return conn.execute(text(sql), params)


def _scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def _rows(engine, sql, **params):
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql), params).fetchall()]


def _columns(engine, table):
    return [c["name"] for c in inspect(engine).get_columns(table)]


def _indexes(engine, table):
    # The SQLAlchemy inspector cannot reflect the functional (LOWER/TRIM) index on SQLite.
    return set(index_definitions(engine, table))


def _seed_household(engine, email="h@example.com"):
    session = sessionmaker(bind=engine)()
    try:
        seed_system_lookups(session)
        _exec(engine, "INSERT INTO households (name, email, password_hash, created_at, updated_at) "
                      "VALUES ('H', :e, 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", e=email)
        household_id = _scalar(engine, "SELECT id FROM households WHERE email = :e", e=email)
        seed_household_statuses(session, household_id)
        return household_id
    finally:
        session.close()


def _first_status_id(engine, household_id):
    return _scalar(engine, "SELECT MIN(id) FROM dish_statuses WHERE household_id = :h", h=household_id)


def _insert_dish(engine, household_id, title):
    _exec(engine,
          "INSERT INTO dishes (household_id, status_id, title, created_at, updated_at) "
          "VALUES (:h, :s, :t, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
          h=household_id, s=_first_status_id(engine, household_id), t=title)
    return _scalar(engine, "SELECT MAX(id) FROM dishes")


# --- missing columns ---------------------------------------------------------------------------

def test_adds_missing_is_default_columns_and_marks_ok_status_as_default(legacy_engine):
    household_id = _seed_household(legacy_engine)
    _exec(legacy_engine, "ALTER TABLE dish_status_lookups DROP COLUMN is_default")
    _exec(legacy_engine, "ALTER TABLE dish_statuses DROP COLUMN is_default")
    assert "is_default" not in _columns(legacy_engine, "dish_status_lookups")
    assert "is_default" not in _columns(legacy_engine, "dish_statuses")

    run_auto_migrations(legacy_engine)

    assert "is_default" in _columns(legacy_engine, "dish_status_lookups")
    assert "is_default" in _columns(legacy_engine, "dish_statuses")
    defaults = dict(_rows(legacy_engine, "SELECT code, is_default FROM dish_status_lookups"))
    assert defaults["ok"] == 1
    assert all(v == 0 for code, v in defaults.items() if code != "ok")
    # The household's 'ok' status becomes its (only) default status.
    household_defaults = _rows(
        legacy_engine,
        "SELECT l.code FROM dish_statuses s JOIN dish_status_lookups l ON l.id = s.status_lookup_id "
        "WHERE s.household_id = :h AND s.is_default = TRUE", h=household_id)
    assert household_defaults == [("ok",)]


def test_existing_household_default_status_is_not_overridden(legacy_engine):
    household_id = _seed_household(legacy_engine)
    # Simulate a household whose default was already set to something other than 'ok'.
    _exec(legacy_engine, "UPDATE dish_statuses SET is_default = FALSE WHERE household_id = :h", h=household_id)
    _exec(legacy_engine,
          "UPDATE dish_statuses SET is_default = TRUE WHERE household_id = :h AND status_lookup_id = "
          "(SELECT id FROM dish_status_lookups WHERE code = 'favorite')", h=household_id)

    run_auto_migrations(legacy_engine)

    codes = _rows(
        legacy_engine,
        "SELECT l.code FROM dish_statuses s JOIN dish_status_lookups l ON l.id = s.status_lookup_id "
        "WHERE s.household_id = :h AND s.is_default = TRUE", h=household_id)
    assert codes == [("favorite",)]


# --- missing tables (#110) ---------------------------------------------------------------------

def test_missing_tables_are_left_to_create_all(legacy_engine):
    """Issue #110: the fix-ups no longer create tables (the old raw DDL made `meal_slot_dish_ratings.id`
    a non-rowid `SERIAL` on SQLite). The bootstrap runs create_all first; that path is covered in
    test_alembic_migrations.py (`test_legacy_database_missing_late_tables_gets_them_from_the_models`)."""
    for table in ("meal_slot_dish_ratings", "dish_tags"):
        _exec(legacy_engine, f"DROP TABLE {table}")

    run_auto_migrations(legacy_engine)

    assert not {"meal_slot_dish_ratings", "dish_tags"} & set(inspect(legacy_engine).get_table_names())


def test_migrations_on_empty_database_create_nothing():
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    run_auto_migrations(engine)
    assert inspect(engine).get_table_names() == []
    engine.dispose()


# --- SQLite foreign keys (#64) -------------------------------------------------------------------

def test_sqlite_fixups_run_with_foreign_keys_on_and_restore_the_previous_setting():
    seen = []
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)

    @event.listens_for(engine, "before_cursor_execute")
    def _record(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith("CREATE UNIQUE INDEX"):
            seen.append(cursor.connection.execute("PRAGMA foreign_keys").fetchone()[0])

    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 0
    run_auto_migrations(engine)
    assert seen == [1]  # enforced while the fix-ups ran
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 0  # pooled connection left as found
    engine.dispose()


# --- dedupe of dishes + unique index -----------------------------------------------------------

def _build_duplicate_scenario(engine):
    """Household 1 has three variants of 'Lasagna' plus 'Risotto'; household 2 has its own 'Lasagna'."""
    h1 = _seed_household(engine, "one@example.com")
    h2 = _seed_household(engine, "two@example.com")
    _exec(engine, f"DROP INDEX {DEDUPE_INDEX}")

    keeper = _insert_dish(engine, h1, "Lasagna")
    dup_spaces = _insert_dish(engine, h1, "  lasagna ")
    dup_upper = _insert_dish(engine, h1, "LASAGNA")
    risotto = _insert_dish(engine, h1, "Risotto")
    other_household = _insert_dish(engine, h2, "Lasagna")

    meal_type = _scalar(engine, "SELECT id FROM meal_types WHERE code = 'lunch'")
    for slot_id, day in ((1, "2026-01-01"), (2, "2026-01-02")):
        _exec(engine, "INSERT INTO meal_slots (id, household_id, date, meal_type_id, sort_order, created_at, updated_at) "
                      "VALUES (:i, :h, :d, :m, 3, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
              i=slot_id, h=h1, d=day, m=meal_type)
    # slot 1 holds both keeper and a duplicate (would violate uq_meal_slot_dish if blindly repointed);
    # slot 2 holds only the other duplicate (must be repointed to the keeper).
    _exec(engine, "INSERT INTO meal_slot_dishes (meal_slot_id, dish_id, sort_order) VALUES (1, :d, 1)", d=keeper)
    _exec(engine, "INSERT INTO meal_slot_dishes (meal_slot_id, dish_id, sort_order) VALUES (1, :d, 2)", d=dup_spaces)
    _exec(engine, "INSERT INTO meal_slot_dishes (meal_slot_id, dish_id, sort_order) VALUES (2, :d, 1)", d=dup_upper)

    for member_id, name in ((1, "Anna"), (2, "Bruno")):
        _exec(engine, "INSERT INTO members (id, household_id, name, is_child, created_at, updated_at) "
                      "VALUES (:i, :h, :n, FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", i=member_id, h=h1, n=name)
    # Anna rated both keeper and a duplicate (keeper's rating must win); Bruno only the duplicate (repointed).
    for dish_id, member_id, rating in ((keeper, 1, "favorite"), (dup_spaces, 1, "dislike"), (dup_upper, 2, "dislike")):
        _exec(engine, "INSERT INTO dish_member_preferences (dish_id, member_id, rating, updated_at) "
                      "VALUES (:d, :m, :r, CURRENT_TIMESTAMP)", d=dish_id, m=member_id, r=rating)
    return {"h1": h1, "h2": h2, "keeper": keeper, "risotto": risotto, "other_household": other_household}


def test_dedupe_merges_duplicate_dishes_and_repoints_references(legacy_engine):
    ids = _build_duplicate_scenario(legacy_engine)
    assert DEDUPE_INDEX not in _indexes(legacy_engine, "dishes")

    run_auto_migrations(legacy_engine)

    remaining = {r[0] for r in _rows(legacy_engine, "SELECT id FROM dishes")}
    assert remaining == {ids["keeper"], ids["risotto"], ids["other_household"]}  # lowest id kept; tenants not merged

    assert _rows(legacy_engine, "SELECT meal_slot_id, dish_id, sort_order FROM meal_slot_dishes ORDER BY meal_slot_id") == [
        (1, ids["keeper"], 1),  # the duplicate in the same slot was dropped, keeper's row preserved
        (2, ids["keeper"], 1),  # the lone duplicate was repointed
    ]
    assert _rows(legacy_engine, "SELECT dish_id, member_id, rating FROM dish_member_preferences ORDER BY member_id") == [
        (ids["keeper"], 1, "favorite"),  # keeper's own preference wins over the duplicate's
        (ids["keeper"], 2, "dislike"),   # preference only on a duplicate is repointed
    ]
    assert DEDUPE_INDEX in _indexes(legacy_engine, "dishes")


def test_dedupe_merges_tags_and_courses_into_the_kept_dish_without_orphans(legacy_engine):
    """Issue #64: the duplicates' tags and courses are merged into the kept dish (union, no PK clash) and
    no dish_tags / dish_courses / notes row is left pointing at a deleted dish (SQLite included)."""
    ids = _build_duplicate_scenario(legacy_engine)
    h1 = ids["h1"]
    dup_spaces, dup_upper = sorted(r[0] for r in _rows(
        legacy_engine, "SELECT id FROM dishes WHERE household_id = :h AND id NOT IN (:k, :r)",
        h=h1, k=ids["keeper"], r=ids["risotto"]))
    tag = {}
    for name in ("Veloce", "Forno"):
        _exec(legacy_engine, "INSERT INTO tags (household_id, name, color, created_at) "
                             "VALUES (:h, :n, '#16a34a', CURRENT_TIMESTAMP)", h=h1, n=name)
        tag[name] = _scalar(legacy_engine, "SELECT id FROM tags WHERE name = :n", n=name)
    _exec(legacy_engine, "INSERT INTO course_types (household_id, name, sort_order, is_active) "
                         "VALUES (:h, 'Unico', 9, TRUE)", h=h1)
    course = _scalar(legacy_engine, "SELECT id FROM course_types WHERE name = 'Unico'")
    for dish_id, tag_id in ((ids["keeper"], tag["Veloce"]), (dup_spaces, tag["Veloce"]),
                            (dup_spaces, tag["Forno"]), (dup_upper, tag["Forno"])):
        _exec(legacy_engine, "INSERT INTO dish_tags (dish_id, tag_id) VALUES (:d, :t)", d=dish_id, t=tag_id)
    _exec(legacy_engine, "INSERT INTO dish_courses (dish_id, course_type_id) VALUES (:d, :c)", d=dup_upper, c=course)
    # A note on the duplicate's row in slot 1, which is dropped because the keeper is already there.
    _exec(legacy_engine, "INSERT INTO meal_slot_dish_notes (meal_slot_dish_id, note, created_at) "
                         "VALUES ((SELECT id FROM meal_slot_dishes WHERE dish_id = :d), 'n', CURRENT_TIMESTAMP)",
          d=dup_spaces)

    run_auto_migrations(legacy_engine)

    assert _rows(legacy_engine, "SELECT dish_id, tag_id FROM dish_tags ORDER BY tag_id") == sorted(
        [(ids["keeper"], tag["Veloce"]), (ids["keeper"], tag["Forno"])], key=lambda r: r[1])
    assert _rows(legacy_engine, "SELECT dish_id, course_type_id FROM dish_courses") == [(ids["keeper"], course)]
    for table, column in (("dish_tags", "dish_id"), ("dish_courses", "dish_id"), ("meal_slot_dishes", "dish_id")):
        assert _scalar(legacy_engine, f"SELECT COUNT(*) FROM {table} WHERE {column} NOT IN (SELECT id FROM dishes)") == 0
    assert _scalar(legacy_engine, "SELECT COUNT(*) FROM meal_slot_dish_notes "
                                  "WHERE meal_slot_dish_id NOT IN (SELECT id FROM meal_slot_dishes)") == 0


def test_dedupe_drops_a_duplicate_tag_row_whose_tag_no_longer_exists():
    """A legacy SQLite DB written without FKs can hold a dish_tags row for a deleted tag: copying it to the
    kept dish under foreign_keys=ON would abort the whole bootstrap, so it is dropped instead."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    ids = _build_duplicate_scenario(engine)
    dup = _scalar(engine, "SELECT MAX(id) FROM dishes WHERE household_id = :h AND id NOT IN (:k, :r)",
                  h=ids["h1"], k=ids["keeper"], r=ids["risotto"])
    _exec(engine, "INSERT INTO dish_tags (dish_id, tag_id) VALUES (:d, 999)", d=dup)  # FKs off here: orphan

    run_auto_migrations(engine)

    assert _rows(engine, "SELECT dish_id, tag_id FROM dish_tags") == []
    assert dup not in {r[0] for r in _rows(engine, "SELECT id FROM dishes")}
    engine.dispose()


def test_sqlite_foreign_keys_setting_is_restored_when_a_fixup_fails(monkeypatch):
    import app.core.migrations as migrations

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)

    def boom(*args, **kwargs):
        raise RuntimeError("fix-up failed")

    monkeypatch.setattr(migrations, "_run_fixups", boom)
    with pytest.raises(RuntimeError, match="fix-up failed"):
        run_auto_migrations(engine)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 0
    engine.dispose()


def test_dedupe_does_not_merge_same_title_across_households(legacy_engine):
    ids = _build_duplicate_scenario(legacy_engine)
    run_auto_migrations(legacy_engine)
    assert _scalar(legacy_engine, "SELECT household_id FROM dishes WHERE id = :i", i=ids["other_household"]) == ids["h2"]
    assert _scalar(legacy_engine, "SELECT COUNT(*) FROM dishes WHERE household_id = :h", h=ids["h1"]) == 2


def test_unique_index_rejects_new_case_and_whitespace_duplicates_after_migration(legacy_engine):
    ids = _build_duplicate_scenario(legacy_engine)
    run_auto_migrations(legacy_engine)
    with pytest.raises(IntegrityError):
        _insert_dish(legacy_engine, ids["h1"], "  RISOTTO  ")
    # Same title in another household is still fine.
    _insert_dish(legacy_engine, ids["h2"], "Risotto")


def test_migrations_are_idempotent(legacy_engine):
    ids = _build_duplicate_scenario(legacy_engine)
    _exec(legacy_engine, "ALTER TABLE dish_statuses DROP COLUMN is_default")

    run_auto_migrations(legacy_engine)
    snapshot = {
        "dishes": _rows(legacy_engine, "SELECT id, household_id, title FROM dishes ORDER BY id"),
        "slot_dishes": _rows(legacy_engine, "SELECT meal_slot_id, dish_id FROM meal_slot_dishes ORDER BY id"),
        "prefs": _rows(legacy_engine, "SELECT dish_id, member_id, rating FROM dish_member_preferences ORDER BY member_id"),
        "tables": sorted(inspect(legacy_engine).get_table_names()),
        "defaults": _rows(legacy_engine, "SELECT id, is_default FROM dish_statuses ORDER BY id"),
    }

    run_auto_migrations(legacy_engine)  # must not raise nor change anything

    assert snapshot == {
        "dishes": _rows(legacy_engine, "SELECT id, household_id, title FROM dishes ORDER BY id"),
        "slot_dishes": _rows(legacy_engine, "SELECT meal_slot_id, dish_id FROM meal_slot_dishes ORDER BY id"),
        "prefs": _rows(legacy_engine, "SELECT dish_id, member_id, rating FROM dish_member_preferences ORDER BY member_id"),
        "tables": sorted(inspect(legacy_engine).get_table_names()),
        "defaults": _rows(legacy_engine, "SELECT id, is_default FROM dish_statuses ORDER BY id"),
    }
    assert ids["keeper"] in {r[0] for r in snapshot["dishes"]}


def test_migrations_on_up_to_date_database_change_nothing(legacy_engine):
    household_id = _seed_household(legacy_engine)
    dish_id = _insert_dish(legacy_engine, household_id, "Pasta")
    before_tables = sorted(inspect(legacy_engine).get_table_names())

    run_auto_migrations(legacy_engine)

    assert sorted(inspect(legacy_engine).get_table_names()) == before_tables
    assert _rows(legacy_engine, "SELECT id, title FROM dishes") == [(dish_id, "Pasta")]
