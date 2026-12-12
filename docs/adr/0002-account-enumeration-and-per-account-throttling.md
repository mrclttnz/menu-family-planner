# ADR-0002: Account enumeration on register and per-account login throttling

- **Status**: Accepted (decision 2026-12-07, slice S51, issue #35).
- **Deciders**: project owner (choices made in the S51 session), implemented by Bottega.
- **Revision (S72, issue #152, 2026-12-12)**: Decision 1 narrowed, see the note under it.

## Context
The S24 security gate (`docs/SECURITY_AUDIT.md`, section 6, findings 5 and 6) left three items for a product decision:
1. Login timing on unknown emails: **already fixed in S24**, login always runs one bcrypt verification, against a fixed dummy hash when the email does not exist (`backend/app/routers/auth.py`; regression test `test_login_unknown_email_still_runs_bcrypt` in `backend/tests/test_auth.py`).
2. `POST /auth/register` answers `409` when the email is already registered, which tells anyone whether an email has an account.
3. Rate limiting is per client IP only (`AUTH_RATE_LIMIT_PER_MINUTE`, default 10/min): a credential-stuffing attack spread over many IPs against one account is not slowed.

## Decision 1: keep the explicit 409 on register
A generic register response cannot hide the outcome today: a successful registration returns a JWT immediately, and there is no email channel to send "check your inbox" for both the new and the existing case. Even with a generic error body, the two paths differ (token vs no token, and the existing-email path skips the bcrypt hash and the insert, so it is faster).
- The 409 stays, with its current message. The per-IP limit on register still applies (10/min by default).
- Accepted risk: an attacker can test whether an email is registered at a rate of `AUTH_RATE_LIMIT_PER_MINUTE` per IP. Impact is low (family app, the email reveals only that a household uses the service).
- Revisit when identity is reworked (#5, slices S35/S36: per-member accounts) or when the app gets an outbound email channel; then registration can become "we sent you a link" for every email.

> **Revision S72 (#152, SEC-F21)**: registration now requires a single-use invite code (except for the first household of an empty database). The code is checked first, so the 409 on an existing email is answered **only to a caller holding a valid code** (a refused code gets one identical 403 and learns nothing about any email), and a 409 does not spend the code. The enumeration risk above shrinks from "anyone, 10 per minute per IP" to "someone you invited". The 409 itself stays for the same reason as before (a successful registration returns a token and there is no email channel). The authenticated twin on `POST /users` (SEC-F27) is unchanged: it is reachable only by an owner, and owners now come from invitations.

## Decision 2: per-account throttle on failed logins (generous cap, no permanent lock)
- At most `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` (default 10) failed logins per account in a sliding window of `AUTH_ACCOUNT_WINDOW_SECONDS` (default 900 s). Above it, login for that account answers `429` with `Retry-After` (the same response body as the per-IP limit) until the oldest failure leaves the window.
- The account is the submitted email, normalized like the login lookup (lowercase, trimmed), **whether or not it exists**, so the 429 is not a new enumeration oracle.
- Each attempt is counted atomically (check and record under one lock) **before** the bcrypt verification, so concurrent guesses cannot all slip past the check: the cap is exact. A successful login clears the counter, so in effect only failures accumulate. A blocked attempt is not recorded and runs no bcrypt (no self-extending lock, no CPU cost).
- Rejected: a progressive server-side delay (`sleep`). Endpoints run in a bounded thread pool, so sleeping requests would let an attacker exhaust it (a DoS on every user). Rejected: a lock until manual unlock (lets an attacker lock a victim out indefinitely).
- Accepted trade-off: an attacker who knows a victim's email can keep that account throttled by sending 10 wrong passwords every 15 minutes; the victim then waits at most `Retry-After` seconds. The per-IP limit still applies to the attacker.
- Implementation: a second in-memory `SlidingWindowLimiter` (`account_limiter` in `backend/app/core/rate_limit.py`) with keys that are SHA-256 hex digests of the normalized email (fixed size, no raw emails in memory) and an LRU cap of 50,000 keys (worst case about 50-60 MB). The window is read once at startup. Disabled together with the per-IP limiter by `AUTH_RATE_LIMIT_ENABLED=false`.
- Residual risks: state is per process and lost on restart (single worker, like the per-IP limiter); an attacker can evict a victim's counter by spraying more than 50,000 distinct emails with failed logins inside one window, each still limited per IP. In practice that flush needs about 50,000 bcrypt verifications inside the window, likely beyond what one worker can do. A weak oracle remains: the counter of an existing account is cleared when its owner logs in, which never happens for an unknown email, so an attacker who spreads failures over the window and sees fewer 429s than expected learns that the account exists and was used in that window (needs the victim to log in meanwhile; LOW). Keep the Cloudflare WAF rate-limit rule as the outer layer.

## Consequences
- Issue #35 closes with: item 1 already done (S24), item 2 decided (no change), item 3 implemented.
- New optional settings `AUTH_ACCOUNT_FAILED_LOGIN_LIMIT` and `AUTH_ACCOUNT_WINDOW_SECONDS` (validated `>= 1`); defaults are safe, no deployment change is required.
- The frontend already maps `429` to the "too many requests" message; its copy now says to wait a few minutes (not one), since the account throttle can last up to the window.
