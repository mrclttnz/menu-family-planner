# ==============================================================================
# menu-design-db-utilities: service container for database operations
# (daily backup today; other maintenance jobs can be added later).
#
# Based on the same PostgreSQL major as the database (16): pg_dump refuses to
# dump a server newer than itself, so keep this tag in sync with the compose
# `postgres` service.
# ==============================================================================
# By tag, not digest (#83): a rebuild picks up 16.x patch releases and Alpine security fixes.
FROM postgres:16-alpine

# tzdata: schedules run in BACKUP_TZ, not in UTC.
# Unprivileged user; its numeric ids must match the owner of the host backup folder.
RUN apk add --no-cache tzdata \
    && addgroup -g 10002 -S dbutils \
    && adduser -S -u 10002 -G dbutils -h /home/dbutils -s /bin/sh dbutils

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY bin/backup.sh /usr/local/bin/backup-now
COPY bin/healthcheck.sh /usr/local/bin/healthcheck
RUN chmod 0755 /usr/local/bin/entrypoint.sh /usr/local/bin/backup-now /usr/local/bin/healthcheck

USER dbutils:dbutils
WORKDIR /home/dbutils

# Replaces the postgres image entrypoint (we never run a server here).
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

HEALTHCHECK --interval=1h --timeout=10s --start-period=1m --retries=1 \
  CMD ["/usr/local/bin/healthcheck"]
