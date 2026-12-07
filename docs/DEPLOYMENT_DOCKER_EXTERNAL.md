# Production Deployment Runbook: QNAP NAS + Docker Hub + Cloudflare Tunnel

> **Target Environment**: QNAP NAS (Container Station / Docker Compose over SSH)  
> **Image Registry**: Docker Hub (`<username>/menu-design-app:<tag>`)  
> **Ingress & TLS**: Cloudflare Zero Trust Tunnel (`cloudflared` container, zero open router ports)  
> **Database**: PostgreSQL 16 Alpine with Docker named volume (`menu_design_postgres_data`) + LAN access  

---

## 1. Deployment Architecture

```mermaid
flowchart TD
    subgraph Internet["Internet & External Users"]
        Client["Mobile / Desktop Browser"]
        CF["Cloudflare Edge Network\n(Automatic SSL/TLS Termination)"]
    end

    subgraph QNAP["QNAP NAS (Local LAN)"]
        subgraph DockerCompose["Docker Compose Stack (docker-compose.prod.yml)"]
            Tunnel["tunnel (cloudflare/cloudflared:2026.10.7)\nFixed IP 172.29.20.3 on tunnel_net\nSecure outbound tunnel to Cloudflare"]
            App["app (FastAPI + React SPA)\nPort 8000 internal only (not published) + tunnel_net"]
            DB["postgres (postgres:16-alpine)\nPort 5432 (LAN only) + db_net"]
            Utils["db-utilities (menu-design-db-utilities)\nDaily pg_dump backup + retention\ndb_net only, non-root"]
        end

        Vol[("Persistent Volume\nmenu_design_postgres_data")]
        BackupDir[("Backup folder\n/share/Container/menu-design/db_backup")]
        LANClient["Internal LAN Client\n(DBeaver / pgAdmin / LAN IP)"]
    end

    Client -->|HTTPS| CF
    CF <==>|"Encrypted Outbound Tunnel (zero router ports)"| Tunnel
    Tunnel -->|"HTTP app:8000 (tunnel_net)"| App
    App -->|"db_net (PostgreSQL Protocol)"| DB
    DB --> Vol
    Utils -->|"pg_dump (db_net)"| DB
    Utils --> BackupDir
    LANClient -.->|"Direct LAN access :5432"| DB
```

### Key Security and Architecture Features:
1. **Zero open router ports**: No port forwarding is needed on a home/corporate router. Cloudflare Tunnel establishes an encrypted outbound connection to Cloudflare's servers.
2. **PostgreSQL isolated but reachable on the LAN**: The database talks to the application directly over a dedicated bridge network (`db_net`). Port `5432` is exposed on the QNAP host interface only for access from internal LAN clients (DBeaver, pgAdmin), and stays completely invisible from the internet.
3. **Non-root container**: The application image runs as an unprivileged Linux user (`appuser:appgroup`, UID 10001).
4. **Lightweight build distributed via Docker Hub**: The NAS does not run Node/Python builds; it receives the already-built image from Docker Hub.
5. **Guaranteed persistence**: PostgreSQL data lives in a native Docker volume (`menu_design_postgres_data`) allocated in the QNAP storage pool.
6. **Automatic backups that survive reboots**: the `db-utilities` container runs the daily database backup. Being part of the compose stack (`restart: unless-stopped`) it comes back with Container Station after every NAS reboot, with no dependency on the QNAP crontab (which is not persistent).

---

## 2. Prerequisites

1. **Development workstation (local PC)**:
   - Docker installed with `buildx` support (or standard `docker build`).
   - An active [Docker Hub](https://hub.docker.com) account.
2. **QNAP NAS**:
   - **Container Station** installed and up to date from the QNAP App Center.
   - SSH access enabled (QNAP Control Panel -> Network & File Services -> Telnet/SSH).
   - Fixed QNAP IP address, or one reserved via DHCP (e.g. `192.168.1.100`).
3. **Cloudflare Zero Trust**:
   - A Cloudflare account with your domain (e.g. `yourdomain.com`).
   - Zero Trust Dashboard -> **Networks** -> **Tunnels** -> create a Tunnel (type `Cloudflared`) and copy the **Tunnel Token**.

---

## 3. Step-by-Step Deployment Guide

### Phase 1: Build and Push the Image to Docker Hub (from the local PC)

From the project root folder on your development PC:

1. Log in to Docker Hub:
   ```bash
   docker login
   ```

2. Run the build-and-push script, specifying your Docker Hub username (and an optional tag, e.g. `v1.0.0` or `latest`):
   ```bash
   ./scripts/build_and_push_dockerhub.sh <your-dockerhub-username> latest
   ```
   *Note: the script builds and pushes two images, `menu-design-app` and `menu-design-db-utilities` (backup/service container, built from `db-utilities/`), both multi-architecture (`linux/amd64` and `linux/arm64`) and compatible with any QNAP processor.*

---

### Phase 2: Set Up the Folder on the QNAP

Log in to the QNAP via SSH (or use QNAP File Station):

1. Connect via SSH:
   ```bash
   ssh admin@<QNAP_IP>
   ```

2. Create the application folder (for example in the QNAP `Container` share):
   ```bash
   mkdir -p /share/Container/menu-design
   cd /share/Container/menu-design
   ```

3. Copy the required files to the QNAP:
   - `docker-compose.prod.yml.example` (to be renamed `docker-compose.prod.yml`; the real file is ignored by git)
   - `.env.production.example` (to be renamed `.env.production`)
   - `scripts/create_backup_role.sh` (creates the read-only backup role, see the backup test in Phase 5)

   *You can transfer them via SCP, SFTP, or by creating them directly on the QNAP with a text editor (`nano` / `vi`).*

4. Create the `.env.production` file:
   ```bash
   cp .env.production.example .env.production
   chmod 600 .env.production
   nano .env.production
   ```

5. Create the backup folder and give it to the user the `db-utilities` container runs as (UID/GID `10002`), otherwise the container refuses to start with "not a writable directory":
   ```bash
   mkdir -p /share/Container/menu-design/db_backup
   chown 10002:10002 /share/Container/menu-design/db_backup
   ```

---

### Phase 3: Configure the Environment Variables (`.env.production`)

Fill in the following parameters in `/share/Container/menu-design/.env.production`:

```dotenv
# Name of the image uploaded to Docker Hub
APP_IMAGE=<your-dockerhub-username>/menu-design-app:latest

# PostgreSQL port on the QNAP (reachable from the LAN)
# The app's port 8000 is NOT published on the host: the app is reachable only via Cloudflare Tunnel
POSTGRES_PORT_MAPPING=5432:5432

# JWT signing key (generate a secure string of at least 32 characters)
# Command to generate it on the PC: openssl rand -hex 32
SECRET_KEY=replace_with_a_random_secret_key_at_least_32_characters!

# Allowed CORS origins (public domain of the Tunnel)
CORS_ORIGINS=http://localhost:8000,https://menu.yourdomain.com

# PostgreSQL credentials for the container
POSTGRES_DB=menu_design
POSTGRES_USER=menu_user
POSTGRES_PASSWORD=a_strong_database_password_on_qnap!

# Login/registration rate limiting (requests per minute per IP)
AUTH_RATE_LIMIT_PER_MINUTE=10
# Per-account login throttle (ADR-0002): failed logins per email allowed in the window (seconds)
AUTH_ACCOUNT_FAILED_LOGIN_LIMIT=10
AUTH_ACCOUNT_WINDOW_SECONDS=900

# IP of the cloudflared container ONLY, as a /32 (never the whole Docker subnet).
# Must match `ipv4_address` of the `tunnel` service in the compose file (see below).
TRUSTED_PROXY_IPS=172.29.20.3/32

# Cloudflare Zero Trust token (obtained from the Cloudflare Dashboard)
TUNNEL_TOKEN=eyJhIjoi...your_full_cloudflare_token...

# Backup container (menu-design-db-utilities)
DB_UTILITIES_IMAGE=<your-dockerhub-username>/menu-design-db-utilities:latest
BACKUP_DIR=/share/Container/menu-design/db_backup   # host folder, owned by 10002:10002
BACKUP_TIME=03:00                                   # daily, HH:MM (24h) in BACKUP_TZ
BACKUP_TZ=Europe/Rome
BACKUP_RETENTION_DAYS=90                            # older dumps are deleted after a successful backup
BACKUP_DB_USER=menu_backup                          # read-only role, created with scripts/create_backup_role.sh
BACKUP_DB_PASSWORD=<openssl rand -hex 24>           # its own password, never POSTGRES_PASSWORD
```

---

### Phase 3b: Fixed Tunnel IP and `TRUSTED_PROXY_IPS`

Behind the tunnel all requests come from the `cloudflared` container: without `TRUSTED_PROXY_IPS` all users share the same rate-limit counter. The value must be the IP of the `cloudflared` container only, with `/32`, and it must be pinned in the compose file so it does not change on restart:

1. If the network already exists, read its name and subnet (the name is `<folder>_tunnel_net`):
   ```bash
   docker inspect -f '{{range $n, $net := .NetworkSettings.Networks}}{{$n}} {{$net.IPAddress}}{{"\n"}}{{end}}' menu-design-tunnel
   docker network inspect <network_name> -f '{{range .IPAM.Config}}{{.Subnet}} {{.Gateway}}{{end}}'
   ```
2. In `docker-compose.prod.yml` set `ipv4_address` of the `tunnel` service (a free IP inside the subnet) and declare the same subnet/gateway in `networks.tunnel_net.ipam`. If the network already exists the subnet must match **exactly** (e.g. `/22`, not `/24`), otherwise Docker reports a conflict and a `down` (without `-v`) is needed before the new `up`.
3. Set `TRUSTED_PROXY_IPS=<ipv4_address>/32` in `.env.production`.

---

### Phase 4: Start the Stack on the QNAP

From the `/share/Container/menu-design/` folder:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production up -d
```

> **Alternative from the Container Station UI (Web GUI)**:
> If you prefer to use the QNAP graphical interface:
> 1. Open **Container Station** -> **Applications** -> **Create**.
> 2. Name it `menu-design`.
> 3. Paste the contents of `docker-compose.prod.yml`.
> 4. In the environment variables section, add the variables configured in `.env.production`.
> 5. Click **Create**.

---

### Phase 5: Configure the Public Hostname on Cloudflare

In the **Cloudflare Zero Trust** dashboard:
1. Go to **Networks** -> **Tunnels** and select the tunnel started on the QNAP (its status will be `HEALTHY`).
2. Open the **Public Hostname** tab and click **Add a public hostname**.
3. Configure:
   - **Subdomain**: `menu`
   - **Domain**: `yourdomain.com`
   - **Path**: *(leave empty)*
   - **Service Type**: `HTTP`
   - **URL**: `app:8000` *(because the tunnel container is on the same `tunnel_net` Docker network as the `app` container)*
4. Save the configuration.

---

## 4. Verification and Acceptance Testing

1. **Check container status**:
   ```bash
   docker compose -f docker-compose.prod.yml ps
   ```
   *Expected output:*
   ```text
   NAME                   IMAGE                                STATUS                    PORTS
   menu-design-app           myuser/menu-design-app:latest              Up (healthy)              8000/tcp
   menu-design-db-utilities  myuser/menu-design-db-utilities:latest     Up (healthy)              
   menu-design-postgres      postgres:16-alpine                         Up (healthy)              0.0.0.0:5432->5432/tcp
   menu-design-tunnel        cloudflare/cloudflared:2026.10.7           Up                        
   ```

2. **HTTP healthcheck test**:
   ```bash
   # Port 8000 is not published on the host: run the test inside the container
   docker compose -f docker-compose.prod.yml exec app curl -i http://localhost:8000/health
   # Response: HTTP/1.1 200 OK {"status":"ok","app":"Menu Design API","version":"1.0.0"}
   ```

3. **External connection test through Cloudflare**:
   From a smartphone (4G/5G network) or an external browser, open:
   `https://menu.yourdomain.com`
   - Check that the React SPA interface loads instantly.
   - Log in or create the first household.

4. **PostgreSQL connection test from the LAN**:
   From DBeaver / pgAdmin on a computer on the same local network as the QNAP:
   - Host: `<QNAP_IP>`
   - Port: `5432`
   - Database: `menu_design`
   - User: `menu_user`
   - Password: `<POSTGRES_PASSWORD>`

5. **Backup test**. First, once per database, create the read-only backup role (idempotent; re-run it to rotate the password). Run it from `/share/Container/menu-design`: it reads `BACKUP_DB_USER` and `BACKUP_DB_PASSWORD` from `./.env.production`, so the password is never typed:
   ```bash
   sh ./create_backup_role.sh
   ```
   It must end with `Role menu_backup ready (read-only)`. It refuses (exit code not 0) a `BACKUP_DB_USER` that is a superuser or owns the database or its tables, e.g. `menu_user`. Then:
   ```bash
   docker compose -f docker-compose.prod.yml exec -T db-utilities backup-now
   ls -l /share/Container/menu-design/db_backup/
   ```
   A new `backup_YYYYMMDD_HHMMSS.sql` file must appear and the log must end with `OK: ... bytes`. `docker compose -f docker-compose.prod.yml exec -T db-utilities printenv PGUSER` must print `menu_backup` (not the application user). `docker compose -f docker-compose.prod.yml logs db-utilities` also shows the time of the next scheduled backup.

---

## 5. Operations and Maintenance (Day-2 Operations)

### Updating the Application with a New Release

When you release a new version of the code:
1. On your development PC, build and publish the new version:
   ```bash
   ./scripts/build_and_push_dockerhub.sh <your-dockerhub-username> latest
   ```
2. On the QNAP via SSH:
   ```bash
   cd /share/Container/menu-design
   docker compose -f docker-compose.prod.yml pull app db-utilities
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d app db-utilities
   ```
   (`db-utilities` rarely changes; if you did not touch `db-utilities/`, pulling and restarting `app` alone is enough.)

### Database migrations (Alembic)

The image applies schema migrations automatically at start (`backend/docker-entrypoint.sh` -> `python -m app.core.db_bootstrap`); on failure the container exits instead of serving.
- **Before the first deploy of the Alembic-enabled image (and before any release with a new revision) take a backup** (see "PostgreSQL Database Backup" below). The first start stamps the existing database as baseline `0001` after applying the legacy fix-ups, which include a destructive de-duplication of dishes with the same title: if duplicates exist the container refuses to start until you set `ALLOW_LEGACY_DEDUP=true` for that one start (remove it afterwards).
- Check `docker compose -f docker-compose.prod.yml logs app`: `Pre-Alembic database detected` (first time only) and `Database is at Alembic head`.
- Rollback: redeploy the previous image tag (safe, it ignores `alembic_version`); never `alembic downgrade` past `0001` on real data; restore the backup only if data was affected. Details: `docs/DEPLOYMENT_RUNBOOK.md` section 5b.

### Viewing the Logs
```bash
# Streaming application logs
docker compose -f docker-compose.prod.yml logs -f app

# PostgreSQL database logs
docker compose -f docker-compose.prod.yml logs -f postgres

# Cloudflare tunnel logs
docker compose -f docker-compose.prod.yml logs -f tunnel

# Backup container logs (schedule, each backup, retention, errors)
docker compose -f docker-compose.prod.yml logs -f db-utilities
```

### PostgreSQL Database Backup
The backup is done by the `db-utilities` container (`menu-design-db-utilities`), started with the rest of the stack. Nothing to schedule on the QNAP: do **not** use `crontab` for this (the QNAP crontab does not reliably survive a reboot).

- **When**: every day at `BACKUP_TIME` (default `03:00`) in `BACKUP_TZ` (default `Europe/Rome`). **Catch-up** (#83): when the container starts and the last successful backup is missing or older than 24 hours (e.g. the NAS was off or rebooting at `03:00`), it runs one backup right away, then follows the daily schedule; so after a missed night the backup happens as soon as the stack is back. If that catch-up fails (e.g. the database is still starting), it is retried once after 30 minutes, unless the daily run comes first.
- **What**: a plain SQL dump (`pg_dump`) written to `/share/Container/menu-design/db_backup/backup_YYYYMMDD_HHMMSS.sql`. The files are created with mode `0600` and owned by UID `10002`: read them as `admin`/root.
- **Failures**: the dump is written to a temporary file and renamed only when `pg_dump` succeeded and the file is complete, so a failed run never leaves a truncated backup. The error is in the container log, and the container turns `unhealthy` if there has been no successful backup for 36 hours. A long dump does not: the scheduler keeps its heartbeat while the backup runs. `docker stop` during a scheduled or catch-up dump ends it and removes the temporary file (a manual `backup-now` started with `docker exec` and still running is killed instead, and its `backup_*.sql.partial.*` file is removed by a later successful backup once it is a day old). Once the dump is saved, a failure of the bookkeeping that follows (the `.last_success` marker, retention) is logged as a warning, not as a failed backup.
- **Retention**: dumps older than `BACKUP_RETENTION_DAYS` (default `90`) are deleted, only after a successful backup. Age is counted in whole days (`find -mtime +N`): with `90`, a dump is deleted once it is 91 days old, so about 91 daily dumps are kept. Only `backup_*.sql` files in that folder are ever deleted.
- **Folder variable**: `BACKUP_DIR` in `.env.production` is the **host** folder; the compose file mounts it on `/backups` inside the container, which is the path the container logs show. The name was kept (no rename, no change on the NAS).
- **Image updates**: the image is built on `postgres:16-alpine` by tag, not by digest, so a rebuild (`scripts/build_and_push_dockerhub.sh`) picks up PostgreSQL 16 patch releases and Alpine security fixes; the major (16) must stay equal to the `postgres` service. Both published images are multi-architecture (`linux/amd64`, `linux/arm64`; manifests checked 2026-12-08). CI runs `shellcheck` on the scripts and builds both images (job `Containers`).
- **Credentials**: it connects as the read-only role `BACKUP_DB_USER` (default `menu_backup`, issue #71), never with the application credentials. The role has `CONNECT` on the database and membership of `pg_read_all_data` (PostgreSQL 14+), so tables and sequences added by future migrations are backed up with no extra `GRANT`; `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE`/`ALTER`/`DROP` and `CREATE` in the `public` schema fail with permission denied. What it can still do (PostgreSQL defaults granted to every role): create temporary tables in its own session and connect to the server's other databases (`postgres`, `template1`); and `pg_read_all_data` also lets it read system catalogs, including the SCRAM password hashes in `pg_authid`. That is why the application password must be long and random (a SCRAM hash of a random 24+ character password cannot be cracked; an old `md5...` hash would be directly usable, see RP-04). It is created by `scripts/create_backup_role.sh` (see the backup test in Phase 5), which reads the password from `.env.production` or the environment, never from the command line, and keeps it out of the server log. Restores always use the application/admin role (`menu_user`), never this one.
- **Rotating the backup password**: change `BACKUP_DB_PASSWORD` in `.env.production`, re-run `sh ./create_backup_role.sh`, then `docker compose -f docker-compose.prod.yml --env-file .env.production up -d db-utilities`.

Day-to-day commands (from `/share/Container/menu-design`):
```bash
# Take a backup right now (e.g. before a release)
docker compose -f docker-compose.prod.yml exec -T db-utilities backup-now

# Last backups, next scheduled run, health
ls -lh /share/Container/menu-design/db_backup/ | tail
docker compose -f docker-compose.prod.yml logs --tail 20 db-utilities
docker inspect --format '{{.State.Health.Status}}' menu-design-db-utilities
```

To change time, time zone or retention, edit `.env.production` and run `docker compose -f docker-compose.prod.yml --env-file .env.production up -d db-utilities`.

**Migrating from the old cron-based backup**: remove the old `pg_dump` line from the QNAP crontab (`/etc/config/crontab`, then `crontab /etc/config/crontab`), otherwise you get two backups per day.

The backups sit on the same NAS as the database: copy the `db_backup` folder to another device or cloud storage (e.g. QNAP Hybrid Backup Sync) to be protected against NAS failure or loss.

### Restore a PostgreSQL Backup
The dump is a plain SQL file, so restoring it over a database that already has tables would fail with "already exists" errors. Restore into a freshly recreated database, with the app stopped:
```bash
cd /share/Container/menu-design
BACKUP=/share/Container/menu-design/db_backup/backup_YYYYMMDD_HHMMSS.sql   # the file to restore (run as admin/root: the dumps are 0600, owner UID 10002)

# 1. Stop the app (keep postgres running) so nothing writes during the restore
docker compose -f docker-compose.prod.yml stop app

# 2. Recreate the empty database
docker compose -f docker-compose.prod.yml exec -T postgres psql -U menu_user -d postgres -c "DROP DATABASE menu_design WITH (FORCE);"
docker compose -f docker-compose.prod.yml exec -T postgres psql -U menu_user -d postgres -c "CREATE DATABASE menu_design OWNER menu_user;"

# 3. Load the dump (-T is required: the file is fed through stdin)
docker compose -f docker-compose.prod.yml exec -T postgres psql -U menu_user -d menu_design -v ON_ERROR_STOP=1 < "$BACKUP"

# 4. Start the app again (the entrypoint checks the Alembic version) and verify
docker compose -f docker-compose.prod.yml --env-file .env.production up -d app
docker compose -f docker-compose.prod.yml logs --tail 20 app
```
A dump taken after S34 contains `alembic_version`, so the restored database is already stamped. A dump from before the first Alembic start has no `alembic_version`: the app will stamp it again at the next start (see "Database migrations (Alembic)" above). For a gzip dump use `gunzip < file.sql.gz | docker compose ... exec -T postgres psql ...`.

### Restarting or Stopping the Stack
```bash
# Restart the whole stack
docker compose -f docker-compose.prod.yml restart

# Stop the stack, preserving all data volumes
docker compose -f docker-compose.prod.yml down
```
