"""Per-account login throttling (#35, ADR-0002)."""
import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.rate_limit import SlidingWindowLimiter, account_limiter

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
EMAIL = "rossi@example.com"
PASSWORD = "Password123!"
LIMIT = 3


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_PER_MINUTE", 1000)  # isolate from the per-IP limit
    monkeypatch.setattr(settings, "AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", LIMIT)
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "")


@pytest.fixture
def household(client):
    res = client.post(REGISTER, json={"name": "Famiglia Rossi", "email": EMAIL, "password": PASSWORD})
    assert res.status_code == 201


def _login(client, email=EMAIL, password="WrongPassword1!"):
    return client.post(LOGIN, json={"email": email, "password": password})


def _fail(client, n, email=EMAIL):
    for _ in range(n):
        assert _login(client, email).status_code == 401


def test_account_throttled_after_failed_logins_even_with_right_password(client, household):
    _fail(client, LIMIT)
    res = _login(client, password=PASSWORD)
    assert res.status_code == 429
    assert 1 <= int(res.headers["Retry-After"]) <= settings.AUTH_ACCOUNT_WINDOW_SECONDS
    assert res.json()["detail"] == "Too many requests. Please try again later."


def test_below_the_limit_the_right_password_still_works(client, household):
    _fail(client, LIMIT - 1)
    assert _login(client, password=PASSWORD).status_code == 200


def test_unknown_email_is_throttled_the_same_way(client, household, monkeypatch):
    """No enumeration oracle: known and unknown emails get identical 401s and 429s."""
    monkeypatch.setattr(account_limiter, "_now", lambda: 1000.0)
    ghost = "ghost@example.com"
    _fail(client, LIMIT, email=ghost)
    _fail(client, LIMIT)
    known, unknown = _login(client), _login(client, email=ghost)
    assert known.status_code == unknown.status_code == 429
    assert known.json() == unknown.json()
    assert known.headers["Retry-After"] == unknown.headers["Retry-After"]


def test_other_accounts_are_not_affected(client, household):
    client.post(REGISTER, json={"name": "Famiglia Bianchi", "email": "bianchi@example.com", "password": PASSWORD})
    _fail(client, LIMIT)
    assert _login(client, email="bianchi@example.com", password=PASSWORD).status_code == 200


def test_email_case_and_spaces_share_one_bucket(client, household):
    _fail(client, 1, email="ROSSI@example.com")
    _fail(client, 1, email="Rossi@Example.COM")
    _fail(client, 1)
    assert _login(client, password=PASSWORD).status_code == 429


def test_successful_login_clears_the_counter(client, household):
    _fail(client, LIMIT - 1)
    assert _login(client, password=PASSWORD).status_code == 200
    _fail(client, LIMIT - 1)
    assert _login(client, password=PASSWORD).status_code == 200


def test_throttle_lifts_when_the_window_slides(client, household, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(account_limiter, "_now", lambda: now[0])
    _fail(client, LIMIT)
    assert _login(client, password=PASSWORD).status_code == 429
    now[0] += account_limiter.window - 1
    assert _login(client, password=PASSWORD).status_code == 429
    now[0] += 1
    assert _login(client, password=PASSWORD).status_code == 200


def test_throttled_attempts_skip_bcrypt_and_are_not_recorded(client, household, monkeypatch):
    """A blocked attempt costs no hash and does not extend the block (no self-extending lockout)."""
    from app.routers import auth as auth_router
    now = [1000.0]
    monkeypatch.setattr(account_limiter, "_now", lambda: now[0])
    _fail(client, LIMIT)
    calls = []
    real = auth_router.verify_password
    monkeypatch.setattr(auth_router, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    for _ in range(5):
        now[0] += 10
        assert _login(client).status_code == 429
    assert calls == []
    # The oldest failure leaves the window: the blocked tries did not count, so login works again.
    now[0] = 1000.0 + account_limiter.window
    assert _login(client, password=PASSWORD).status_code == 200
    assert len(calls) == 1


def test_disabled_rate_limiting_disables_the_account_throttle(client, household, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", False)
    _fail(client, LIMIT + 2)
    assert _login(client, password=PASSWORD).status_code == 200


def test_register_is_not_counted(client, household):
    """Only failed logins count: the 409 for an existing email does not throttle its login."""
    for _ in range(LIMIT + 1):
        res = client.post(REGISTER, json={"name": "Altra", "email": EMAIL, "password": PASSWORD})
        assert res.status_code == 409
    assert _login(client, password=PASSWORD).status_code == 200


def test_limiter_blocked_hit_is_not_recorded_and_cap_holds():
    now = [0.0]
    lim = SlidingWindowLimiter(window_seconds=60, max_keys=5)
    lim._now = lambda: now[0]
    assert lim.hit("a", 1) is None
    for _ in range(3):
        now[0] += 10
        assert lim.hit("a", 1) is not None
    assert len(lim._hits["a"]) == 1  # blocked hits did not extend the block
    now[0] = 60.0
    assert lim.hit("a", 1) is None  # window slid from the first (only recorded) hit
    lim.clear("a")
    assert "a" not in lim._hits
    for i in range(20):
        lim.hit(f"k{i}", 1)
    assert len(lim._hits) <= 5


def test_concurrent_attempts_cannot_exceed_the_cap():
    """Check and record are one atomic step before bcrypt: parallel guesses get at most LIMIT tries.

    Unit level (no DB): many threads released together race on the same account.
    """
    import threading

    from fastapi import HTTPException

    from app.core.rate_limit import reserve_account_login_attempt
    start, allowed, blocked = threading.Barrier(16), [], []

    def attempt():
        start.wait()
        try:
            reserve_account_login_attempt(EMAIL)
            allowed.append(1)
        except HTTPException as exc:
            assert exc.status_code == 429
            blocked.append(1)

    threads = [threading.Thread(target=attempt) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(allowed) == LIMIT and len(blocked) == 16 - LIMIT


@pytest.mark.parametrize("field", ["AUTH_ACCOUNT_FAILED_LOGIN_LIMIT", "AUTH_ACCOUNT_WINDOW_SECONDS"])
def test_account_settings_must_be_positive(field):
    with pytest.raises(ValidationError, match=field):
        Settings(**{field: 0})
