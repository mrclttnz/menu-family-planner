from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

# Many-to-many tables keyed by (dish_id, <other>), with the table <other> points to: a duplicate dish's rows
# are merged into the kept dish (rows pointing at a missing tag or course are dropped, not copied).
_DISH_ASSOCIATIONS = (("dish_tags", "tag_id", "tags"), ("dish_courses", "course_type_id", "course_types"))


def run_auto_migrations(engine: Engine) -> None:
    """Legacy (pre-Alembic) fix-ups: missing columns, default statuses, duplicate dishes, unique index.

    Precondition: every table already exists. The only caller, `app.core.db_bootstrap`, runs
    `Base.metadata.create_all` first, so missing tables are created from the models (with the right
    types for each dialect) and never here (#110). On SQLite the fix-ups run with `foreign_keys=ON`
    (#64), like the app engine, so deleting a duplicate dish cascades instead of leaving orphans.
    """
    inspector = inspect(engine)
    table_names = inspector.get_table_names()
    with engine.connect() as conn:
        sqlite = conn.dialect.name == "sqlite"
        if sqlite:
            # PRAGMA foreign_keys is a no-op inside a transaction: set it before the fix-ups begin.
            fk_before = conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
        try:
            with conn.begin():
                _run_fixups(conn, inspector, table_names)
        finally:
            if sqlite:
                conn.exec_driver_sql(f"PRAGMA foreign_keys={'ON' if fk_before else 'OFF'}")
                conn.commit()


def _run_fixups(conn: Connection, inspector, table_names: list[str]) -> None:
    if "dish_status_lookups" in table_names:
        columns = [c["name"] for c in inspector.get_columns("dish_status_lookups")]
        if "is_default" not in columns:
            conn.execute(text("ALTER TABLE dish_status_lookups ADD COLUMN is_default BOOLEAN DEFAULT FALSE"))

    if "dish_statuses" in table_names:
        columns = [c["name"] for c in inspector.get_columns("dish_statuses")]
        if "is_default" not in columns:
            conn.execute(text("ALTER TABLE dish_statuses ADD COLUMN is_default BOOLEAN DEFAULT FALSE"))

    if "dish_status_lookups" in table_names and "dish_statuses" in table_names:
        conn.execute(text("UPDATE dish_status_lookups SET is_default = TRUE WHERE code = 'ok'"))
        conn.execute(text("UPDATE dish_status_lookups SET is_default = FALSE WHERE code != 'ok'"))
        conn.execute(text("""
            UPDATE dish_statuses 
            SET is_default = TRUE 
            WHERE status_lookup_id IN (SELECT id FROM dish_status_lookups WHERE code = 'ok')
              AND household_id NOT IN (SELECT household_id FROM dish_statuses WHERE is_default = TRUE)
        """))

    # Issue #17: Case-insensitive, whitespace-trimmed unique index on dishes per household
    if "dishes" in table_names:
        # Deduplicate any pre-existing duplicate dishes per household before creating the unique index
        duplicates = conn.execute(text("""
            SELECT household_id, LOWER(TRIM(title)) AS norm_title
            FROM dishes
            GROUP BY household_id, LOWER(TRIM(title))
            HAVING COUNT(*) > 1
        """)).fetchall()

        for dup_row in duplicates:
            h_id = dup_row[0]
            norm_title = dup_row[1]
            dish_rows = conn.execute(
                text("""
                    SELECT id FROM dishes
                    WHERE household_id = :h_id AND LOWER(TRIM(title)) = :norm_title
                    ORDER BY id ASC
                """),
                {"h_id": h_id, "norm_title": norm_title}
            ).fetchall()

            if len(dish_rows) > 1:
                keeper_id = dish_rows[0][0]
                dup_ids = [r[0] for r in dish_rows[1:]]
                for dup_id in dup_ids:
                    conn.execute(
                        text("""
                            DELETE FROM meal_slot_dishes
                            WHERE dish_id = :dup_id
                              AND meal_slot_id IN (SELECT meal_slot_id FROM meal_slot_dishes WHERE dish_id = :keeper_id)
                        """),
                        {"dup_id": dup_id, "keeper_id": keeper_id}
                    )
                    conn.execute(
                        text("UPDATE meal_slot_dishes SET dish_id = :keeper_id WHERE dish_id = :dup_id"),
                        {"dup_id": dup_id, "keeper_id": keeper_id}
                    )
                    conn.execute(
                        text("""
                            DELETE FROM dish_member_preferences
                            WHERE dish_id = :dup_id
                              AND member_id IN (SELECT member_id FROM dish_member_preferences WHERE dish_id = :keeper_id)
                        """),
                        {"dup_id": dup_id, "keeper_id": keeper_id}
                    )
                    conn.execute(
                        text("UPDATE dish_member_preferences SET dish_id = :keeper_id WHERE dish_id = :dup_id"),
                        {"dup_id": dup_id, "keeper_id": keeper_id}
                    )
                    for table, other, parent in _DISH_ASSOCIATIONS:
                        if table not in table_names:
                            continue
                        conn.execute(
                            text(f"""
                                INSERT INTO {table} (dish_id, {other})
                                SELECT :keeper_id, {other} FROM {table}
                                WHERE dish_id = :dup_id
                                  AND {other} NOT IN (SELECT {other} FROM {table} WHERE dish_id = :keeper_id)
                                  AND {other} IN (SELECT id FROM {parent})
                            """),
                            {"dup_id": dup_id, "keeper_id": keeper_id}
                        )
                        conn.execute(text(f"DELETE FROM {table} WHERE dish_id = :dup_id"), {"dup_id": dup_id})
                    conn.execute(text("DELETE FROM dishes WHERE id = :dup_id"), {"dup_id": dup_id})

        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_dishes_household_lower_title ON dishes (household_id, LOWER(TRIM(title)))"))

