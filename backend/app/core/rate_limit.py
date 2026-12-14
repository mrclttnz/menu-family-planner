"""In-memory sliding-window rate limiting for authentication endpoints (SEC-F02, #35).

State is per process: the production image runs a single uvicorn worker. If the
app is ever scaled to several workers/replicas, move the store to a shared backend.
"""
import hashlib
import ipaddress
import math
import threading
import time
from collections import OrderedDict, deque
from typing import Deque, List, Mapping, Optional

from fastapi import HTTPException, Request, status

from app.core.config import settings

WINDOW_SECONDS = 60
_MAX_TRACKED_KEYS = 10_000


class SlidingWindowLimiter:
    def __init__(self, window_seconds: int = WINDOW_SECONDS, max_keys: int = _MAX_TRACKED_KEYS) -> None:
        self.window = window_seconds
        self.max_keys = max_keys
        # Ordered by last hit (oldest first) so the size cap can evict in O(1).
        self._hits: "OrderedDict[str, Deque[float]]" = OrderedDict()
        self._lock = threading.Lock()

    def _now(self) -> float:
        return time.monotonic()

    def hit(self, key: str, limit: int) -> Optional[int]:
        """Register one attempt. Returns None if allowed, else seconds until retry."""
        now = self._now()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                q = self._hits[key] = deque()
                # Hard cap: evict the least recently used key (O(1)); expired keys age out first.
                while len(self._hits) > self.max_keys:
                    self._hits.popitem(last=False)
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= limit:
                return max(1, math.ceil(self.window - (now - q[0])))
            q.append(now)
            self._hits.move_to_end(key)
            return None

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


auth_limiter = SlidingWindowLimiter()

# Failed logins per account (#35). Keys are digests of the normalized email (fixed size, no raw
# emails kept in memory). The larger cap makes evicting a victim's counter by spraying random
# emails expensive: it needs more than this many distinct failed logins inside the window,
# each one still subject to the per-IP limit (residual risk accepted in ADR-0002).
_MAX_TRACKED_ACCOUNTS = 50_000
# The window is read once at startup (environment configuration); tests patch `account_limiter.window`.
account_limiter = SlidingWindowLimiter(window_seconds=settings.AUTH_ACCOUNT_WINDOW_SECONDS,
                                       max_keys=_MAX_TRACKED_ACCOUNTS)


def account_key(email: str) -> str:
    """Same normalization as the login lookup; unknown emails get a bucket too (no enumeration oracle)."""
    return hashlib.sha256(email.lower().strip().encode("utf-8")).hexdigest()


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many requests. Please try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def reserve_account_login_attempt(email: str) -> None:
    """Count one login attempt for this account, or raise 429 if it is over the limit.

    Check and record happen atomically under the limiter lock *before* the bcrypt verification,
    so concurrent attempts cannot all pass the check (exact cap). A blocked attempt is not recorded.
    A successful login then clears the bucket, so in effect only failed attempts accumulate.
    """
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    retry_after = account_limiter.hit(account_key(email), settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT)
    if retry_after is not None:
        raise _too_many(retry_after)


def clear_failed_logins(email: str) -> None:
    account_limiter.clear(account_key(email))


# Superadmin login (SEC-F37). A small limiter of its own, so household traffic (50,000 keys) can never evict an
# admin counter. Two buckets per attempt: the pair (account, client IP), capped like a household account, so
# someone who only knows the admin email can lock out their own IP and nobody else's; and the account alone with
# a cap ADMIN_GLOBAL_FACTOR times higher, which bounds a guessing run spread over many IPs.
ADMIN_GLOBAL_FACTOR = 5
admin_account_limiter = SlidingWindowLimiter(window_seconds=settings.AUTH_ACCOUNT_WINDOW_SECONDS, max_keys=2_000)


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    return resolve_client_ip(peer, request.headers, settings.TRUSTED_PROXY_IPS)


def reserve_admin_login_attempt(email: str, ip: str) -> None:
    """Counts one admin login attempt (before any lookup, unknown emails too) or raises 429."""
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    account = account_key(email)
    limit = settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT
    retry_after = admin_account_limiter.hit(f"{account}:{limiter_key(ip)}", limit)
    if retry_after is None:
        retry_after = admin_account_limiter.hit(account, limit * ADMIN_GLOBAL_FACTOR)
    if retry_after is not None:
        raise _too_many(retry_after)


def clear_admin_failed_logins(email: str, ip: str) -> None:
    account = account_key(email)
    admin_account_limiter.clear(f"{account}:{limiter_key(ip)}")
    admin_account_limiter.clear(account)


def _parse_networks(raw: str) -> List[ipaddress._BaseNetwork]:
    nets = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue  # ignore malformed entries: fail closed (untrusted)
    return nets


def _valid_ip(value: str) -> Optional[ipaddress._BaseAddress]:
    """Parse an IP; IPv4-mapped IPv6 (::ffff:a.b.c.d) is normalized to plain IPv4."""
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def limiter_key(ip: str) -> str:
    """Bucket key: IPv6 clients are grouped per /64 (one subscriber owns a whole /64)."""
    parsed = _valid_ip(ip)
    if isinstance(parsed, ipaddress.IPv6Address):
        return str(ipaddress.ip_network(f"{parsed}/64", strict=False))
    return str(parsed) if parsed is not None else ip


def resolve_client_ip(peer: str, headers: Mapping[str, str], trusted_proxies: str) -> str:
    """Real client IP. Forwarded headers are honored ONLY if the direct peer is a trusted proxy."""
    nets = _parse_networks(trusted_proxies)
    peer_ip = _valid_ip(peer)
    is_trusted = lambda ip: any(ip in n for n in nets)  # noqa: E731
    if peer_ip is None:
        return peer
    if not is_trusted(peer_ip):
        return str(peer_ip)

    headers = {k.lower(): v for k, v in headers.items()}
    cf = headers.get("cf-connecting-ip")
    if cf and (ip := _valid_ip(cf)) is not None:
        return str(ip)

    xff = headers.get("x-forwarded-for")
    if xff:
        # Walk right-to-left, skipping our own trusted proxies; first other hop is the client.
        for hop in reversed([h for h in xff.split(",") if h.strip()]):
            ip = _valid_ip(hop)
            if ip is None:
                break
            if not is_trusted(ip):
                return str(ip)
    return str(peer_ip)


def _enforce(scope: str, request: Request, limit: Optional[int] = None) -> None:
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    # No peer info (should not happen over TCP): all such requests share one bucket.
    ip = client_ip(request)
    retry_after = auth_limiter.hit(f"{scope}:{limiter_key(ip)}", limit or settings.AUTH_RATE_LIMIT_PER_MINUTE)
    if retry_after is not None:
        raise _too_many(retry_after)


def rate_limit_login(request: Request) -> None:
    _enforce("login", request)


def rate_limit_register(request: Request) -> None:
    _enforce("register", request)


# Statistics routes (SEC-F40): each request runs grouped queries over whole tables; a 30 minute token must not be
# able to keep the database busy. The SPA makes two calls per page view.
ADMIN_API_LIMIT_PER_MINUTE = 60


def rate_limit_admin_api(request: Request) -> None:
    _enforce("admin-api", request, ADMIN_API_LIMIT_PER_MINUTE)


def rate_limit_admin_login(request: Request) -> None:
    """Superadmin login (S78): its own per-IP bucket, same limit as the household login."""
    _enforce("admin-login", request)


# Creating a user or setting a temporary password costs one bcrypt at production cost (SEC-F27): bounded per client IP,
# with room for an owner who sets up a family in one go.
USER_ADMIN_LIMIT_PER_MINUTE = 30


def rate_limit_user_admin(request: Request) -> None:
    _enforce("user-admin", request, USER_ADMIN_LIMIT_PER_MINUTE)
