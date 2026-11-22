#!/bin/sh
# Plain-SQL backup of the application database, with retention.
# Installed as /usr/local/bin/backup-now: runs from cron and by hand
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
trap 'rm -f "$partial"' EXIT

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
trap - EXIT
log "OK: $final ($(wc -c < "$final") bytes)"
touch "$BACKUP_DIR/.last_success"

# Retention (after a successful backup only) and leftovers of killed runs.
deleted="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' -mtime +"$RETENTION_DAYS" -print -delete | wc -l)"
[ "$deleted" -eq 0 ] || log "Retention: deleted $deleted backup(s) older than $RETENTION_DAYS days"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql.partial.*' -mtime +1 -delete
