#!/bin/sh
# Healthy when the scheduler loop is alive and the last successful backup is recent.
# Reference time: .last_success if it exists, otherwise the container start, so
# backups that never succeed turn the container unhealthy too.
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
MAX_AGE_HOURS="${BACKUP_HEALTH_MAX_AGE_HOURS:-36}"
now="$(date +%s)"

[ -e /tmp/alive ] && [ $(( now - $(stat -c %Y /tmp/alive) )) -le 300 ] \
  || { echo "scheduler heartbeat missing or stale"; exit 1; }

ref=/tmp/started
[ ! -e "$BACKUP_DIR/.last_success" ] || ref="$BACKUP_DIR/.last_success"
if [ $(( now - $(stat -c %Y "$ref") )) -gt $(( MAX_AGE_HOURS * 3600 )) ]; then
  echo "no successful backup in the last ${MAX_AGE_HOURS}h"
  exit 1
fi
