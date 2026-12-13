# Delivery Plan (`DELIVERY_PLAN.md`)

> Maintained by the Delivery Planner. Profile: `forge`. Origin: brownfield. Slices S1-S23 are DONE (see `docs/PROJECT_STATE.md` section 4) and are not re-planned here. This plan covers only S24 onwards.
> Status: APPROVED (Gate B, 2026-11-21). The live status of each slice is tracked in `docs/PROJECT_STATE.md`; the Status column below is kept in sync at each slice close.

## 1. Planning Notes and Assumptions

- Sources: `docs/SECURITY_AUDIT.md`, onboarding baseline findings, the open-issue list supplied in the request, and a read of `backend/app/routers/auth.py`, `backend/app/core/migrations.py`, `backend/requirements.txt` and `frontend/src`.
- **Limitation**: the planner had no shell access, so `gh issue list` and issue bodies were NOT read. Issue content comes from the request summary only. Every issue-backed slice must have its AC copied from the issue body before development starts. No acceptance criteria are invented here (`AC-` IDs are `TBD`).
- IDs: no `US-`/`AC-` IDs exist for these items. Baseline findings use their own IDs (`SEC-F02`, `NPM-AUDIT`, `QF-1..`, `DOC-1..`, `TG-1..`). Issue slices use `GH#n`.
- Print engine (Issue #22 / S21) lives almost entirely in `frontend/src/components/CalendarView.tsx` (about 157 print-related matches, plus `index.css` print rules). There is no backend print code.
- `alembic>=1.13.0` is in `backend/requirements.txt` but no `backend/alembic/` exists. Runtime auto-migration in `backend/app/core/migrations.py` is hand-written DDL (some Postgres-only `SERIAL` branches) and includes a destructive dedupe step for dishes. Both facts feed S29 and S31.
- Deployment is exposed through Cloudflare Tunnel: the client IP seen by the app is the tunnel/proxy IP unless forwarded headers are handled correctly. This drives S24 design.
- Size rule: `S` or `M` only; `L` is split. Size is an estimate.

## 2. Slice Table

Order is the recommended execution order. "Sec" = security-sensitive.

| Order | Slice | Title | Issue | Covers | Depends on | Size | Sec | Status |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| 0 | `S23a` | Test isolation from the real database by default (prerequisite of S24) | #34 | test infra | none | S | No | DONE |
| 1 | `S24` | Auth endpoint rate limiting | #24 | SEC-F02 | S23a | M | Yes | DONE |
| 2 | `S25` | Security hardening batch and audit report refresh | N/A | SEC-F01 (close), SEC-F03, SEC-F04 | none (S24 recommended first, same files) | S | Yes | DONE |
| 3 | `S26` | Quality foundation I: CI, linters, typecheck | N/A | QF-1, QF-2, QF-3 | none | M | Partly (supply chain scan) | DONE |
| 4 | `S27` | Quality foundation II: frontend test harness | N/A | QF-4 | S26 | S | No | DONE |
| 5 | `S28` | Frontend toolchain upgrade (vite/esbuild advisories) | N/A | NPM-AUDIT | S26, S27 | S | Yes (dev server only) | DONE |
| 6 | `S29` | Decision and docs: migrations strategy, deps, prod compose | N/A | DOC-1, DOC-2, DOC-3 | none | S | No | DONE |
| 7 | `S30` | Backend characterization tests (config, headers, migrations, import/export, auth edges) | N/A | TG-1, TG-2, TG-3 | S24, S25 (so new behavior is in baseline) | M | Yes | DONE |
| 8 | `S31` | Frontend characterization tests (print helpers, theme, i18n, utils) | N/A | TG-4, TG-5 | S27 | M | No | READY |
| 9 | `S32` | Print layout tech debt | #23 | GH#23 | S31 | M | No | READY after S31 |
| 10 | `S33` | Weekly default attendance | #11 | GH#11 (AC confirmed 2026-12-06) | S29, S30, S34 | M | No | READY |
| 11 | `S34` | Migrations tooling implementation (Alembic) | N/A | DOC-1 follow-up | S29, S30 | M | Yes (schema) | DONE |
| 12 | `S35` | User management I: identity model split and auth refactor | #5 | GH#5 | S24, S34, S30 | M | Yes | READY |
| 13 | `S36` | User management II: manage users in a household (UI and API) | #5 | GH#5 AC | S35 | M | Yes | DONE (PR #155) |
| 14 | `S41` | DB utilities container: scheduled PostgreSQL backup that survives NAS reboots | #72 | OPS-1 (follow-up: #71 read-only backup role) | none | M | Partly (DB credentials, container hardening) | IN REVIEW |
| 15 | `S70` | PostgreSQL two-session test of the household lock | #163 | SEC-F30 | S36 | S | No | DONE |
| 16 | `S71` | Invite codes I: table, generation, cleanup, CLI | #152 | SEC-F21 (part 1) | S34 | M | Yes | PLANNED |
| 17 | `S72` | Invite codes II: registration requires a code | #152 | SEC-F21 (part 2) | S71 | M | Yes | PLANNED |
| 18 | `S73` | Invite codes III: registration form, runbook | #152 | SEC-F21 (part 3) | S72 | S | No | DONE |
| 19 | `S74` | Follow-ups: household quotas, SEC-F32, SEC-F35 | #169, #170, #171 | SEC-F21 (quotas), SEC-F32, SEC-F35 | S73 | M | Yes | IN REVIEW |
| - | `S37` | Guest attendance in planned meals | #3 | not defined | - | - | - | BLOCKED: needs spec |
| - | `S38` | Automatic weekly menu suggestion | #4 | not defined | - | - | - | BLOCKED: needs spec |
| - | `S39` | Recipe scraping from source URL | #6 | not defined | - | - | Yes (SSRF) | BLOCKED: needs spec |
| - | `S40` | Native Android / iOS apps | #14, #15 | not defined | - | - | - | OUT OF SCOPE (epic only) |

Dependency graph (no cycles): S24, S25, S26, S29 are roots. S27 <- S26. S28 <- S26, S27. S30 <- S24, S25. S31 <- S27. S32 <- S31. S33 <- S29, S30, S34. S34 <- S29, S30. S35 <- S24, S30, S34. S36 <- S35. S41 is a root (independent of the others).

Parallelism: S24, S26, S29 can run in parallel (different files). S25 touches `backend/app/main.py`; run it after or together with S24 to avoid conflicts.

## 3. Slice Cards

### S24 - Auth endpoint rate limiting (SEC-F02)
- **Goal**: Throttle brute-force and bcrypt CPU exhaustion on `POST /api/v1/auth/login` and `POST /api/v1/auth/register` (and any new auth endpoint).
- **Modules**: `backend/app/routers/auth.py`, `backend/app/main.py` (or a new `backend/app/core/rate_limit.py`), `backend/app/core/config.py` (limits as settings), `backend/requirements.txt`, `docs/DEPLOYMENT_RUNBOOK.md`, `docs/ARCHITECTURE.md` (threat model section 6).
- **Design points to decide in the slice (trade-offs)**:
  - Option A: in-app limiter (`slowapi` or small custom in-memory limiter). Works without edge config; per-process state (single uvicorn worker assumed, confirm).
  - Option B: Cloudflare WAF rate rule only. No code, but not testable in repo and bypassed on LAN access (port 8000 is reachable on the LAN).
  - Recommendation: A as the baseline (covers LAN and tunnel), optionally plus B at the edge.
  - Client identity behind the tunnel: key on `CF-Connecting-IP` / `X-Forwarded-For` ONLY when the request comes from a trusted proxy; otherwise every user shares the tunnel IP (global lockout) or an attacker can spoof the header (bypass). Also consider a per-account (email) failure counter, since IP-only limits are weak.
- **Definition of Done**:
  - Login and register return `429` with a `Retry-After` header after the configured threshold (default in the audit range: 5-10 per minute per client).
  - Limits are configurable via settings and can be disabled/raised in the test environment so the existing 40 tests keep passing.
  - New tests: threshold hit gives 429; window reset allows requests again; spoofed forwarded header is ignored when the proxy is untrusted; a different client is unaffected.
  - Error message does not reveal whether the account exists (keep the existing generic 401 text).
  - Frontend `AuthModal.tsx` shows a localized (IT/EN) message on 429 (via `errorUtils.ts`).
  - Runbook documents the Cloudflare/proxy header configuration. `SECURITY_AUDIT.md` SEC-F02 marked remediated (status edit may be folded into S25 if run together).
  - Security review gate (forge: `security-engineer` + `code-reviewer`).
- **Characterization tests needed**: existing `test_auth.py` (7 tests) covers happy and failure paths and is the safety net; add the register/login lockout tests first.

### S25 - Security hardening batch and audit refresh
- **Goal**: Close the remaining low findings and make the audit report truthful.
- **Covers**: `SEC-F03` (replace `allow_methods=["*"]` / `allow_headers=["*"]` in `backend/app/main.py` with explicit lists), `SEC-F04` (HSTS header when `ENVIRONMENT == production`, or documented as set by the proxy), `SEC-F01` (already remediated by the validator in `backend/app/core/config.py`: update the report status from OPEN to REMEDIATED with evidence).
- **Also**: update A06 in `docs/SECURITY_AUDIT.md`, which currently says "no vulnerable libraries" while `npm audit` reports 1 high and 1 moderate (tracked in S28); update the "Condition for Production Release" and the audit date/verdict.
- **Definition of Done**:
  - CORS preflight test for allowed and disallowed methods/headers (the frontend must keep working: verify `Authorization`, `Content-Type`, and any `Accept-Language` header used by `api.ts`).
  - Header test for HSTS in production mode and absence in development.
  - `SECURITY_AUDIT.md` findings table reflects reality, reviewed by `security-engineer`.
- **Characterization tests needed**: none beyond the headers/CORS tests; SEC-F01 regression test lives in S30.

### S26 - Quality foundation I: CI, linters, typecheck
- **Goal**: Automated gate on every push/PR; currently `.github/` has only `ISSUE_TEMPLATE`.
- **Scope**:
  - `.github/workflows/ci.yml`: backend job (Python 3.14 matching the project, install requirements, `pytest`), frontend job (Node 24, `npm ci`, typecheck, build), security job (`pip-audit`, `npm audit --audit-level=high`; initially report-only for the known vite/esbuild advisory until S28 lands, then enforcing).
  - Backend linter config (`ruff`, minimal rule set, in `backend/pyproject.toml` or `ruff.toml`) with an initial pass that fixes or baselines existing findings without behavior changes.
  - Frontend: separate `typecheck` script (`tsc --noEmit`) in `frontend/package.json` and ESLint config (React + TypeScript). Baseline existing warnings, then fail on new ones.
  - Optional: secret scanning (gitleaks) and Dependabot config. Keep out unless cheap.
- **Definition of Done**: workflow runs green on the branch; a deliberate failing test or type error makes CI fail (verify once); `README`/`CLAUDE.md` document the local equivalents of the CI commands; no application behavior change (diff limited to lint autofixes).
- **Risk**: Python 3.14 availability on hosted runners; fall back to a pinned setup action or document the compatibility choice.
- **Characterization tests needed**: none (tooling only). Lint autofixes in untested frontend code are kept minimal because there are no frontend tests yet; run the build and a manual smoke check.

### S27 - Quality foundation II: frontend test harness
- **Goal**: Make frontend code testable.
- **Scope**: Vitest + React Testing Library + jsdom in `frontend/`, `npm test` script, one smoke test per kind (pure util, component render with i18n), added to CI (S26 workflow).
- **Definition of Done**: `npm test` green locally and in CI; test conventions documented in `CLAUDE.md`/`docs/TEST_PLAN.md`; coverage reporting optional and non-blocking.
- **Note**: Vite-native Vitest couples to the vite version. If S28 will bump vite major, keep the Vitest version compatible with the target vite (decide in S27 to avoid double work).

### S28 - Frontend toolchain upgrade (npm audit)
- **Goal**: Remove `esbuild <= 0.24.2` / `vite <= 6.4.3` advisories (1 high, 1 moderate, dev-server only; the production image serves the built `dist`, so runtime exposure is low, but fix anyway and keep the CI audit green).
- **Scope**: bump `vite` (major) and `@vitejs/plugin-react` together, re-check Tailwind/PostCSS and Vitest compatibility, update the Dockerfile build stage if the Node requirement changes.
- **Definition of Done**: `npm audit --audit-level=high` clean (or residual documented with justification); production build output verified (bundle loads, theme CSS variables, i18n, print layout checked manually, plus S27 tests); CI audit step switched to enforcing; Docker image builds.
- **Characterization tests needed**: frontend has none today. This slice must not start until S27 exists; S31 tests add more coverage, so manual verification of print and theme is required in the DoD if S28 runs before S31 (recommended: run S28 after S31 if the user wants a stronger net; the order shown prioritizes closing the high advisory early).

### S29 - Decision and docs: migrations strategy, dependencies, prod compose
- **Goal**: Resolve documentation drift with an explicit decision rather than silent edits.
- **Decision (taken by the user 2026-11-21): Option B, adopt Alembic.** Record it as an ADR in `docs/ARCHITECTURE.md` or `docs/adr/`. Options considered:
  - Option A: document the status quo (runtime `create_all` + `app/core/migrations.py`), remove `alembic` from requirements and the `alembic/` mention from `docs/ARCHITECTURE.md` / `docs/DB_SCHEMA.md`. Cheap; but every schema change keeps needing hand-written, dialect-aware DDL, and slice S33/S35 both change the schema.
  - Option B: adopt Alembic (baseline revision from current models, stamp existing prod DBs, drop runtime auto-migration) via S34. Safer for S33/S35; costs a migration of the QNAP/prod DB.
  - Recommendation: B before S35 (identity model change is a real schema migration); A is acceptable if S35/S36 are deferred.
- **Other fixes in this slice**:
  - Requirements: keep only one Postgres driver (compose uses `postgresql+psycopg://`, so `psycopg[binary]`; verify nothing imports `psycopg2`, then drop `psycopg2-binary`).
  - **[DONE 2026-11-22]** `docker-compose.prod.yml` is gitignored but documented: resolved by adding a sanitized, env-driven `docker-compose.prod.yml.example` (not matched by the `*prod*.yml` ignore pattern) and referencing it from `docs/DEPLOYMENT_RUNBOOK.md` / `docs/DEPLOYMENT_DOCKER_EXTERNAL.md`.
  - Fix stale facts in `PRD`/`ARCHITECTURE`/`DB_SCHEMA` noticed during the edit (for example the SQLite/Postgres statement in the Gate 2 log; the DB design is now Postgres 16 in compose).
- **Definition of Done**: ADR recorded (Alembic); docs describe the planned Alembic flow and flag it as pending S34; docs match code; Docker build and `pytest` unaffected; no secrets committed.
- **Characterization tests needed**: none (docs and requirements); run the full suite after the driver change.

### S30 - Backend characterization tests
- **Goal**: Pin current behavior of untested backend areas before further schema/auth work. Tests only (no production code change; if a bug is found, record it as a new issue instead of fixing it here).
- **Current coverage**: 40 tests (the file read counts 41 `def test_`): auth 7, members 5, dishes/preferences/tags 12, import/export 8, calendar/attendance 9. No tests exist for `config.py`, `security.py` token edge cases, security headers/CORS, `migrations.py`, `taxonomies` beyond one test, or the `compatibility` service in isolation.
- **Test areas**:
  - TG-1 config/security: SECRET_KEY validator (rejects default in production, rejects < 32 chars; regression for SEC-F01); JWT expired, tampered, wrong algorithm (`alg=none`), missing `sub`, unknown household.
  - TG-2 migrations: run `run_auto_migrations` on an old-shape SQLite database: missing columns added, idempotent second run, and the destructive dedupe path (duplicate dish titles merged, `meal_slot_dishes` and `dish_member_preferences` repointed, no unique-violation). Note that the `SERIAL` DDL branches are Postgres-only, so SQLite cannot exercise them; document or add a Postgres service job in CI.
  - TG-3 import/export edge cases: empty file, wrong extension/content type, oversize upload (check whether a size limit exists; if not, file a finding), malformed xlsx/json, BOM/semicolon CSV, Italian headers, unknown course/status codes, very long cells, formula injection on export for all formats, tag creation on import, partial-failure reporting.
  - Taxonomy and tag CRUD edge cases (delete of an in-use item), tenant isolation on tags/ratings/notes endpoints.
- **Definition of Done**: new tests pass on the current code; CI runs them; any discovered defect logged as an issue (not silently fixed).

### S31 - Frontend characterization tests
- **Goal**: Pin behavior of pure and print-related frontend logic before refactoring (S32) and before the vite bump.
- **Test areas**:
  - TG-4 pure utils: `themeUtils.ts` (palette to CSS variables, invalid color input, persistence), `dateUtils.ts` (week boundaries, Monday/Sunday start, DST/month/year edges), `errorUtils.ts` (API error to localized message mapping, unknown errors), `taxonomyUtils.ts`.
  - TG-5 i18n: key parity between `locales/it.json` and `locales/en.json`, no empty values, interpolation placeholders match, fallback behavior in `i18n.ts`; print-related keys (20 print matches in each locale).
  - Print engine (Issue #22): characterize the weekly print data shaping and markup currently inside `CalendarView.tsx` (days x meal slots, notes, alternatives, empty slots, long dish names). Where logic is not extractable without refactor, use component-render snapshot tests and document the gap; extraction itself happens in S32.
- **Definition of Done**: tests green in CI; test list added to `docs/TEST_PLAN.md`; no production code change except minimal test hooks, if unavoidable (flag them in review).

### S32 - Print layout tech debt (GH #23)
- **Goal**: Pay down the tech debt recorded in #23 for the weekly print/fridge planner delivered in S21 (low priority).
- **AC (from issue #23, objectives checklist)**: (1) study/implement automatic font-size and padding adaptation based on the number of lines in each day box (larger with 1-2 dishes, compact only on busy days/notes); (2) refine the look of the handwriting reminder-box lines and the daily boxes of the fridge planner (e.g. contrasted Lunch/Dinner cards, airier icons); (3) evaluate a monochrome high-contrast / ink-saving print profile. Items 1 and 3 are opt-in/evaluation: decide scope with the user before starting. Print stays single-page A4 with the existing Normal/Large/XL selector. Likely first step: extract print code from `CalendarView.tsx` into dedicated component(s)/CSS without changing the output.
- **Definition of Done**: all S31 characterization tests still pass unchanged; manual print preview comparison before/after on at least one populated week (A4 portrait and landscape as supported); IT and EN checked.
- **Characterization tests needed**: yes, S31 is a hard prerequisite (print code is untested).

### S33 - Weekly default attendance (GH #11)
- **Goal**: Let the household define a default attendance pattern (weekday x active meal type) and apply it, on explicit request, to the displayed week or to a single meal. Model decided 2026-12-06: the "apply and overwrite" model of the issue body (not a dynamic fallback). Defaults are copied into the existing `attendances` rows, so the exception-based model, `compatibility.py`, `calendar.py` and the `GET /attendance` matrix are not touched.
- **AC (confirmed by the user 2026-12-06)**:
  1. **Access**: a top navigation entry "Presenze Predefinite" (EN "Default Attendance") opens the form.
  2. **Form**: table with weekdays as rows and active default meal types (`is_default_active`, today Pranzo and Cena) as columns; each cell has the attendance selector, same layout/behavior as "Presenze al Pasto". Rows start from the week start day set in the meal planner.
  3. **Persistence**: saved per household; reopening shows the saved values; with nothing saved everybody is present.
  4. **Scope**: only meal types with `is_default_active = True`; slots of other meal types are never touched by apply.
  5. **Apply, clean week**: in the meal planner, an icon button "Assegna presenze predefinite" applies the defaults immediately when no meal of the displayed week has any recorded absence.
  6. **Apply, edited week**: if at least one meal of the week has a recorded absence, a modal shows one row per meal whose absences the defaults would change (`day - meal | absences now -> absences after`; unchanged meals are not listed, and the modal is skipped when nothing would change); only after confirmation the defaults are applied and overwrite the previous ones; cancel changes nothing.
  7. **Single meal**: the meal attendance modal has the same icon button, applying the defaults of that weekday and meal type to the modal's local state only; the user then confirms with the existing "Salva" (so it can be cancelled). The button is hidden for meal types that are not default-active.
  8. **Missing slots**: apply get-or-creates the slot for every (date, active default meal type) pair, even when the day already has other slots; `uq_household_date_meal_type` is never violated. `ensure_default_slots_for_dates` is NOT reused (it only fills days with zero slots) and is left unchanged.
  9. **Atomicity**: apply runs in a single transaction over the whole range.
  10. **Past weeks**: apply is allowed on any range, past included.
  11. **Alerts**: compatibility alerts reflect the applied attendance with no change to `compatibility.py`.
  12. **Isolation**: every query is household-scoped; IDOR tests on all new endpoints; Pydantic schemas `extra="forbid"`.
  13. **Migration**: new hand-reviewed Alembic revision, no data loss on an existing DB, working downgrade.
  14. **i18n/UI**: IT/EN strings only through `locales/*.json`; `designRules.test.ts` rules respected.
  15. **No regression**: existing calendar/attendance/compatibility tests unchanged and green.
- **Design decisions**:
  - Storage: table `default_attendances` (`household_id`, `member_id`, `weekday` 0-6 Monday=0, `meal_type_id`) holding only the default **absences**; a member without a row is present. Unique on (household, member, weekday, meal type). `ON DELETE CASCADE` on household and member (removing a member removes its default rows); `meal_type_id` RESTRICT like `meal_slots`. A member added after the defaults were saved is present everywhere.
  - API: `GET` / `PUT /attendance/defaults` (PUT replaces the whole grid); `GET /attendance/defaults/preview?start_date&end_date` returns `{ has_existing_absences, rows }` for the range, limited to the active default meal types: per (date, meal type) where they differ, the absences recorded now and the ones the defaults would set (server-side, so the modal never relies on possibly stale client data), for the AC6 modal; `POST /attendance/apply-defaults` with `start_date`, `end_date` (range only: the single-meal case of AC7 is client-side, using the data of `GET /attendance/defaults`). The week start day stays client-side (localStorage): the client sends explicit dates. Range capped at 31 days like `GET /attendance`.
  - "Edited week" (AC6) = at least one `Attendance` row in the range (the model stores only absences).
  - Overwrite semantics: for each (slot, member) in scope, rows are aligned to the defaults (default absent -> row created/updated; default present -> row deleted). Members with no default row end up present, so previous manual absences are cleared.
- **Modules (expected)**: `backend/app/models/meal_plan.py` (or a new model module), `backend/app/routers/attendance.py`, `backend/app/schemas/meal_plan.py`, `backend/alembic/versions/` (new revision), `frontend/src/App.tsx`, `Navbar.tsx`, `CalendarView.tsx`, a new default-attendance view component, `locales/*.json`, `docs/DB_SCHEMA.md`, `docs/ARCHITECTURE.md`.
- **Dependencies**: S34 (Alembic), S29, S30: all DONE.
- **Definition of Done**: AC 1-15 covered by tests; existing calendar/attendance tests unchanged and green; migration tested up/down on a populated DB; IT/EN strings; tenant isolation tests for the new endpoints; docs aligned.
- **Characterization tests needed**: none beyond the existing ones (compatibility is not modified); add a test proving the apply endpoint does not alter slots of non-default meal types.

### S34 - Migrations tooling implementation (Alembic)
- **Decided 2026-11-21: Alembic adopted. Runs after S29 and S30, before S33 and S35.**
- **Scope**: `backend/alembic/` with env wired to `settings.DATABASE_URL`; baseline revision generated from current models; `alembic stamp` procedure for existing prod/QNAP databases; remove runtime auto-migration (or keep it behind a flag for one release); container entrypoint runs `alembic upgrade head`; runbook updated.
- **Definition of Done**: fresh DB and a copy of a legacy DB both reach `head` with identical schema; S30 migration characterization tests converted to revision tests; rollback procedure written; a backup step precedes the first prod migration; Docker image tested end to end.
- **Sec**: schema/privilege change in the DB startup path; review by `code-reviewer` and `security-engineer` (DB credentials handling).

### S43 - UI polish (unslop) (GH #77)
- **Scope**: frontend-only visual pass, no feature, layout order or API change: 12px minimum text, 400/500/600 weights, no uppercase tracked labels, 4px spacing grid, warm neutral ramp replacing `slate`, Figtree font, flat logo and no hue gradients, lucide icons instead of emoji/glyphs, calm copy (no `!`, no emoji, also in the backend compatibility messages), compatibility status dot, transitions limited to colors, navbar 48/56px.
- **Definition of Done**: `designRules.test.ts` guards the rules; typecheck, lint baseline, frontend and backend tests, build pass; before/after screenshots on desktop and mobile; docs synced (`docs/UI_DESIGN.md`, ARCHITECTURE, PRD NFR-03, TEST_PLAN); manual print preview check by the user.
- **Not in scope**: shared Button/Badge/Card components, dark theme, accessibility audit.

### S35 - User management I: identity model split and auth refactor (GH #5)
- **Status**: READY (decisions confirmed by the user 2026-12-12, see below).
- **AC from issue #5**: (1) an email and password can be entered for each family member; (2) a user can change their own password; (3) each family member authenticates with their own email/password and all users of the same household access the whole household's data.
- **Why it is sensitive**: today the household IS the login identity (`Household.email`, `password_hash`; JWT `sub` = household id; `Member` is a non-login profile). Multi-user per household means a new credential entity, an authorization model and a data migration of every existing household. Touches the tenant scoping used by every router (`get_current_household` in `backend/app/api/deps.py`, 51 references).
- **Decisions (user, 2026-12-12)**:
  1. **Roles**: `owner` and `member`. A household can have several owners. Everything except user management stays shared by every user (issue AC 3). The last *active* owner cannot be demoted, deactivated or removed.
  2. **Onboarding**: the owner creates the user and sets a temporary password; the user must change it at first login (`must_change_password`). No email infrastructure.
  3. **User and Member**: every user is linked to **exactly one** Member (`users.member_id NOT NULL UNIQUE`, same household). A Member may have no user (small children). A Member with a linked user cannot be deleted (409).
  4. **Existing households**: the household credential becomes its first owner user, so current logins keep working. Member for that owner: if the household has exactly one Member, link it; otherwise create a new temporary Member named "<household> (TEMPORANEO)" (flag `members.is_temporary`, S36), which the owner replaces by relinking to the right Member. No guessing among several existing Members.
  5. **Password reset and email verification**: out of scope. Reset is manual, done by an owner (S36). Email reset needs SMTP: separate issue if wanted.
  6. **Token**: `sub` stays the household id, new claim `uid` (user id) and `ver` (copy of `users.token_version`). Every request loads the user, checks `is_active`, household match and `ver`, so deactivation and password change revoke old tokens at once (SECURITY_AUDIT section 10, point 3).
- **Scope**:
  - Migration `0003`: table `users` (`id`, `household_id` FK CASCADE, `member_id` FK to `members` NOT NULL UNIQUE, `email` UNIQUE globally and lowercase, `password_hash`, `role`, `is_active`, `must_change_password`, `token_version`, timestamps); backfill one owner per household with the rule above; `households.email` and `password_hash` become nullable and are set to NULL after the copy, so the old credential is not a second login path (audit point 10); no new write to them. Dropping both columns goes to a later revision, one release after. Downgrade restores them from the oldest owner. Must handle the legacy-DB path (`create_all` then stamp) like `0002`.
  - Auth: `register` creates household + owner user + the owner's Member (new optional `member_name`, default = household name) + default statuses, in one transaction. `login` looks up `users`; per-account throttle (ADR-0002) and dummy-hash timing stay; the register 409 now checks `users.email`. New `get_current_user`; `get_current_household` derives from it, so the routers do not change. New `POST /auth/change-password` (current password required, rate limited, bumps `token_version`, returns a fresh token, clears `must_change_password`). `/auth/me` also returns user, role and `member_id`.
  - `members` router: DELETE answers 409 when a user is linked.
  - Frontend (minimal): login and register keep working; types and `api.ts` extended; change-password modal reachable from the navbar; forced change when `must_change_password`; IT/EN strings; no member switcher exists today, so there is nothing to preselect.
  - Docs: DB_SCHEMA (new table, ERD, indexes), ARCHITECTURE 5.1/6.1/6.2, PRD (roles table, D-02), TEST_PLAN, SECURITY_AUDIT addendum, CLAUDE.md test counts.
- **Definition of Done**: the existing auth tests and the S44 anti-IDOR suite green without weakening (documented changes only); migration tested on SQLite and PostgreSQL with a populated DB (0, 1 and many Members per household, two households, email case); old credential not usable after migration; deactivated user and old-`ver` token get 401; S24 limits cover change-password; mutation checks on the new rules; threat model updated; security review gate and `code-reviewer`; release prerequisite `RP-07` (backup, then deploy; first start migrates).
- **Impact analysis (code)**:
  - Backend, changed: `models/household.py` (+`User`), `schemas/auth.py`, `routers/auth.py`, `api/deps.py`, `core/security.py` (claims), `routers/members.py`, `main.py` only if a router is added, new revision `0003`.
  - Backend, unchanged on purpose: the other 5 routers and all `household_id` filters.
  - Tests to touch: `test_auth*`, `test_migrations.py` and `test_alembic_migrations.py` (they insert `households.password_hash` directly), the register/login helper in `conftest.py`, the JWT tests (new claims), `test_members*` (409 case). The S44 registry gets the new routes in S36.
  - Frontend: `types.ts`, `api.ts`, `AuthModal.tsx`, `App.tsx`, `Navbar.tsx`, one new modal, `locales/{it,en}.json` (parity test), `designRules.test.ts` applies.
  - Data: every household gains one user and possibly one Member. Irreversible without the downgrade path, hence the backup.
- **Risks**: (1) tenant isolation regression: mitigated by keeping `get_current_household` as the single entry point and by S44; (2) lost access after migration: backfill tests with realistic data and a backup; (3) the migration invents a Member when the household has several: documented, renamable; (4) in-memory limiters stay single-process (audit point 9); (5) registration stays open (audit point 6): unchanged here, listed as a follow-up.
- **Characterization tests**: S30 (auth/JWT edges) and S44 (anti-IDOR over every route) already exist; run them first as the baseline.

### S36 - User management II: manage users in a household (GH #5)
- **Status**: DONE (merged via PR #155, squash c9fb823). Decisions confirmed by the user 2026-12-12: (1) the Member that migration 0003 creates for an owner whose household had zero or several Members is named "<household> (TEMPORANEO)", flagged `members.is_temporary`, and the owner can relink their user to the right Member; deleting the temporary one is offered after the relink and needs an explicit confirmation, never automatic; (2) the user management is a section inside the "Family" page, visible to owners only. Because 0003 was merged but not yet deployed anywhere, the naming and the `is_temporary` column were put into revision 0003 itself instead of a new revision (a database that already ran the old 0003 is healed by revision 0004, which adds the column when it is missing; the Member the old 0003 created for an owner is not flagged and keeps its old name).
- **Scope**:
  - API `/api/v1/users`, owner only (single `require_owner` dependency): list; create (email, temporary password, role, and either an existing Member without user or a new Member created in the same call); update (`PATCH`: role, active flag, linked Member; the answer carries `freed_temporary_member` when the user left a temporary Member); reset password (temporary, forces change, bumps `token_version` atomically); delete (frees the Member, deactivation does not).
  - Rules: the last active owner cannot be demoted, deactivated or deleted (household row locked, so two owners cannot do it concurrently); an owner cannot deactivate, delete or reset their own account (own password: change-password); a Member with a user cannot be deleted (409, S35); the Member chosen for a user is filtered by household and must be free; email unique globally (409); every query scoped by household; role and active changes take effect on the next request.
  - UI: section "Users" in the Family page, owners only, IT/EN: list with role, state and linked Member, add user (existing free Member or new Member), edit (role, active, linked Member), reset password, remove user. Members with a user and temporary Members are badged; the delete button of a Member with a user is disabled.
  - Logging of ids only (no emails, passwords or tokens). Adding, editing and deleting family members is owner only too (other users see the list read-only); confirmations use an in-app dialog (`useConfirm`), not `window.confirm`. Deactivation, like reset, bumps `token_version` (a reactivated user logs in again). Costly routes rate limited per IP and 50 users per household (SEC-F27).
- **Security audit items (SEC-F22, SEC-F24, S35 addendum)**: one single owner-only dependency used by every user-management route; the S44 registry extended with the new routes and a member-role 403 matrix; the last-active-owner rule enforced under a row lock (concurrent demotions cannot leave zero owners); the Member chosen for a user is filtered by household in the application (the database already refuses a cross-household link); a reset or deactivation bumps `token_version`.
- **Definition of Done**: AC of the issue; authorization matrix tests (member cannot manage users, cannot escalate, cannot touch other households, last owner, two owners can manage each other); S44 registry extended with the new routes; rate limits; audit-friendly logs checked for secrets; security review gate; docs synced.
- **Not in scope**: password reset by email, email verification, invitations, per-role limits on dishes/preferences/attendance (the issue says everyone sees and edits the whole household).

### S41 - DB utilities container: scheduled PostgreSQL backup (GH #72)
- **Goal**: the daily database backup on the QNAP must survive NAS reboots. A cron line does not (the QNAP crontab is in RAM and `/etc/config/crontab` persistence is firmware dependent), so the backup moves into the compose stack, which Container Station restarts with the rest.
- **Scope**: new service `db-utilities` (`container_name: menu-design-db-utilities`), image built from `db-utilities/` (based on `postgres:16-alpine`, same major as the DB, non-root UID/GID 10002), on `db_net` only, no published ports, read-only root filesystem, `cap_drop: ALL`, `no-new-privileges`. Built and pushed by `scripts/build_and_push_dockerhub.sh` together with the app image. Designed to host future service jobs (one script in `bin/`, one call in the scheduler loop).
- **Decisions**:
  - Own image instead of a third-party backup image (no extra supply-chain dependency).
  - Scheduler is a small shell loop (daily at `BACKUP_TIME`, local time in `TZ`), not `crond`: BusyBox `crond` does not execute jobs unless it runs as root (verified, with and without capabilities), and the container must stay non-root. Trade-off: a daily `HH:MM` instead of a full cron expression.
  - Plain `.sql` output (same format the restore procedure already documents), written to a `.partial` file and renamed only after `pg_dump` succeeded and the dump footer is present.
  - Retention default 90 days (`BACKUP_RETENTION_DAYS`), applied only after a successful backup and only to `backup_*.sql`.
  - Healthcheck: scheduler heartbeat plus age of the last successful backup (36 h).
  - Uses the application DB credentials for now; a dedicated read-only role is tracked in #71.
- **Definition of Done**: acceptance criteria of #72; compose example, env example, build script and runbooks updated; Release Prerequisite `RP-03` recorded.
- **Evidence (manual, local Docker; there is no automated test harness for container scripts)**: scheduled run fires at the configured time and computes the next run for the following day; `backup-now` via `docker compose exec`; dump restored into an empty database (rows verified); wrong password gives exit code 1 and no file; retention deletes only a `backup_*.sql` older than 90 days (other files and recent dumps kept; a failed run deletes nothing); stale `.partial` cleaned; healthcheck turns `unhealthy` with an old `.last_success`; invalid `BACKUP_TIME`/`TZ`/retention, missing password and unwritable folder stop the container with a clear error; runs as UID 10002; `docker-compose.prod.yml.example` brings `postgres` + `db-utilities` up `healthy` (read-only rootfs, `cap_drop ALL`, `db_net` only); shellcheck clean; `scripts/security-scan.sh . forge` PASS.
- **Not verified**: pushing the images to Docker Hub (multi-arch build), and anything on the real QNAP (`RP-03`).
- **Gates still to run**: code review and security review (Gate 6).

### S70 - PostgreSQL two-session test of the household lock (GH #163)
- **Status**: DONE (merged via PR #164, squash b0b4871). Test only, no production change. Its two-session pattern (`backend/tests/test_user_lock_postgres.py`: `pg_stat_activity` wait detection, barrier, bounded waits) is reused by S71 and S72.

### S71 - Invite codes I: table, generation, cleanup, CLI (GH #152)
- **Decisions confirmed by the user 2026-12-12**: single-use invite codes, stored in plaintext (so the operator can read them again; no endpoint or UI exposes them); a batch of 20 codes every 10 days, each valid 20 days, so up to 40 are valid at once; expired codes are deleted, used codes are kept until the same 20 days and then deleted too; generation and cleanup are lazy (no scheduler); codes are visible only through a CLI on the server; no admin role.
- **Impact**: new table `invite_codes` (`id`, `code` unique, `created_at`, `expires_at`, `used_at` null, `used_by_household_id` null, FK `ON DELETE SET NULL`) in Alembic revision 0005 (reversible; no data migration). New `app/services/invites.py` (`ensure_invite_codes`, `generate_batch`, `purge_expired`, `consume`), new CLI `python -m app.core.invites list|generate`. Touches `app/main.py` (lifespan hook) and `app/routers/auth.py` (hook after a successful login only). `DB_SCHEMA.md`, `ARCHITECTURE.md` §6.1 and the audit SEC-F21 row updated.
- **Scope**:
  - Codes from `secrets` with at least 80 bits of entropy (16 base32 characters, human friendly, case-insensitive on input).
  - `ensure_invite_codes()` is idempotent: it purges codes older than 20 days, and creates a batch of 20 only when no code was created in the last 10 days. It runs at startup and after each successful login, costs one cheap read when nothing is due, and must never break a login (errors are logged without codes and swallowed).
  - Concurrent calls must not create two batches: lock on PostgreSQL (advisory or row lock, as in `_lock_household`), single writer on SQLite.
  - `list` shows code, state (available, used, expired) and expiry; `generate` creates a manual batch. Codes never appear in logs: the generation log carries only counts.
- **Tests**: batch created when none exists and not before 10 days; second call a no-op; purge at 20 days for used and unused codes; up to 40 valid at once after 10 days; failure in the hook does not fail the login; CLI output; migration up/down/round trip on both dialects; PostgreSQL two-session test: two concurrent `ensure_invite_codes` create exactly one batch (mutation check: without the lock two batches).
- **Definition of Done**: Gate 4 and Gate 5, Gate 6 (security review: plaintext storage judged, entropy, no code in logs), docs synced, migration reversible on an empty DB and on a populated one.
- **Not in scope**: using the codes at registration (S72).

### S72 - Invite codes II: registration requires a code (GH #152)
- **Impact**: contract change of `POST /api/v1/auth/register` (breaking for clients: new required `invite_code`, except on an empty database). `HouseholdRegisterRequest` gains `invite_code` (`extra="forbid"` kept). `ADR-0002` revised: the 409 on an existing email is answered only after a valid code, which narrows the enumeration (SEC-F27 note updated). Rate limit per IP unchanged.
- **Scope**:
  - Order of checks: rate limit, then the code (atomic consume: `UPDATE ... WHERE code = :c AND used_at IS NULL AND expires_at > now`, 1 row or refuse), then email 409, then bcrypt and the inserts, all in one transaction so a failed registration does not burn the code (rollback restores it). Missing, wrong, expired and used codes give the same 403 with the same message; no bcrypt runs before the code is verified.
  - Bootstrap: when the database has no household, registration needs no code (the lifespan seeds only system lookups, never a household, so `COUNT(households) = 0` is the test). The first registration in the window is open to whoever arrives first: accepted for a fresh install, documented in the runbook (register the owner before exposing the tunnel); the same race between two simultaneous first registrations is accepted too, the second one fails on the code.
  - `used_by_household_id` set to the new household.
- **Impact on existing tests (large)**: about every API test registers through `/auth/register`. The `auth_headers`, `world` and similar fixtures need a code helper (a fixture that creates a valid code through the service); the first-household path is covered by its own tests. Planned as the first step of the slice and reviewed on its own.
- **Tests**: no household or user or member created without a valid code (counts checked) for missing, malformed, wrong, expired and used codes; identical status and body in those cases; code consumed exactly once, also when two registrations race on the same code (PostgreSQL two-session test: one 201 and one 403, mutation check: a read-then-write consume lets both through); a failed registration (email taken, weak password) leaves the code usable; first household on an empty database without code, second needs one; per-IP rate limit still applies; bcrypt not called on a refused code (patched hash function); the code never in logs or error bodies; S44 route registry updated.
- **Definition of Done**: Gate 4, 5, 6 (security audit with an addendum closing SEC-F21), docs synced (ADR-0002, ARCHITECTURE §6.1, TEST_PLAN, SECURITY_AUDIT).

### S73 - Invite codes III: registration form and runbook (GH #152)
- **Scope**: the registration form gets an "Invite code" field (IT/EN strings, no hardcoded text, no emoji, no `!`), required unless the server says the database is empty (the form always shows it; the server decides), the generic refusal is shown as a localized message and the field keeps its value; the code is not stored in the browser or logged. `DEPLOYMENT_RUNBOOK.md`: how to read the codes (`docker exec <container> python -m app.core.invites list`), the first-owner window on a fresh install, rotation and the 20 day expiry. Frontend tests for the field, the error and the payload; `designRules` and i18n key parity tests pass.
- **Depends on** S72 deployed together: the order of release is S71, S72, S73 in one deploy (a register form without the field would fail against S72).
- **Definition of Done**: Gate 4 and 5, docs synced; manual browser check by the user (register with a valid, a used and a wrong code).
- **Follow-up (new issue, not in these slices)**: per-household quotas on members and dishes (SEC-F21 recommendation, `MAX_USERS_PER_HOUSEHOLD` exists since S36).

### S74 - Follow-ups of the invite codes: quotas, SEC-F32, SEC-F35 (GH #169, #170, #171)
- **Decisions**: the limits are settings, not constants (asked by the user, who also asked for the users limit to be one): `MAX_USERS_PER_HOUSEHOLD` 50, `MAX_MEMBERS_PER_HOUSEHOLD` 50, `MAX_DISHES_PER_HOUSEHOLD` 5000 (the rows of one import file) and `MAX_TAGS_PER_HOUSEHOLD` 500, each >= 1 (the defaults were proposed by the assistant; the user ran the quotas locally on 2026-12-13, all fine). Taken by the assistant and not explicitly confirmed, open to change: custom course/source types, meal slots and ratings are not limited; SEC-F32 is solved with a PostgreSQL advisory lock (keeps the install flow) rather than by dropping the exemption; SEC-F35 backoff of 10 minutes in memory per process.
- **Scope**: `app/core/quotas.py` (`ensure_below`), checks in `POST /members`, `POST /users` (new Member), `POST /dishes`, `PUT /dishes/{id}` (new tags), `POST /taxonomies/tags` and the dish import (row errors, updates allowed, no tag past the limit); frontend messages IT/EN; `_is_first_household` with `pg_advisory_xact_lock`; `ensure_invite_codes_safely` backoff.
- **Definition of Done**: tests with mutation checks for every check, PostgreSQL two-session test for SEC-F32, docs synced (ARCHITECTURE 6.1, SECURITY_AUDIT section 17, TEST_PLAN, runbook 5d), review gate.

### S37 - Guest attendance in planned meals (GH #3) - BLOCKED: needs spec
Do not slice further until a spec exists. Questions:
1. What is a guest: a named person, an anonymous count ("+2"), or a reusable guest profile?
2. Should guests have dish preferences/dislikes that feed the compatibility alerts, or only count toward headcount?
3. Scope per meal slot only, or also in the weekly default attendance (#11, which is why S33 comes first)?
4. Impact on print/fridge planner and Today view?
5. Any quantity/portion output expected (shopping list)? (Not in the product today.)
Likely dependencies: S29/S34, S33, S30.

### S38 - Automatic weekly menu suggestion (GH #4) - BLOCKED: needs spec
Questions:
1. Rule-based (preferences, tags, attendance, repetition avoidance, meal type) or LLM/external service? An LLM raises a privacy question because family data would leave the host. Recommendation: rule-based first.
2. Which inputs count: member preferences, dish status (`ok`), tags, last-planned date, per-meal ratings from S8?
3. Output: fills the week automatically or proposes a draft the user accepts per slot?
4. Constraints: variety limits, course-type structure (multi-course), alternative dishes, slots already planned?
5. How is quality measured (needed for a testable AC)?
Likely dependencies: S33, S37 (if guests matter), S30/S31.

### S39 - Recipe scraping (GH #6) - BLOCKED: needs spec
Low priority. Note the security impact: the audit's A10 (SSRF) currently passes only because the backend never fetches user-supplied URLs. Scraping introduces SSRF and parsing risk. Questions:
1. Fetch server-side or in the browser (CORS limits)? Recommendation if server-side: allowlist/denylist of private IP ranges, redirect and size/time limits, no credentials.
2. Which sites/formats: schema.org `Recipe` JSON-LD only, or arbitrary HTML?
3. Which fields are imported (title, description, ingredients, source URL, image)? The dish model has no ingredient or image fields today.
4. Copyright/ToS stance on storing scraped content.
5. Does it prefill the dish form for review, or create dishes automatically?
Requires a threat-model update and a `security-engineer` gate. Likely dependencies: S25, S30.

### S40 - Native Android / iOS apps (GH #14, #15) - OUT OF SCOPE
Epics only; do not slice. The responsive SPA from S15 is the current mobile answer. Suggested triage questions: is a PWA (installable, offline shell, home-screen icon) enough? If native is truly required: wrapper (Capacitor) versus separate codebase; store accounts and costs; token storage on device; push notifications. If the answer is PWA, open one new small slice then. Keep issues labeled `epic`/`triage`.

## 4. Traceability Matrix

| Source item | Slice(s) | Notes |
| :-- | :-- | :-- |
| SEC-F01 (default SECRET_KEY) | S25 (report update), S30 (regression test) | Code already remediated in `config.py` validator; report stale |
| SEC-F02 (auth rate limiting) | S24 | Highest priority, public via Cloudflare Tunnel |
| SEC-F03 (CORS wildcards) | S25 | |
| SEC-F04 (HSTS) | S25 | |
| NPM-AUDIT (vite/esbuild) | S26 (detect in CI), S28 (fix) | pip-audit clean |
| QF-1 CI workflow | S26 | |
| QF-2 backend linter | S26 | |
| QF-3 frontend lint and typecheck script | S26 | |
| QF-4 frontend test harness | S27 | |
| DOC-1 Alembic vs auto-migrations | S29 (decision), S34 (conditional implementation) | Decision done (ADR-0001); implementation in S34 |
| DOC-2 duplicate psycopg drivers | S29 | Done: `psycopg2-binary` removed, no `psycopg2` imports |
| DOC-3 gitignored prod compose documented | S29 | |
| TG-1 config/JWT tests | S30 | |
| TG-2 migrations tests | S30 | Destructive dedupe path is untested |
| TG-3 import/export edge cases | S30 | |
| TG-4 theme/date/error/taxonomy utils tests | S31 | |
| TG-5 i18n parity and print engine tests | S31 | |
| #23 print tech debt | S32 | |
| #11 weekly default attendance | S33 | AC confirmed with the user 2026-12-06 |
| #5 user management | S35, S36 | Decisions confirmed by the user 2026-12-12 |
| #152 SEC-F21 open registration | S71, S72, S73 | Invite codes; decisions confirmed by the user 2026-12-12; quotas split to a follow-up issue |
| #163 SEC-F30 lock test | S70 | Test only |
| #3 guest attendance | S37 | Blocked: needs spec |
| #4 weekly menu suggestion | S38 | Blocked: needs spec |
| #6 recipe scraping | S39 | Blocked: needs spec |
| #14, #15 native apps | S40 | Out of scope |

Every in-scope item belongs to exactly one slice (#5 is intentionally split across S35/S36 with disjoint scope).

## 5. Validation Checklist

- [x] Numbering continues from S24; S1-S23 untouched.
- [x] No dependency cycles (see graph above).
- [x] All slices are `S` or `M`; no `L` remains (user management pre-split).
- [x] Security-sensitive slices flagged (S24, S25, S28, S30, S34, S35, S36, S39).
- [x] Needs-spec/triage items are not given invented AC; questions listed.
- [ ] Issue bodies for #11, #23, #5 read and AC copied (NOT possible for the planner: no shell/`gh`). Must be done before S32, S33, S35.
- [ ] User approval of order and of the S29 decision.
- [x] No application code or `docs/PROJECT_STATE.md` modified.

## Issue Map (created 2026-11-21)
S24 #24 · S25 #25 · S26 #26 · S27 #27 · S28 #28 · S29 #29 · S30 #30 · S31 #31 · S34 #32 · S32 #23 · S33 #11 · S35/S36 #5 · S70 #163 · S71/S72/S73 #152 · S37 #3 · S38 #4 · S39 #6 · S40 #14/#15 · S41 #72 (follow-up #71)
