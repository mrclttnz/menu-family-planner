#!/bin/sh
# Container entrypoint and scheduler. Validates the configuration, then runs the
# daily backup at BACKUP_TIME (local time in TZ) in a loop, as an unprivileged user.
#
# Why not crond: BusyBox crond does not run jobs unless it runs as root.
#
# Adding a future job: ship a script in bin/ (installed in /usr/local/bin) and
# call it from the loop at the bottom, with its own schedule variable.
set -eu

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') [db-utilities] $*"; }
die() { log "ERROR: $*"; exit 1; }

BACKUP_TIME="${BACKUP_TIME:-03:00}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
TZ="${TZ:-Europe/Rome}"
export TZ BACKUP_DIR

# Time: strict HH:MM, 24h.
case "$BACKUP_TIME" in
  [01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]) ;;
  *) die "BACKUP_TIME must be HH:MM (24h), got '$BACKUP_TIME'" ;;
esac

# Time zone: must be a real zoneinfo name (letters, digits, / _ + - only).
case "$TZ" in
  *[!A-Za-z0-9/_+-]*|*..*) die "TZ contains invalid characters: '$TZ'" ;;
esac
[ -f "/usr/share/zoneinfo/$TZ" ] || die "unknown time zone TZ='$TZ'"

[ -n "${PGPASSWORD:-}" ] || die "PGPASSWORD is not set"
[ -d "$BACKUP_DIR" ] && [ -w "$BACKUP_DIR" ] \
  || die "$BACKUP_DIR is not a writable directory: on the host run 'chown 10002:10002 <backup folder>'"

# Fail fast on a bad retention value (backup-now re-validates it on every run).
case "${BACKUP_RETENTION_DAYS:-90}" in
  ''|*[!0-9]*|0) die "BACKUP_RETENTION_DAYS must be a positive integer" ;;
esac

# Health reference for the "no successful backup yet" case.
: > /tmp/started

# Epoch of the next BACKUP_TIME strictly after now. Tomorrow's date is taken from
# now+24h, which stays on the right day across DST changes (the run is at a
# fixed clock time, never at a fixed number of seconds).
next_run_epoch() {
  now="$(date +%s)"
  target="$(date -d "$(date +%Y-%m-%d) $BACKUP_TIME:00" +%s)"
  if [ "$target" -le "$now" ]; then
    target="$(date -d "$(date -d "@$((now + 86400))" +%Y-%m-%d) $BACKUP_TIME:00" +%s)"
  fi
  echo "$target"
}

trap 'log "Stopping"; exit 0' TERM INT

log "Started. Daily backup at $BACKUP_TIME ($TZ), retention ${BACKUP_RETENTION_DAYS:-90} days, folder $BACKUP_DIR"
next="$(next_run_epoch)"
log "Next backup: $(date -d "@$next" '+%Y-%m-%d %H:%M:%S')"

while :; do
  : > /tmp/alive   # heartbeat for the healthcheck
  if [ "$(date +%s)" -ge "$next" ]; then
    # A failed run is logged and flagged by the healthcheck, never fatal.
    /usr/local/bin/backup-now || log "Scheduled backup FAILED (see above)"
    next="$(next_run_epoch)"
    log "Next backup: $(date -d "@$next" '+%Y-%m-%d %H:%M:%S')"
  fi
  # Short sleeps (not one long one): robust to clock changes and quick to stop.
  sleep 30 &
  wait $! || true
done
