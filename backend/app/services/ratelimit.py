"""In-memory sliding-window rate limit for the login and enrollment paths (docs/api-contract.md › Rate limiting).

In the app rather than the proxy, so Compose (Caddy has no built-in limiter) and Kubernetes behave the same.
One backend replica, so in-process state is enough."""
import json
import math
import threading
import time
from collections import OrderedDict, deque
from ..config import settings
from . import stats

WINDOW = 60.0
MAX_KEYS = 10_000
REGISTER_PATHS = ("/register/profile", "/register/udid")


def route_of(path: str) -> str | None:
    """The limited route group of a path, or None for paths that are not limited."""
    if path.startswith("/auth/"):
        return "auth"
    if path in REGISTER_PATHS:
        return "register"
    return None


class SlidingWindow:
    """At most `limit` hits per key in any rolling WINDOW seconds. Thread-safe; memory bounded by MAX_KEYS keys
    of at most `limit` timestamps each."""

    def __init__(self, max_keys: int = MAX_KEYS, clock=time.monotonic):
        self._hits: OrderedDict[str, deque] = OrderedDict()  # least recently seen first
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._clock = clock

    def hit(self, key: str, limit: int) -> float:
        """Count a request. Returns 0 when it is allowed, else the seconds until one is (the request is not counted)."""
        now = self._clock()
        cutoff = now - WINDOW
        with self._lock:
            self._expire(cutoff)
            q = self._hits.get(key)
            if q is None:
                q = self._hits[key] = deque()
            else:
                self._hits.move_to_end(key)
            while q and q[0] <= cutoff:
                q.popleft()
            while len(q) > limit:  # the limit was lowered since these were counted
                q.popleft()
            if len(q) >= limit:
                return max(q[0] - cutoff, 0.001)
            q.append(now)
            while len(self._hits) > self._max_keys:
                self._hits.popitem(last=False)
            return 0.0

    def _expire(self, cutoff: float):
        # Keys are ordered by last hit, so the stale ones are at the front.
        while self._hits:
            key, q = next(iter(self._hits.items()))
            if q and q[-1] > cutoff:
                break
            del self._hits[key]

    def __len__(self):
        return len(self._hits)


def client_ip(scope) -> str:
    """The rightmost X-Forwarded-For entry (added by the proxy in front of the backend, so not spoofable), else the
    TCP peer. Not request.client: uvicorn with --forwarded-allow-ips=* sets that to the leftmost entry, which a
    client can choose when a proxy appends to the header."""
    last = None
    for name, value in scope.get("headers") or ():
        if name == b"x-forwarded-for":
            last = value
    if last is not None:
        ip = last.decode("latin1").rsplit(",", 1)[-1].strip()
        if ip:
            return ip
    client = scope.get("client")
    return client[0] if client else "unknown"


class RateLimitMiddleware:
    """Pure ASGI middleware (no response buffering), 429 + Retry-After beyond RATE_LIMIT_PER_MINUTE."""

    def __init__(self, app, limiter: SlidingWindow | None = None):
        self.app = app
        self.limiter = limiter or SlidingWindow()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            limit = settings.rate_limit_per_minute
            route = route_of(scope.get("path", "")) if limit > 0 else None
            if route:
                wait = self.limiter.hit(client_ip(scope), limit)
                if wait:
                    stats.inc_rate_limited(route)
                    body = json.dumps({"detail": "too many requests"}).encode()
                    await send({"type": "http.response.start", "status": 429, "headers": [
                        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                        (b"retry-after", str(max(1, math.ceil(wait))).encode()), (b"cache-control", b"no-store")]})
                    await send({"type": "http.response.body", "body": body})
                    return
        await self.app(scope, receive, send)
