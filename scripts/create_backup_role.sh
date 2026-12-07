#!/bin/sh
# Create (or update) the read-only PostgreSQL role used by the db-utilities backup
# container (issue #71). Run once on the Docker host, from any folder:
#
#   BACKUP_DB_PASSWORD='<same value as in .env.production>' ./scripts/create_backup_role.sh
#
# Optional: BACKUP_DB_USER (default menu_backup), POSTGRES_CONTAINER (default
# menu-design-postgres). Idempotent: re-running it only resets the password and
# re-applies the grants, so it is also the way to rotate the backup password.
#
# The role gets LOGIN, CONNECT on the application database and membership of
# pg_read_all_data (PostgreSQL 14+): SELECT on every table and sequence, including
# the ones future Alembic migrations create, and nothing else. Restores keep using
# the application/admin role (POSTGRES_USER), never this one.
#
# Secrets: the password is passed to the container as an environment variable
# (never on a command line) and read by psql with \getenv; statement logging is
# switched off for the session so it does not reach the server log.
set -eu

ROLE="${BACKUP_DB_USER:-menu_backup}"
CONTAINER="${POSTGRES_CONTAINER:-menu-design-postgres}"

die() { echo "ERROR: $*" >&2; exit 1; }

[ -n "${BACKUP_DB_PASSWORD:-}" ] || die "BACKUP_DB_PASSWORD is not set"
[ "${#BACKUP_DB_PASSWORD}" -ge 16 ] || die "BACKUP_DB_PASSWORD must be at least 16 characters"
case "$ROLE" in
  ''|[!a-z_]*|*[!a-z0-9_]*) die "BACKUP_DB_USER must match [a-z_][a-z0-9_]*, got '$ROLE'" ;;
esac
export BACKUP_DB_PASSWORD

# Inside the official postgres image, POSTGRES_USER is the superuser created at init
# and local socket connections need no password.
docker exec -i -e BACKUP_DB_PASSWORD "$CONTAINER" \
  sh -c 'exec psql -X -q -v ON_ERROR_STOP=1 -v role="$1" -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}"' \
  sh "$ROLE" <<'SQL'
SET log_statement = 'none';
SET log_min_duration_statement = -1;
\getenv pw BACKUP_DB_PASSWORD
\if :{?pw}
\else
  \echo 'BACKUP_DB_PASSWORD did not reach the container'
  \quit 1
\endif
SELECT format('CREATE ROLE %I LOGIN', :'role')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  INHERIT CONNECTION LIMIT 3 PASSWORD :'pw';
\unset pw
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'role') \gexec
GRANT pg_read_all_data TO :"role";
-- Same default as PostgreSQL 15+, made explicit for databases created on older versions.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
\echo Role :role ready (read-only)
SQL
echo "Done. Set BACKUP_DB_USER=$ROLE and BACKUP_DB_PASSWORD in .env.production, then recreate db-utilities."
