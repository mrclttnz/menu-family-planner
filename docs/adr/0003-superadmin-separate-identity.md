# ADR-0003: Superadmin as a separate identity, aggregate-only statistics

- **Status**: Accepted (decision 2026-12-14, slices S78-S81, issue #186).
- **Deciders**: project owner (choices made in the #186 session), implemented by Bottega.

## Context
The operator needs an application-level view across households (how many are registered, how many dishes, which date range their meals cover) without being able to read what a family entered. Until now every query is scoped to one household (anti-IDOR, ARCHITECTURE 6.2) and no actor crosses that boundary. The issue lists what the superadmin may see (counts, dates, the household name) and what it must not (account details, names, the content families enter).

## Decision 1: a separate `admin_users` table and token kind (not a third role in `users`)
- Rejected: `role='superadmin'` in `users`. It would need `household_id` and `member_id` nullable, a changed composite foreign key and role check, and every piece of code that assumes "a user has a household" would have to be re-audited: a regression there is a cross-tenant leak.
- Chosen: table `admin_users` (revision 0006) with no household, no member and no role. Household routes look the caller up in `users`, so an admin can never resolve there.
- The token carries `typ="admin"`, `sub` = the admin id, `ver` = `token_version`, no `uid`, and lasts 30 minutes (household tokens: 7 days). Household dependencies require `uid`, so an admin token gets 401 on them; the admin dependency requires `typ="admin"`, which a household token never has, so the reverse holds too. The admin is reloaded on every request: deactivation or a password reset ends sessions at once.
- Login (`POST /admin/auth/login`) has its own per-IP bucket and its own per-account bucket (key prefix `admin-login:`), same limits and timing equalization as the household login (ADR-0002), so failures on one side never lock the other.

## Decision 2: superadmins are created from the CLI only
`python -m app.core.superadmin create|reset-password|deactivate|activate|list`, run on the server (`docker exec -it ...`), like the invite codes. No endpoint creates, promotes or lists admins, so no request can make an admin. The password is read without echo (or from stdin with `--password-stdin`), never from an argument; at least 12 characters. `reset-password` and `deactivate` bump `token_version`.

## Decision 3: aggregates only, enforced by schema and by test
- `GET /admin/overview` and `GET /admin/households` (paginated, at most 100 per page) return counts, dates and the household name: accounts (owners, members, active, deactivated), family members, dishes, tags, meals with at least one dish with the first and last date, meals of the last 4 weeks, the latest access, and the number of households without an access in 30 days.
- The services run only `COUNT`/`MIN`/`MAX`/`GROUP BY`, one grouped query per metric, and select no text of a household except `households.name`. The response schemas list every field and use `extra="forbid"`. `tests/test_admin_stats.py` seeds sentinel values (dish titles, member names, notes, descriptions, tags, emails) and asserts none appears in any response, and that the field sets are exactly the documented ones.
- The household name is shown on purpose (decided in #186). Emails, user names and member names are not.
- "Latest access" is `users.last_login_at` (revision 0007): set at registration and login, and refreshed by an authenticated request at most once an hour (a token lasts days, so the login alone would miss an active user). Existing users have no value until their first request: they show "No data" and are not counted as inactive.

## Decision 4: UI at `/admin`, same bundle, lazy
A separate app (`frontend/src/admin/`) loaded with `React.lazy` only on `/admin`; the household app is not mounted there. Own token key (`menu_design_admin_token`) and API client: the household token is never sent to admin routes and a 401 there does not touch it. No link from or to the household sign-in. The backend SPA fallback already serves `/admin`.

## Consequences
- Exposure: an account with cross-household privileges is reachable through the tunnel with login only (decision of the owner; no switch, no network restriction for now). Mitigations: separate throttling, 30-minute tokens, CLI-only creation, aggregate-only data. Residual risk: a stolen admin password reveals aggregate statistics and household names, nothing else. Revisit if more statistics are added: any new field must go through the same whitelist and sentinel test.
- Availability (SEC-F37): the admin login has its own limiter with two buckets, (account, client IP) at 10 failures per 15 minutes and the account alone at five times that. Knowing the admin email is enough to lock out your own IP only; reaching the global cap takes many IPs. The counters are in memory, so restarting the container clears them. Failed logins are logged without the email. The CLI refuses to deactivate the last active superadmin and to set a whitespace-only, common or repetitive password (SEC-F38).
- The admin token carries `aud="admin"` and is decoded with that audience; a household token has none and is decoded without one. PyJWT refuses a mismatch in both directions, and household tokens with a `typ` claim are refused too, so the separation does not rest on one claim check (SEC-F42).
- The statistics routes are limited to 60 requests per minute per IP and the overview is cached for 30 seconds (SEC-F40).
- Small households can be re-identified from counts and dates by someone who knows them; accepted, the admin is the operator.
- Revision 0006 and 0007 are reversible (`alembic downgrade 0005` drops `admin_users` and `users.last_login_at`).
- More statistics later (#186 says so): add the field to the schema, the service and the test's expected set.
