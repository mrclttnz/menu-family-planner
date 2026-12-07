#!/bin/sh
# Plain-SQL backup of the application database, with retention.
# Installed as /usr/local/bin/backup-now: run by the entrypoint scheduler and by hand
# (docker compose exec db-utilities backup-now).
#
# - writes to a .partial file and renames it only if pg_dump succeeded and the
#   dump is complete, so a failed run never leaves a truncated backup behind;
# - deletes dumps older than BACKUP_RETENTION_DAYS only after a successful run.
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-90}"
export PGCONNECT_TIMEOUT="${PGCONNECT_TIMEOUT:-10}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [backup] $*"; }

case "$RETENTION_DAYS" in
  ''|*[!0-9]*|0) log "ERROR: BACKUP_RETENTION_DAYS must be a positive integer, got '$RETENTION_DAYS'"; exit 1 ;;
esac
[ -d "$BACKUP_DIR" ] && [ -w "$BACKUP_DIR" ] || { log "ERROR: $BACKUP_DIR is not a writable directory"; exit 1; }

umask 077
ts="$(date +%Y%m%d_%H%M%S)"
final="$BACKUP_DIR/backup_${ts}.sql"
partial="$final.partial.$$"
# Removed on any exit, including docker stop (TERM) during the dump: BusyBox ash does not run an EXIT trap
# when killed by a signal, so TERM/INT get their own (#83).
trap 'rm -f "$partial"' EXIT
trap 'rm -f "$partial"; exit 1' INT TERM

log "Dumping ${PGDATABASE:-?} from ${PGHOST:-?}"
if ! pg_dump > "$partial"; then
  log "ERROR: pg_dump failed, no backup written"
  exit 1
fi

# A complete plain dump ends with this marker; an empty or cut file does not.
if [ ! -s "$partial" ] || ! tail -n 5 "$partial" | grep -q 'PostgreSQL database dump complete'; then
  log "ERROR: dump is empty or incomplete, discarded"
  exit 1
fi

mv "$partial" "$final"
trap - EXIT INT TERM
log "OK: $final ($(wc -c < "$final") bytes)"

# From here the backup is safe on disk: bookkeeping problems are logged, never a failed run (#83).
touch "$BACKUP_DIR/.last_success" || log "WARNING: could not update .last_success (the healthcheck may flag it)"

# Retention (after a successful backup only) and leftovers of killed runs. `-mtime +N` matches files whose
# age, in whole days rounded down, is greater than N: with N=90 a dump is deleted once it is 91 days old.
# find's own status is checked (in a pipe only the last command's would count).
removed="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' -mtime +"$RETENTION_DAYS" -print -delete)" \
  || log "WARNING: retention cleanup failed"
deleted="$(printf '%s' "$removed" | grep -c . || true)"
[ "$deleted" -eq 0 ] || log "Retention: deleted $deleted backup(s) older than $RETENTION_DAYS days"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql.partial.*' -mtime +1 -delete \
  || log "WARNING: cleanup of leftover partial files failed"
exit 0
