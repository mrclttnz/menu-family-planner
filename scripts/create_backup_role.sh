#!/bin/sh
# Create (or update) the read-only PostgreSQL role used by the db-utilities backup
# container (issue #71). Run once on the Docker host, from the folder that holds
# .env.production (on the QNAP: /share/Container/menu-design):
#
#   sh ./create_backup_role.sh            # QNAP: script copied next to .env.production
#   sh ./scripts/create_backup_role.sh    # from a checkout of the repository
#
# BACKUP_DB_USER (default menu_backup) and BACKUP_DB_PASSWORD are taken from the
# environment if set, otherwise from ./.env.production (ENV_FILE to use another file),
# so the password is never typed on a command line. POSTGRES_CONTAINER defaults to
# menu-design-postgres. Idempotent: re-running it only resets the password and
# re-applies the grants, so it is also the way to rotate the backup password.
#
# The role gets LOGIN, CONNECT on the application database and membership of
# pg_read_all_data (PostgreSQL 14+): SELECT on every table, view and sequence,
# including the ones future Alembic migrations create, and no write privilege.
# Note: pg_read_all_data also covers system catalogs (e.g. the SCRAM password hashes
# in pg_authid), and like every role it can CREATE TEMP tables and connect to the
# other databases of the server (PostgreSQL defaults granted to PUBLIC).
# Restores keep using the application/admin role (POSTGRES_USER), never this one.
# The script refuses to touch an existing role that is a superuser, the role it
# connects as, or the owner of the database or of any table.
#
# Secrets: the password is passed to the container as an environment variable
# (never on a command line) and read by psql with \getenv; statement and error
# statement logging are switched off for the session so it never reaches the server log.
set -eu

CONTAINER="${POSTGRES_CONTAINER:-menu-design-postgres}"
ENV_FILE="${ENV_FILE:-./.env.production}"

die() { echo "ERROR: $*" >&2; exit 1; }

# Value of KEY in the env file (last occurrence, surrounding quotes removed).
env_value() {
  [ -f "$ENV_FILE" ] || return 0
  sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 | sed -e "s/^'\(.*\)'\$/\1/" -e 's/^"\(.*\)"$/\1/'
}

if [ -z "${BACKUP_DB_PASSWORD:-}" ]; then
  BACKUP_DB_PASSWORD="$(env_value BACKUP_DB_PASSWORD)"
fi
if [ -z "${BACKUP_DB_USER:-}" ]; then
  BACKUP_DB_USER="$(env_value BACKUP_DB_USER)"
fi
ROLE="${BACKUP_DB_USER:-menu_backup}"

[ -n "${BACKUP_DB_PASSWORD:-}" ] || die "BACKUP_DB_PASSWORD is not set (environment or $ENV_FILE)"
case "$BACKUP_DB_PASSWORD" in CHANGEME*) die "BACKUP_DB_PASSWORD is still the placeholder" ;; esac
[ "${#BACKUP_DB_PASSWORD}" -ge 16 ] || die "BACKUP_DB_PASSWORD must be at least 16 characters"
case "$ROLE" in
  ''|[!a-z_]*|*[!a-z0-9_]*) die "BACKUP_DB_USER must match [a-z_][a-z0-9_]*, got '$ROLE'" ;;
esac
[ "${#ROLE}" -le 63 ] || die "BACKUP_DB_USER must be at most 63 characters"
export BACKUP_DB_PASSWORD

# Inside the official postgres image, POSTGRES_USER is the superuser created at init
# and local socket connections need no password.
docker exec -i -e BACKUP_DB_PASSWORD "$CONTAINER" \
  sh -c 'exec psql -X -q -v ON_ERROR_STOP=1 -v role="$1" -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}"' \
  sh "$ROLE" <<'SQL'
SET log_statement = 'none';
SET log_min_duration_statement = -1;
SET log_min_error_statement = panic;
\getenv pw BACKUP_DB_PASSWORD
\if :{?pw}
\else
  \echo 'BACKUP_DB_PASSWORD did not reach the container'
  DO $$ BEGIN RAISE EXCEPTION 'create_backup_role: refused'; END $$;
\endif
-- Never take over a role that has another job (superuser, ourselves, an owner).
SELECT EXISTS (
  SELECT 1 FROM pg_roles r WHERE r.rolname = :'role' AND (
    r.rolsuper OR r.rolname = current_user
    OR EXISTS (SELECT 1 FROM pg_database d WHERE d.datdba = r.oid)
    OR EXISTS (SELECT 1 FROM pg_class c WHERE c.relowner = r.oid))
) AS unsafe \gset
\if :unsafe
  \echo 'Refusing: role' :role 'is a superuser, the connecting role, or owns the database or tables. Choose another BACKUP_DB_USER.'
  DO $$ BEGIN RAISE EXCEPTION 'create_backup_role: refused'; END $$;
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
