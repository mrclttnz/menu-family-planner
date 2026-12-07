"""Helpers for tests that run on both SQLite and PostgreSQL 16 (Issue #60).

The PostgreSQL variant of a test carries the `postgres` marker and needs `TEST_POSTGRES_URL` (see
tests/conftest.py); without it the variant is skipped, unless `REQUIRE_POSTGRES=1` (the CI job), where
it fails instead so that job can never go green by skipping everything.
"""
import pytest
from sqlalchemy import text

SQLITE = "sqlite"
POSTGRESQL = "postgresql"

# Use as `params=` of an engine fixture, or through ON_BOTH_DIALECTS for the API `db_session`.
DIALECTS = [SQLITE, pytest.param(POSTGRESQL, marks=pytest.mark.postgres)]

# Runs an API test (fixtures `db_session` -> `client` -> `auth_headers`) once per dialect.
ON_BOTH_DIALECTS = pytest.mark.parametrize("db_session", DIALECTS, indirect=True)


def index_definitions(engine, table: str) -> dict[str, str]:
    """Name -> SQL of the explicitly created indexes of `table` (the inspector cannot reflect expression
    indexes on SQLite). On PostgreSQL the indexes backing primary keys and unique constraints are listed
    too, so only compare results of the same dialect."""
    if engine.dialect.name == SQLITE:
        sql = "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = :t AND sql IS NOT NULL"
    else:
        sql = "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = :t"
    with engine.connect() as conn:
        return {name: definition for name, definition in conn.execute(text(sql), {"t": table})}


def is_unique_lower_trim_index(definition: str | None) -> bool:
    """Unique index on (household_id, lower(trim(title))). SQLite keeps the DDL as written
    (`LOWER(TRIM(title))`); PostgreSQL renders it as `lower(TRIM(BOTH FROM title))`."""
    if definition is None:
        return False
    normalized = "".join(definition.lower().replace("both from ", "").split())
    return normalized.startswith("createuniqueindex") and "household_id" in normalized and "lower(trim(title))" in normalized
