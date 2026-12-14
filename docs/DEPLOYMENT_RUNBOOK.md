# Deployment & Operations Runbook (`docs/DEPLOYMENT_RUNBOOK.md`)
## Project: Menu Design

> **Bottega Profile**: `forge` (MVP / Standard Application / Moderate-Risk)  
> **Deployment Target**: Self-Hosted Local Stack (PostgreSQL 16 + FastAPI/React) + Cloudflare Tunnel (Remote HTTPS)  
> **Author**: Bottega DevOps & SRE Specialist (`devops-sre`)

---

## 1. Solution Architecture

- **Backend & Frontend**: Single `menu-design-app` container (FastAPI serves both the `/api/v1` APIs and the compiled static React bundle).
- **Database**: PostgreSQL 16 Alpine run locally with a persistent `postgres_data` volume.
  - **LAN access**: Port `5432` is exposed on the server machine to allow direct connections from the home network (e.g. DBeaver, DataGrip, pgAdmin).
  - **Security**: Port `5432` is never exposed to the Internet by the router.
- **Database service container** (production stack only): `menu-design-db-utilities` runs the scheduled database backup on `db_net` (no published ports); see section 5.
- **Secure remote access**: Cloudflare Tunnel (optional/on-demand) to allow secure HTTPS access from a smartphone outside the home, without opening ports on the firewall or home router.

---

## 2. Quick Configuration (.env)

Create your `.env` file from `.env.example`:

```bash
cp .env.example .env
```

Generate a secure secret key and set it in the `.env` file:
```bash
# Generate a 32-byte SECRET_KEY
openssl rand -hex 32
```

In the `.env` file also set a strong password for `POSTGRES_PASSWORD`. Both are mandatory: since S67 (#142) `docker-compose.yml` has no fallback for them, so every compose command stops with an error if either is missing, and with `ENVIRONMENT=production` the app refuses to start with any key published in the repository (the example placeholders, the old compose fallback) or any key containing a placeholder word such as `change`, `generate`, `placeholder` or `example`:
```env
ENVIRONMENT=production
SECRET_KEY=<key_generated_with_openssl>
POSTGRES_DB=menu_design
POSTGRES_USER=menu_user
POSTGRES_PASSWORD=<your_secure_password>
CORS_ORIGINS=http://localhost:8000,http://<SERVER_LOCAL_IP>:8000,https://menu.yourdomain.com
TUNNEL_TOKEN=<optional_cloudflare_token>
AUTH_RATE_LIMIT_PER_MINUTE=10
# Per-account login throttle (ADR-0002): failed logins per email allowed in the window (seconds)
AUTH_ACCOUNT_FAILED_LOGIN_LIMIT=10
AUTH_ACCOUNT_WINDOW_SECONDS=900
MAX_USERS_PER_HOUSEHOLD=50
MAX_MEMBERS_PER_HOUSEHOLD=50
MAX_DISHES_PER_HOUSEHOLD=5000
MAX_TAGS_PER_HOUSEHOLD=500
TRUSTED_PROXY_IPS=<cloudflared_container_IP>/32
```

### Login/registration rate limiting and client IP (SEC-F02)
`POST /api/v1/auth/login` and `/register` are limited to `AUTH_RATE_LIMIT_PER_MINUTE` requests per minute per IP and per endpoint (`429` response with a `Retry-After` header). The state is kept in process memory: the image uses a single uvicorn worker; with multiple workers/replicas the limit would have to move to a shared store. On top of it, login is throttled per account (#35, ADR-0002): after `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` (default 10) failed logins for one email within `AUTH_ACCOUNT_WINDOW_SECONDS` (default 900), that email gets `429` until the oldest failure leaves the window. Both are optional settings with safe defaults, passed to the container by the compose files; to let a household in sooner, restart the app (the state is in memory).

- **Direct LAN access (port 8000)**: leave `TRUSTED_PROXY_IPS` empty or restricted to the proxy; the IP used is the connection's peer address.
- **Behind Cloudflare Tunnel**: `cloudflared` reaches the app over the Docker network, so without configuration all users share the same IP (an attacker would lock everyone out). Set `TRUSTED_PROXY_IPS` to **the IP of the `cloudflared` container only, as a `/32`** (e.g. `172.18.0.3/32`; `docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' <cloudflared_container>`, ideally pinned with `ipv4_address` in the compose file so it does not change on restart). **Do not trust the whole subnet**: with Docker's NAT/userland proxy, LAN clients on port 8000 can appear with the bridge gateway IP, which is inside the subnet, and could spoof `CF-Connecting-IP` to bypass the limit. Only trusted peers get their `CF-Connecting-IP` and `X-Forwarded-For` headers honored.
- If you use a separate production compose file (`docker-compose.prod.yml`, not versioned; the versioned template is `docker-compose.prod.yml.example`, which already leaves port 8000 unpublished and pins the tunnel IP), it must also pass `TRUSTED_PROXY_IPS`, `AUTH_RATE_LIMIT_PER_MINUTE`, `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` and `AUTH_ACCOUNT_WINDOW_SECONDS` to the app (the last two are optional: without them the defaults 10 and 900 apply), like `docker-compose.yml`.
- All attempts are counted (including successful logins and requests with an invalid body). IPv6 addresses are grouped per /64; IPv4-mapped addresses are normalized to IPv4.
- **If the tunnel is the only entry point**: do not publish port 8000 on the host. In `docker-compose.yml` remove `"8000:8000"` from the `ports` section of the `app` service (or use `expose: ["8000"]`; `docker-compose.prod.yml.example` already does this): `cloudflared` still reaches the app over the internal Docker network, and no LAN client can bypass the tunnel or appear with the gateway IP. If you do need direct LAN access, leave the port published and keep `TRUSTED_PROXY_IPS` restricted to the `/32` of `cloudflared` only.
- Optional: add a WAF rate limiting rule on Cloudflare for `/api/v1/auth/*` as an upstream defense (it does not cover LAN access).

---

## 3. Starting the Application with Docker Compose

### App + Local Database Only (local network access)
```bash
# Start Postgres and the application in the background
docker compose up -d --build

# Show container and healthcheck status
docker compose ps

# Follow the logs in real time
docker compose logs -f app
```

The application will be reachable at:
- From the server itself: `http://localhost:8000`
- From any device connected to the home Wi-Fi: `http://<SERVER_LAN_IP>:8000` (e.g. `http://192.168.1.50:8000`)

### With Cloudflare Tunnel (secure remote access from smartphone/internet)
Once you have created the tunnel on the Cloudflare Zero Trust dashboard and set `TUNNEL_TOKEN` in the `.env` file:
```bash
# Start App, Postgres and Cloudflare Tunnel
docker compose --profile tunnel up -d
```
The app will be immediately reachable at your public domain (e.g. `https://menu.yourdomain.com`) with a valid SSL certificate.

---

## 4. Accessing PostgreSQL from the Home Network (LAN)

You can connect to the database directly from your PC or laptop (e.g. with DBeaver, pgAdmin, DataGrip or the CLI):

- **Host / Address**: local IP of the server (e.g. `192.168.1.50`, or `localhost` if you are on the same machine)
- **Port**: `5432`
- **Database**: `menu_design` (or the value of `POSTGRES_DB`)
- **Username**: `menu_user` (or the value of `POSTGRES_USER`)
- **Password**: the one configured in `POSTGRES_PASSWORD`

### Quick connection from a terminal (psql):
```bash
psql -h <SERVER_LAN_IP> -p 5432 -U menu_user -d menu_design
```

### Direct access through the container:
```bash
docker exec -it menu-design-postgres psql -U menu_user -d menu_design
```

---

## 5. PostgreSQL Maintenance and Backup

### Run an immediate manual backup
```bash
# Save a compressed, timestamped dump
docker exec menu-design-postgres pg_dump -U menu_user menu_design | gzip > backup_menu_design_$(date +%Y%m%d_%H%M%S).sql.gz
```

### Restore a backup
The dump is plain SQL: restoring it over existing tables fails with "already exists" errors, so recreate the database first, with the app stopped.
```bash
docker stop menu-design-app
docker exec menu-design-postgres psql -U menu_user -d postgres -c "DROP DATABASE menu_design WITH (FORCE);"
docker exec menu-design-postgres psql -U menu_user -d postgres -c "CREATE DATABASE menu_design OWNER menu_user;"
gunzip < backup_menu_design_YYYYMMDD_HHMMSS.sql.gz | docker exec -i menu-design-postgres psql -U menu_user -d menu_design -v ON_ERROR_STOP=1
docker start menu-design-app
```
Never use `-t` on these commands: no TTY must be allocated when stdin/stdout are redirected or in cron (`-i` is enough for stdin).

### Automatic daily backup
- **Production stack** (`docker-compose.prod.yml.example`, QNAP): the `db-utilities` container (`menu-design-db-utilities`) takes a daily `pg_dump` (default 03:00 in `BACKUP_TZ`), keeps `BACKUP_RETENTION_DAYS` days (default 90) and never leaves a truncated file. It is part of the stack, so it restarts with it and needs no crontab. It connects as the read-only role `BACKUP_DB_USER` (`menu_backup`, created once with `scripts/create_backup_role.sh`; issue #71), never with the application credentials; restores (above) keep using `menu_user`. Settings, one-off folder setup (`chown 10002:10002`), role creation, manual run (`exec -T db-utilities backup-now`) and monitoring: `docs/DEPLOYMENT_DOCKER_EXTERNAL.md`, "PostgreSQL Database Backup". Its dumps are plain `.sql`: restore them as shown above, feeding the file to `psql` without `gunzip`.
- **Other hosts without that container** (e.g. the development `docker-compose.yml`): use the host's crontab (`crontab -e`). In a crontab `%` must be escaped as `\%` and `docker exec` must not use `-t`:
  ```bash
  0 3 * * * docker exec menu-design-postgres pg_dump -U menu_user menu_design | gzip > /home/marco/backups/menu_db_$(date +\%Y\%m\%d).sql.gz
  ```

---

## 5b. Database Migrations (Alembic, ADR-0001)

The container entrypoint runs `python -m app.core.db_bootstrap` (= `alembic upgrade head`) before starting uvicorn. If it fails the container exits (the server never starts on a wrong schema).

**First deploy of the Alembic-enabled image on an existing database (one-off):**
1. **Back up first** (section 5): the pre-Alembic fix-ups include a destructive dishes de-duplication (same title ignoring case/whitespace in a household is merged).
2. If the database contains duplicate dishes (same title ignoring case/whitespace in a household) the bootstrap refuses to start and changes nothing until you set `ALLOW_LEGACY_DEDUP=true` in the app environment for that one start (it merges/deletes them: the lowest id is kept; meal assignments, member preferences, tags and courses of the duplicates are moved to the kept dish (#64); where the kept dish is already in the same meal, the duplicate's entry in that meal is dropped together with its notes, ratings and diner selection). Remove the variable afterwards. Take the backup immediately before this start, not only the nightly dump, and check it restores. Note `restart: unless-stopped` re-runs the bootstrap on every restart (idempotent; a failing check makes the container loop, see the logs).
3. Start the new image. The bootstrap detects a database with tables but no `alembic_version`, applies the legacy fix-ups, checks nothing is missing against the models, stamps baseline `0001` and upgrades to head. Look for `Pre-Alembic database detected` then `Database is at Alembic head` in `docker compose logs app`.
4. Recommended: first dry-run the bootstrap against a restored copy of the backup (throwaway Postgres, `DATABASE_URL` pointing at it) to see the result before touching prod. Run a single app replica (concurrent bootstraps are not guarded).
5. If it logs `Legacy database does not match the models and was NOT stamped`, the DB is untouched by Alembic: restore the backup (or fix the listed gap) and re-run. Nullability/default drift is tolerated and only logged.

**Later releases**: migrations apply automatically on start. Take a backup before releases that include a new revision.

**Rollback**: redeploying the previous (pre-S34) image is safe on a stamped DB (it ignores `alembic_version`). Never run `alembic downgrade` past baseline `0001` on a real database: it drops every table. To undo a later revision use `alembic downgrade -1` (from `/app/backend`) only after a backup; otherwise restore the backup.

**SQLite (dev)**: before the first `./run_dev.sh` on an existing database copy `app.db` together with its `-wal` and `-shm` files.

**Status / manual commands** (run inside the app container, `cd /app/backend`): `alembic current`, `alembic history`, `alembic check`. Never run Alembic against a database you have not backed up.

## 5c. Release with user management (S35 + S36, issue #5): revisions 0003 and 0004

What changes for the data: every household keeps its login, now as the first **owner** user (same email and password). `households.email` and `password_hash` are emptied. Every user is linked to one family member: a household with exactly one member links it; a household with none or several gets a new member named `<household> (TEMPORANEO)`. No new environment variable, no new container. Tokens issued before the deploy are rejected once: everybody logs in again.

**Before** (on the QNAP, in `/share/Container/menu-design`):
1. Backup: `docker exec menu-design-postgres pg_dump -U menu_user menu_design | gzip > backup_pre_users_$(date +%Y%m%d_%H%M%S).sql.gz` (section 5), and check the file is not empty (`gzip -t` and `ls -l`). The daily backup of `db-utilities` is not enough: this one is taken right before the change.
2. Emails that collide once lowercased and trimmed must not exist (the migration refuses to start otherwise, changing nothing). It must return no rows:
   `docker exec menu-design-postgres psql -U menu_user -d menu_design -c "SELECT lower(trim(email)), count(*) FROM households GROUP BY 1 HAVING count(*) > 1;"`
3. Note how many households and members there are, to compare afterwards:
   `docker exec menu-design-postgres psql -U menu_user -d menu_design -c "SELECT (SELECT count(*) FROM households) AS households, (SELECT count(*) FROM members) AS members;"`
4. Build and push the images from the development PC: `./scripts/build_and_push_dockerhub.sh <user> <tag>`; use that `<tag>` as `APP_IMAGE` in `.env.production` (a new tag, so the previous image stays available for a rollback). Any tag other than `latest` is also pushed as `latest`; add `--no-latest` to skip that. Pin `APP_IMAGE` to the tag, not to `latest`.

**Deploy**: `docker compose -f docker-compose.prod.yml --env-file .env.production pull app && docker compose -f docker-compose.prod.yml --env-file .env.production up -d app` (a single app replica: concurrent bootstraps are not guarded).

**Check** (`docker compose ... logs app`):
- a line for the migration to `0003` and `0004`, then `Database is at Alembic head`; the container is `healthy` (`docker compose ps`);
- the same count query as before: households unchanged, members equal to the previous count plus one per household that got a temporary member;
- `docker exec menu-design-postgres psql -U menu_user -d menu_design -c "SELECT count(*) FROM users;"` equals the number of households;
- log in from the phone with an existing account: the family page lists the members, the **Users** section is there (owners only) and the header shows the household and your member name;
- if the household had a temporary member: in **Family > Users** edit your own user, link the right member and accept the deletion of the temporary one (its preferences and attendance go with it).

**Rollback**: the previous image cannot log in after `0003` (the household credential is emptied). Either restore the backup taken above (stop the app, drop and recreate the database, restore, start the previous image: section 5), or, without losing what was written since, `alembic downgrade 0002` from `/app/backend` in the new image (it copies the first owner's email and password back to the household and drops `users`; it refuses if a household has no owner) and then start the previous image. After any downgrade rotate `SECRET_KEY` (token versions restart at 0). Users created in the meantime are lost with a downgrade.

## 5d. Invite codes: registration needs a code (S71 + S72 + S73, issue #152): revision 0005

From this release `POST /auth/register` (the "Sign Up" form) needs a single-use **invite code**. Nothing else changes for existing users: logins, tokens and data are untouched.

**Reading the codes** (on the QNAP, they are shown nowhere else: no endpoint, no screen):
`docker exec menu-design-app python -m app.core.invites list` (use the real container name from `docker ps`). It prints every code with its state (`available`, `used`, `expired`) and its expiry; hand an `available` one to the person who must register (they can type it with or without the dashes and in any case).
- A batch of 20 codes is created at startup and again after a successful login when no code is younger than 10 days; every code lives 20 days and is deleted when expired, used or not, so up to 40 are valid together. `list` runs the same maintenance first, so it is current even after days without logins.
- An extra batch now: `docker exec menu-design-app python -m app.core.invites generate --count 5` (1 to 100; the codes are printed once and stored like the others).
- A code is plaintext in the `invite_codes` table: treat a database dump (and its backups) as sensitive, like `.env.production`.

**Release**: revision `0005` creates the `invite_codes` table and nothing else (reversible: `alembic downgrade 0004` drops it; the previous image works again, registration open). Deploy as in section 5c (backup first, new image tag, `pull` and `up -d app`); the frontend and backend ship in one image, so the form and the API always match. Check the log for the migration to `0005` and `Database is at Alembic head`, then run `list`: 20 `available` codes.

**Check**: in the browser (or a private window) open Sign Up: the "Invite code" field is there. Register with an `available` code (works, the code becomes `used`), then try the same code again and a made-up one (both: "The invite code is missing, wrong, expired or already used.").

**Fresh install on an empty database**: the very first household needs no code (simultaneous first registrations are serialized, so only one gets in), so **register the owner before exposing the app through the tunnel**; from then on a code is always required. The same holds for a database restored empty.

**Limits per household** (S74): `MAX_USERS_PER_HOUSEHOLD` (default 50), `MAX_MEMBERS_PER_HOUSEHOLD` (50), `MAX_DISHES_PER_HOUSEHOLD` (5000) and `MAX_TAGS_PER_HOUSEHOLD` (500), settings in `.env.production` (each >= 1, a restart applies a change; the compose files pass them through); past a limit the app answers with a clear message and creates nothing, an import reports the rows over the limit.

**If nobody can register** (all codes expired or used, or nobody logged in for a long time): run `list` (it creates a new batch if none is younger than 10 days) or `generate`.

## 5e. Superadmin (S78 + S79 + S80, issue #186): revisions 0006 and 0007

From this release the application has a **superadmin**: a separate login for the operator, with its own page at `/admin`. It shows aggregate statistics (households, accounts, members, dishes, tags, meals with dishes and their date range, latest access) and the household names; never emails, user or member names, or what a family entered (ADR-0003). It is created only from the server; nothing in the app can make one.

**Release**: revision `0006` creates `admin_users`, revision `0007` adds the nullable `users.last_login_at` (no backfill). Both are reversible (`alembic downgrade 0005` drops them; the previous image works again). Deploy as in section 5c (backup first, new image tag, `pull` and `up -d app`); the frontend and backend ship in one image. Check the log for the migration to `0007` and `Database is at Alembic head`. No new variable.

**Create the first superadmin** (once; the password is asked twice without echo, at least 12 characters):
`docker exec -it menu-design-app python -m app.core.superadmin create --email you@example.com`
Other commands: `list` (emails, state, last login), `reset-password --email ...` and `deactivate --email ...` (both end the admin's open sessions), `activate --email ...`. For a script use `--password-stdin` (the password on standard input, without `-t`); never put it in an argument. Use the real container name from `docker ps`.

**Use**: open `https://<your host>/admin` and sign in. The session lasts 30 minutes, then the login is asked again. The admin login is throttled like the household one (per IP and per account, separately). The page is reachable wherever the app is (through the tunnel too): the password is the only protection, so use a long one and `deactivate` an admin that is no longer needed.

**Before exposing `/admin` through the tunnel**: check that `TRUSTED_PROXY_IPS` in `.env.production` is the exact `/32` of the cloudflared container (runbook rate limiting section). If it is empty every client looks like the tunnel, the per-IP limit becomes global and any visitor can keep the admin login throttled. Optional and free: a Cloudflare WAF rule or Access policy on `/admin*` and `/api/v1/admin/*` that only lets your IP or email in.

**Locked out?** The admin login allows 10 failed attempts per 15 minutes per email and client IP, and 50 per email overall: someone who only knows your email locks out their own address, not yours, but a run from many addresses can still throttle the login for a while (429 + `Retry-After`). The counters live in memory, so `docker restart menu-design-app` clears them. The statistics pages are limited to 60 requests per minute per IP and the overview is cached for 30 seconds (the page shows fresh totals after at most that long). Failed logins are in the app log as `admin login failed: known_account=...` (no email, no password); successful ones as `admin login ok: id=N`. The CLI refuses weak passwords (whitespace, common, repetitive) and refuses to deactivate the last active admin.

**Reading the statistics**: "latest access" is recorded from this release on (login, and any request at most once an hour), so right after the deploy every household shows **No data** and is not counted as inactive; it fills in as people use the app. "Inactive" means the latest access is older than 30 days. Meals "with dishes" are slots that have at least one dish assigned.

**Check**: after the deploy, `list` shows the admin; `/admin` shows the overview and the table; a household user's token does not open `/admin` data (the login is shown again), and the household sign-in has no link to `/admin`.

## 6. Health Checks & Monitoring

- **App healthcheck**: `GET /health` (returns `{"status": "ok", "app": "Menu Design API", "version": "1.0.0"}`)
- **Postgres health check**:
  ```bash
  docker inspect --format='{{json .State.Health.Status}}' menu-design-postgres
  # Output: "healthy"
  ```
