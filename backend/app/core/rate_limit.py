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

    def retry_after(self, key: str, limit: int) -> Optional[int]:
        """Check only (records nothing). Returns None if below the limit, else seconds until retry."""
        now = self._now()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                return None
            while q and now - q[0] >= self.window:
                q.popleft()
            if not q:
                del self._hits[key]
                return None
            if len(q) >= limit:
                return max(1, math.ceil(self.window - (now - q[0])))
            return None

    def record(self, key: str) -> None:
        """Record one event (e.g. a failed login) without checking the limit."""
        now = self._now()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                q = self._hits[key] = deque()
                while len(self._hits) > self.max_keys:
                    self._hits.popitem(last=False)
            while q and now - q[0] >= self.window:
                q.popleft()
            q.append(now)
            self._hits.move_to_end(key)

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


def check_account_login_allowed(email: str) -> None:
    """Raise 429 if this account has too many recent failed logins. Records nothing."""
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    retry_after = account_limiter.retry_after(account_key(email), settings.AUTH_ACCOUNT_FAILED_LOGIN_LIMIT)
    if retry_after is not None:
        raise _too_many(retry_after)


def record_failed_login(email: str) -> None:
    if settings.AUTH_RATE_LIMIT_ENABLED:
        account_limiter.record(account_key(email))


def clear_failed_logins(email: str) -> None:
    account_limiter.clear(account_key(email))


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


def _enforce(scope: str, request: Request) -> None:
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return
    # No peer info (should not happen over TCP): all such requests share one bucket.
    peer = request.client.host if request.client else "unknown"
    ip = resolve_client_ip(peer, request.headers, settings.TRUSTED_PROXY_IPS)
    retry_after = auth_limiter.hit(f"{scope}:{limiter_key(ip)}", settings.AUTH_RATE_LIMIT_PER_MINUTE)
    if retry_after is not None:
        raise _too_many(retry_after)


def rate_limit_login(request: Request) -> None:
    _enforce("login", request)


def rate_limit_register(request: Request) -> None:
    _enforce("register", request)
