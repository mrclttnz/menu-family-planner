# Test Strategy & Automated Verification Plan (`docs/TEST_PLAN.md`)
## Project: Menu Design

> **Bottega Profile**: `forge` (MVP / Standard Application / Moderate-Risk)  
> **Status**: Verified — 321 backend tests passing (S48) + 107 frontend tests (S46); per-slice evidence in `docs/PROJECT_STATE.md`  
> **Author**: Bottega QA Engineer (`qa-engineer`)

---

## 1. Test Strategy Overview

The testing strategy ensures high test confidence without brittle mocks:
- **Fast, Deterministic In-Memory SQLite Isolation**: Each test run uses an isolated in-memory SQLite database (`sqlite:///:memory:`) initialized with master lookups and cleaned up after execution.
- **Strict Traceability**: Every requirement from `docs/PRD.md` maps to dedicated test cases.
- **Negative & Security Shift-Left Gates**: Verifies input bounds, unique constraints, invalid URLs, and strict tenant isolation (Anti-IDOR).

---

## 2. Test Suite Mapping to PRD Requirements

| Requirement / User Story | Test File | Verified Scenarios | Status |
| :--- | :--- | :--- | :--- |
| **`US-01` Household Setup & Auth** | `backend/tests/test_auth.py` | Registration, duplicate email rejection (409), password length validation (422), login success, invalid password rejection (401), protected `/auth/me`. | **PASS** |
| **`US-01` Family Members Management** | `backend/tests/test_members.py` | Create adult/child members, duplicate name rejection in same household (409), list members, update member profile, delete member. | **PASS** |
| **`SEC-01` Tenant Boundary (Anti-IDOR)** | `backend/tests/test_members.py`, `backend/tests/test_dishes_and_preferences.py` | Household B cannot read or delete members or dishes belonging to Household A (returns 404/403). | **PASS** |
| **`SEC-01` Anti-IDOR sweep on every `/api/v1` route (Issue #59)** | `backend/tests/test_idor_all_routes.py` | Routes with path IDs are enumerated from the OpenAPI schema. For each, household B's token on household A's IDs must get 404/403; routes with several IDs are also tried with B's own IDs plus one foreign ID (cross-tenant mix), and household A's data must be unchanged afterwards. The owner's control call must not be 404/403/422 (no vacuous passes). No exception: since #86 the three child DELETEs (dish assignment, note, rating) answer 404 on a foreign or missing child ID too, so the former `IDEMPOTENT_NOOP` allowlist is gone. `test_openapi_enumeration_misses_no_route` cross-checks the OpenAPI enumeration against the routers' own route lists. `test_every_id_route_is_covered` fails if a new route with path IDs is missing from the `ROUTE_BODIES` registry or from `EXEMPT` (explicit, reasoned allowlist). | **PASS** |
| **`SEC-01` Child DELETEs on a meal slot (Issue #86)** | `backend/tests/test_taxonomies_and_tenant_isolation.py`, `backend/tests/test_idor_all_routes.py` | Removing a dish not assigned to the slot, a missing note, or a missing rating answers 404 with a specific message and changes nothing (was a silent 200); a second removal of the same dish or rating is 404. Frontend (not covered by an automated test, there is no `App.tsx` test; checked by code review): the three removal handlers in `App.tsx` reload the calendar even when the DELETE fails, so a double click or a stale view realigns instead of showing stale data. | **PASS** |
| **`OPS-2` Read-only backup role (Issue #71)** | manual, `scripts/create_backup_role.sh` + `db-utilities` image | No automated test (needs Docker and PostgreSQL 16). Verified by hand on a throwaway `postgres:16-alpine` migrated to Alembic head: the script creates `menu_backup` and is idempotent on a second run; it rejects a password under 16 characters, the `CHANGEME` placeholder, role names outside `[a-z_][a-z0-9_]*` or over 63 characters, and (exit code 3, nothing changed) an existing role that is a superuser (`menu_user`) or owns a table; it reads both values from `./.env.production` when they are not in the environment (rotation verified: login with the new password); the password never appears in `docker logs` of the server; as `menu_backup`, `SELECT` works and `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `DROP TABLE`, `ALTER TABLE`, `CREATE TABLE` in `public` and `setval` all fail (permission denied / must be owner); a table created by the application role after the grant is readable and is in the dump; `backup-now` in the `db-utilities` image (read-only filesystem, `cap_drop: ALL`) as `menu_backup` writes a complete dump; restoring it as `menu_user` into an empty database gives the same row counts, table count and `alembic_version`. | **PASS (manual, 2026-12-07)** |
| **`SEC-F02` Per-account login throttle and enumeration (Issue #35, ADR-0002)** | `backend/tests/test_account_throttle.py`, `backend/tests/test_auth.py` | After `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` failed logins for one email, the next login is `429` + `Retry-After` even with the right password; below the limit the right password works; unknown emails are throttled identically (same status, body and `Retry-After`: no oracle); other accounts unaffected; case variants of the email share one bucket; a successful login clears the counter; the throttle lifts exactly when the window slides; blocked attempts run no bcrypt and are not recorded; `AUTH_RATE_LIMIT_ENABLED=false` disables it; register 409s do not count; 16 threads released together on one account through `reserve_account_login_attempt` (unit level, no HTTP): exactly the limit get through and the rest get 429 (atomic check and record; a non-atomic mutant fails it); a blocked hit is not recorded and the key cap holds; settings `< 1` are rejected. Login timing on unknown emails (dummy bcrypt, S24): `test_login_unknown_email_still_runs_bcrypt`. Register 409 for an existing email is kept by decision (ADR-0002, existing tests unchanged). | **PASS** |
| **`US-02` Multi-Course Dish Catalog** | `backend/tests/test_dishes_and_preferences.py` | Assigning multiple courses (e.g., `Primo` + `Piatto unico`), recipe source bookmarking, catalog search and filtering. | **PASS** |
| **`US-03` Per-Member Preferences** | `backend/tests/test_dishes_and_preferences.py` | Default preference evaluates to `neutral`, explicit updates for `favorite` and `dislike` recorded per `(Dish, Member)`. | **PASS** |
| **`US-04` Exception-Based Attendance** | `backend/tests/test_calendar_and_attendance.py` | All household members are `is_attending = True` by default without manual setup. Toggling off records an absence exception. | **PASS** |
| **`US-05` Smart Compatibility Warnings** | `backend/tests/test_calendar_and_attendance.py` | Warning badge shown when dish disliked by attending member; warning disappears when disliker is absent (clearance); "Hit" badge when loved by all attendees. | **PASS** |
| **`US-06` Dynamic Daily Meal Slots** | `backend/tests/test_calendar_and_attendance.py` | Adding a custom meal slot (e.g. `Brunch`) to a date, deleting default `Lunch` slot for special days. | **PASS** |
| **`US-08` Attendance Date Range Validation** | `backend/tests/test_calendar_and_attendance.py` | Validates strict date ordering (`start_date <= end_date`) and maximum query window limits. | **PASS** |
| **`US-09` Alternative Dishes & Targeted Compatibility (`P002`)** | `backend/tests/test_calendar_and_attendance.py` | Dishes assigned to specific diners evaluate compatibility exclusively against those targeted attendees. | **PASS** |
| **`US-10` Decoupled Per-Meal Ratings (`J001`-`J003`)** | `backend/tests/test_calendar_and_attendance.py` | Testing meal satisfaction rating thumbs up/down and ensuring zero side-effects on permanent member preferences. | **PASS** |
| **`US-11` Meal Type Slot Deletion (`P009`)** | `backend/tests/test_calendar_and_attendance.py` | Deleting a meal type slot from the calendar when no dishes are assigned. | **PASS** |
| **`US-12` Meal Slot Notes (`P010`)** | `backend/tests/test_calendar_and_attendance.py` | Updating, retrieving, and clearing general meal slot notes (e.g. "Pranzo dalla nonna"). | **PASS** |
| **`US-13` Dish Course Update Validation** | `backend/tests/test_dishes_and_preferences.py` | Updating dish courses ensuring validated relational consistency and non-empty categories. | **PASS** |
| **`US-14` Default Dish Status OK (`D001`)** | `backend/tests/test_dishes_and_preferences.py` | Verifies default `is_default` flag on `'ok'` status when creating new dishes. | **PASS** |
| **`US-15` Optional Source Type (`D002`)** | `backend/tests/test_dishes_and_preferences.py` | Creating dishes without specifying a recipe source type. | **PASS** |
| **`US-16` Dish Consumption Feedback Notes** | `backend/tests/test_dishes_and_preferences.py` | Adding multiple timestamped notes to a meal slot dish and retrieving historical feedback via `/dishes/{id}/notes`. | **PASS** |
| **`US-17` Export Dishes (CSV, XLSX, JSON)** | `backend/tests/test_dishes_import_export.py` | Exporting dishes across all 3 formats with English headers, quoting commas, list courses, lookup resolutions, and search filter. | **PASS** |
| **`US-17` Download Import Templates** | `backend/tests/test_dishes_import_export.py` | Downloading example templates for XLSX, CSV, and JSON with canonical English headers. | **PASS** |
| **`US-17` CSV Dish Import (English)** | `backend/tests/test_dishes_import_export.py` | Parsing CSV with English headers, multi-course formats, lookup resolution, and DB persistence. | **PASS** |
| **`US-17` JSON Dish Import** | `backend/tests/test_dishes_import_export.py` | Parsing JSON array of dishes with English keys and native course lists. | **PASS** |
| **`US-17` Duplicate Conflict Resolution** | `backend/tests/test_dishes_import_export.py` | Verifying skip mode preserves existing dish vs update mode overwriting attributes. | **PASS** |
| **`US-17` Row Error Reporting** | `backend/tests/test_dishes_import_export.py` | Reporting missing title, invalid status, and missing course types per row. | **PASS** |
| **`US-17` Formula Injection Sanitization** | `backend/tests/test_dishes_import_export.py` | Verifying formula triggers (=, +, -, @) are neutralized on export and import. | **PASS** |
| **`US-18` Meal Planner Attendance Indicator & Modal (`S11` / Issue #8)** | `frontend/` build & UI validation | Concise `Users` icon + textual summary ("solo...", "no...") in lower-left cell corner across matrix views (`compact_h`, `compact_v`) and slot header (`detailed`); interactive attendance modal matching `TodayView` styling with live preview, batch toggle diff, and save/cancel. | **PASS** |
| **`US-19` Meal Planner Edit Assigned Dish & Diners (`S12` / Issue #9)** | `backend/tests/test_calendar_and_attendance.py`, `frontend/` build | Clickable dish title in all matrix views (`compact_h`, `compact_v`, `detailed`) opening edit modal to modify diner assignment (`PATCH /calendar/slots/{id}/dishes/{dish_id}` or all diners). | **PASS** |
| **`US-22` Prevent Duplicate Dish Name (`S17` / Issue #17)** | `backend/tests/test_dishes_and_preferences.py`, `frontend/` build | Case-insensitive and trimmed duplicate rejection on creation (400) and title rename (400); identical title allowed across different households (multi-tenant isolation); client-side instant validation on both catalog modal and quick create form. | **PASS** |
| **`QF-4` Frontend test harness (`S27` / Issue #27)** | `frontend/src/dateUtils.test.ts`, `frontend/src/components/TagColorPicker.test.tsx` | Vitest + React Testing Library + jsdom run by `npm test` locally and in CI; smoke tests: pure util (date range/format) and i18n-rendered component (language switch, localized validation error). Characterization coverage follows in S31. | **PASS** |
| **`US-04` AC7 Today's Table day navigation (`S42` / Issue #73)** | `frontend/src/components/DatePickerModal.test.tsx`; manual browser check | Previous/next day, picker selection and month navigation, "Today" button disabled on today, empty-state text for other days; month grid padding. Outside-week loading in `App.tsx` verified manually only (no automated test, see backlog). | **PASS** |
| **`IMP-1` Dish import fixes (`S45` / Issues #49, #50, #51, #52, #55)** | `backend/tests/test_import_export_edge_cases.py` | The five characterization tests of S30 that pinned these defects were rewritten to the fixed behavior. #49: title over 200, source reference over 255, source URL over 1000, course and source names over 50 are row errors, valid rows still import, nothing is created (courses, tags, sources) for a rejected row. #50: JSON `tags` as an array creates one clean tag per element, export JSON to import JSON preserves tags, a plain string is still split on commas. #51: in update mode with the same title twice the last row wins (courses and tags replaced, never merged), also with courses only and with three rows. #52: the canonical stored form is the neutralized one; export then import is idempotent in csv, xlsx and json (skip and update modes), raw and already escaped titles are the same dish, the formula defense is unchanged after a round trip. #55: an oversized upload is read in chunks and abandoned (read bytes <= limit + 1 chunk), just over the limit is rejected. Found by the Gate 6 review and fixed: dishes and tags created through the API are stored raw (`-Zuppa`) while export escapes them, so titles and tags are matched on a key that ignores the neutralizing quote (tests: API-created dish and tag round trip in csv, xlsx and json without duplicates, update mode keeps the raw title, a 200 character title with a trigger prefix is skipped on reimport); a rejected row with a new course and a too long source name creates nothing; tags that differ only after 50 characters are one tag. Mutation checks: reverting each fix makes its tests fail (one gap found and closed: the two-row duplicate test passed by accident when a new tag forced a flush). | **PASS** |
| **`IMP-2` Taxonomy blank names and import format (`S46` / Issues #53, #54)** | `backend/tests/test_import_export_edge_cases.py`, `backend/tests/test_taxonomies_and_tenant_isolation.py`, `frontend/src/components/ImportNewItems.test.tsx` | The three S30 tests that pinned these findings were rewritten. #53: a whitespace-only course or source name is 422 and nothing is created, names are stored trimmed (and duplicates still 409). #54: CSV delimiter detected (comma default, semicolon, tab; commas or semicolons inside quoted values do not change it; an exported file converted to semicolons imports back), Italian headers recognized in CSV and JSON, unknown courses and sources are still created but listed in `created_courses` / `created_sources` (once per name, not for existing entries, not for rejected rows); the import summary shows them. Mutation checks: reverting the delimiter detection, the Italian aliases, the blank-name validator and the created lists makes tests fail. | **PASS** |
| **`IMP-3` Import header conflicts and 50-character trigger tags (`S47` / Issues #92, #95)** | `backend/tests/test_import_export_edge_cases.py` | Two headers mapping to the same column are rejected for CSV, XLSX and JSON (pairs `titolo`/`title`, `title`/`name`, `source`/`fonte`, `note`/`nota`, `source_type`/`source`); blank headers are not conflicts; repeated unknown columns are ignored and a repeated known header is rejected; two trigger tags differing only at character 50 in one row create one tag without error; dishes `-x` and `'-x` are updated separately (both creation orders), a 50-character trigger tag is not merged with a 49-character one, the too-long prefixed title error mentions 199; a 50-character tag starting with a formula trigger matches the existing tag and is not duplicated on re-import. Mutation check: 7 of the first 9 new test cases fail on main, the 3 added after review fail without their fix. | **PASS** |
| **`TG-4` Frontend util characterization (`S31` / Issue #31)** | `frontend/src/{dateUtils,themeUtils,errorUtils,taxonomyUtils}.test.ts` | Pins current behavior, no production change. Dates: Monday/Saturday/Sunday/"today" week starts, month/year/DST edges, locale mapping. Theme: hex normalization and fallback, RGB/HSL conversions, 10-shade ramp anchored at 600, CSS variables and localStorage persistence. Errors: Pydantic item and API error mapping, status fallbacks, IT and EN. Taxonomies: localized names with fallback to the stored name, compatibility message by status. Quirk pinned: with a light base color (default `#4884e5`) shade 600 is lighter than 500, so the ramp is not monotonic. | **PASS** |
| **`TG-5` i18n parity and print engine characterization (`S31` / Issue #31)** | `frontend/src/locales.test.ts`, `frontend/src/components/CalendarView.print.test.tsx` | IT/EN same keys, no empty values, same `{{placeholders}}`, 20+ print keys, fallback to `it`. Print (before the S32 refactor): header (title, household, range, view badge), `@page` size/height per view, text scale classes, `--print-lines`, print modal (layout, text size, `window.print` after 150 ms), fridge planner (7 day boxes + notes box with 5 lines, dishes, assigned members, slot notes, attendance summary, empty slots, long titles, meal order). Not covered: real print geometry (manual preview). | **PASS** (manual print preview is part of the S32 DoD) |
| **`PRINT-1` Print layout refactor and improvements (`S32` / Issue #23)** | `frontend/src/components/CalendarView.print.test.tsx`, `frontend/src/printFit.test.ts`, `frontend/src/designRules.test.ts` (now also covers `components/**`); manual print preview in headless Chromium | The S31 characterization tests passed unchanged after extracting the print code into `components/print/` (commit `refactor(print)`); then deliberately changed: ruled handwriting area instead of 5 dashed lines. New: per-box line and meal counts (`--print-box-lines`, `--print-box-meals`), wrap-aware estimate, meal cards, `print-fit-f` only for the fridge layout, ink saver toggle (`print-mono`, off by default). Manual A4 PDFs of the fridge planner (3 text sizes) and of the vertical grid, in color and ink saver: every box fits on one page; the vertical view output is byte-identical to before. A first version under-estimated wrapped titles and cut the busiest box: found in the preview, fixed with the wrap estimate. | **PASS** (manual print preview done by the user 2026-12-05) |
| **`UI-2` Print: vertical grid on one page (`S43` / Issue #77)** | `frontend/src/printFit.test.ts`; manual print preview | `maxPrintLines` (minimum 3, dishes + attendance line + note). Print geometry measured in headless Chromium at A4 (3 meal types, 4 dishes and a note per cell, all three font sizes): table height 1076px on a 1077px page box (was 1128-1327px before the fit). | **PASS** (print preview checked by the user 2026-12-05) |
| **`UI-1` UI design rules (`S43` / Issue #77)** | `frontend/src/designRules.test.ts`, `frontend/src/components/CompatibilityStatus.test.tsx`, `backend/tests/test_calendar_and_attendance.py` | Every icon-only X button has an accessible name (aria-label or title); component sources contain no text below 12px, hue gradients, `transition-all`, backdrop blur, uppercase/tracked labels, bold/italic, off-grid half-step spacing, hover scale, text-glyph icons or emoji (print variants excluded); i18n files (IT/EN) contain no emoji and no `!`; compatibility indicator renders each state with a decorative dot; backend compatibility messages carry no emoji or `!`. Manual: desktop/mobile screenshots, print preview of the Meal Plan. | **PASS** (manual print check done by the user 2026-12-05) |
| **`NPM-AUDIT` Frontend toolchain upgrade (`S28` / Issue #28)** | `frontend/` lint, typecheck, `npm test`, build, `npm audit`, Docker build | vite 8 / vitest 5 upgrade: `npm audit` 0 vulnerabilities, 7 frontend tests pass, production build and Docker image build OK, CI audit step enforcing. Manual browser check of print/theme/i18n done by the user on 2026-11-22: OK. | **PASS** |
| **`TG-1` Config & JWT characterization (`S30` / Issue #30)** | `backend/tests/test_config_and_jwt.py` | `SECRET_KEY` validator (min 32 chars, default rejected in production for any case/whitespace, marker substring check; SEC-F01 regression), rate-limit and CORS settings parsing; JWT expired / wrong secret / tampered payload and signature / `alg=none` / other HMAC algorithm / missing or non-integer `sub` / unknown or deleted household / malformed `Authorization` header. A validly signed token without `exp` or `sub` is rejected (S48, #56: `test_decode_access_token_requires_exp_and_sub`, `test_token_without_exp_is_rejected`). Header/CORS tests already live in `test_security_headers_cors.py` (S25). | **PASS** |
| **`S34` Alembic revisions and bootstrap (Issue #32)** | `backend/tests/test_alembic_migrations.py` | Fresh DB reaches head with no diff vs the models and with the expression index; idempotent upgrade; downgrade to base then upgrade round-trip; legacy (pre-Alembic) DB is stamped and ends identical to a fresh one; legacy DB with missing columns/tables repaired with data kept; unrecoverable gap is not stamped; duplicate dishes need explicit `ALLOW_LEGACY_DEDUP` consent; `assert_schema_current`. Every pytest run also migrates the throwaway lifespan DB via Alembic (`conftest.py`). Verified manually on PostgreSQL 16: fresh vs legacy `pg_dump -s` identical, `alembic check` clean, Docker image end to end (empty DB, legacy DB, restart, fail-closed on bad credentials). | **PASS** |
| **`TG-2` Startup migrations characterization (`S30` / Issue #30)** | `backend/tests/test_migrations.py` | `run_auto_migrations` (now only the legacy bridge used by `app.core.db_bootstrap`) on legacy-shaped SQLite databases: missing `is_default` columns added and `ok` status marked default (existing household default preserved), missing `tags` / `dish_tags` / `meal_slot_dish_ratings` recreated, dish dedupe (case/whitespace-insensitive, lowest id kept, per household, slot and preference references repointed or dropped without unique violations), unique index created and enforced, idempotent second run, no-op on up-to-date DB. **Not covered**: PostgreSQL `SERIAL` DDL branches (SQLite-only suite; a Postgres CI job is a follow-up, to be decided with S34). | **PASS** |
| **`TG-3` Import/export, taxonomies and tenant isolation characterization (`S30` / Issue #30)** | `backend/tests/test_import_export_edge_cases.py`, `backend/tests/test_taxonomies_and_tenant_isolation.py` | Empty / malformed / oversize (5 MB) files, wrong extension, BOM, header aliases, numeric xlsx cells, course formats, status by code/name/label, unknown course/source auto-creation, partial failure, in-file duplicates, formula injection on export (csv/xlsx/json, tags, custom status label), lossless round-trip, tag creation on import; course/source/status/tag CRUD edge cases (duplicates, validation, delete of an in-use tag); tenant isolation on taxonomies, tags, statuses, slot notes, ratings, assignments and note history. Defects found are tracked as issues #49-#56 (not fixed in S30); #49-#54 are pinned by characterization tests marked `# pins #NN` (usually named `*_currently_*`), #55 (size checked after full read) was not pinned by a test and #56 (JWT `exp`) was fixed in S48 (`test_token_without_exp_is_rejected`). | **PASS** |
| **`US-07` Frontend SPA Verification** | `frontend/` build pipeline | TypeScript compile (`tsc`), JSX bundling with Vite, production assets generated without errors, static mount verified on FastAPI. | **PASS** |

---

## 3. Fresh Execution Evidence

### Backend Pytest Execution Evidence
```text
============================= test session starts ==============================
platform linux -- Python 3.14.4, pytest-9.1.1, pluggy-1.7.0 -- /home/marco/work/menu-design-2/backend/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/marco/work/menu-design-2/backend
configfile: pytest.ini
testpaths: tests
plugins: asyncio-1.4.0, anyio-4.15.1
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=None, asyncio_default_test_loop_scope=function
collecting ... collected 34 items

tests/test_auth.py::test_register_success PASSED                         [  2%]
tests/test_auth.py::test_register_duplicate_email PASSED                 [  5%]
tests/test_auth.py::test_register_weak_password PASSED                   [  8%]
tests/test_auth.py::test_login_success PASSED                            [ 11%]
tests/test_auth.py::test_login_invalid_password PASSED                   [ 14%]
tests/test_auth.py::test_get_me PASSED                                   [ 17%]
tests/test_auth.py::test_get_me_unauthorized PASSED                      [ 20%]
tests/test_calendar_and_attendance.py::test_default_calendar_and_exception_based_attendance PASSED [ 23%]
tests/test_calendar_and_attendance.py::test_custom_slot_brunch_and_delete_lunch PASSED [ 26%]
tests/test_calendar_and_attendance.py::test_smart_compatibility_alert_and_absence_clearance PASSED [ 29%]
tests/test_calendar_and_attendance.py::test_attendance_date_range_validation PASSED [ 32%]
tests/test_calendar_and_attendance.py::test_alternative_dishes_targeted_compatibility PASSED [ 35%]
tests/test_calendar_and_attendance.py::test_slot_dish_ratings_and_independence_from_dish_preferences PASSED [ 38%]
tests/test_calendar_and_attendance.py::test_delete_slots_by_meal_type_p009 PASSED [ 41%]
tests/test_calendar_and_attendance.py::test_meal_slot_notes_p010 PASSED   [ 44%]
tests/test_dishes_and_preferences.py::test_taxonomies PASSED             [ 47%]
tests/test_dishes_and_preferences.py::test_create_dish_with_multi_courses_and_preferences PASSED [ 50%]
tests/test_dishes_and_preferences.py::test_dish_tenant_isolation PASSED [ 52%]
tests/test_dishes_and_preferences.py::test_update_dish_validates_courses PASSED [ 55%]
tests/test_dishes_and_preferences.py::test_default_status_ok_flag PASSED [ 58%]
tests/test_dishes_and_preferences.py::test_optional_source_type_dish_creation PASSED [ 61%]
tests/test_dishes_and_preferences.py::test_slot_dish_multiple_notes_and_history PASSED [ 64%]
tests/test_dishes_and_preferences.py::test_tags_taxonomy_crud_and_validation PASSED [ 66%]
tests/test_dishes_and_preferences.py::test_dishes_with_tags_and_filtering_and_search PASSED [ 69%]
tests/test_dishes_import_export.py::test_export_dishes_csv_xlsx_and_json PASSED [ 71%]
tests/test_dishes_import_export.py::test_download_template_all_formats PASSED [ 74%]
tests/test_dishes_import_export.py::test_import_dishes_csv_english PASSED [ 76%]
tests/test_dishes_import_export.py::test_import_dishes_json PASSED       [ 79%]
tests/test_dishes_import_export.py::test_import_duplicates_skip_and_update PASSED [ 82%]
tests/test_dishes_import_export.py::test_import_validation_and_row_errors PASSED [ 84%]
tests/test_dishes_import_export.py::test_formula_injection_defense PASSED [ 87%]
tests/test_dishes_import_export.py::test_import_and_export_dishes_with_tags PASSED [ 89%]
tests/test_dishes_and_preferences.py::test_prevent_duplicate_dish_names PASSED [ 90%]
tests/test_members.py::test_create_and_list_members PASSED               [ 92%]
tests/test_members.py::test_create_duplicate_member_name_fails PASSED   [ 95%]
tests/test_members.py::test_update_member PASSED                         [ 97%]
tests/test_members.py::test_delete_member PASSED                         [100%]

======================== 40 passed, 1 warning in 15.33s ========================
```

### S30 Backend Evidence (2026-11-22)
```text
cd backend && .venv/bin/python -m pytest -q   -> 219 passed (210 after S30, +9 Alembic tests in S34)
cd backend && .venv/bin/ruff check .          -> All checks passed
```
Production code untouched: the diff of S30 is limited to `backend/tests/` and docs. Findings: #49 (title length on import), #50 (JSON tags list), #51 (update mode in-file duplicates), #52 (formula title round-trip), #53 (blank taxonomy names), #54 (CSV separator / Italian headers / silent course creation), #55 (upload size checked after full read), #56 (JWT `exp` not required).

### S43 Evidence (2026-12-05)
```text
cd frontend && npm test            -> 27 passed (10 before S43)
cd frontend && npm run typecheck   -> OK;  npm run lint -> 0 errors, 20 warnings (baseline)
cd frontend && npm run build       -> OK
cd backend  && pytest -q           -> 219 passed;  ruff check . -> All checks passed
```
Note: `npm audit` reported 1 critical advisory on the transitive `cross-spawn` (7.0.0 - 7.1.0), already in the lockfile before S43; fixed in this slice with `npm update cross-spawn` (lockfile only), `npm audit` now reports 0 vulnerabilities.

### Frontend TypeScript & Vite Build Evidence
```text
> menu-design-frontend@1.0.0 build
> tsc && vite build

vite v8.3.8 building client environment for production...
✓ 1977 modules transformed.
dist/index.html                   0.76 kB │ gzip:   0.50 kB
dist/assets/index-B6IgYBJ6.css   44.85 kB │ gzip:   7.97 kB
dist/assets/index-CKb5S8Aq.js   415.36 kB │ gzip: 110.36 kB
✓ built in 1.04s
```
