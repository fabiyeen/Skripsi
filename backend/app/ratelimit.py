"""Small in-memory rate limiter (per visitor IP).

Enough for one backend process, which is how this app runs (uvicorn, 1 worker). With
several workers or servers each keeps its own counts, so the limits get looser, not
broken. A shared store (Redis) would be the next step if that ever matters.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request

from .config import Settings, get_settings


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._calls = 0

    def hit(self, bucket: str, key: str, limit: int, window_s: float) -> float | None:
        """Count one request. Returns None if allowed, else seconds until the next one is."""
        t = time.monotonic()
        with self._lock:
            q = self._hits[(bucket, key)]
            while q and q[0] <= t - window_s:
                q.popleft()
            if len(q) >= limit:
                return max(1.0, q[0] + window_s - t)
            q.append(t)
            self._calls += 1
            if self._calls % 1000 == 0:
                self._cleanup(t)
            return None

    def _cleanup(self, t: float, max_window_s: float = 3600) -> None:
        for k in [k for k, q in self._hits.items() if not q or q[-1] <= t - max_window_s]:
            del self._hits[k]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request, s: Settings) -> str:
    """The visitor's IP. Behind a hosting proxy, the proxy appends the real IP to
    X-Forwarded-For; we take the entry that our own trusted proxies added (counting from
    the right), so a visitor cannot pick an IP by sending the header themselves."""
    if s.trusted_proxy_hops > 0:
        parts = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(parts) >= s.trusted_proxy_hops:
            return parts[-s.trusted_proxy_hops]
    return request.client.host if request.client else "unknown"


def check(request: Request, s: Settings, bucket: str, limit: int, window_s: float) -> None:
    if not s.rate_limit_enabled or limit <= 0:
        return
    wait = limiter.hit(bucket, client_ip(request, s), limit, window_s)
    if wait is not None:
        raise HTTPException(429, "Terlalu banyak permintaan. Coba lagi sebentar lagi.",
                            headers={"Retry-After": str(int(wait) + 1)})


def limit_order_create(request: Request, s: Settings = Depends(get_settings)) -> None:
    check(request, s, "order-create", s.orders_per_ip_per_10min, 600)


def limit_order_read(request: Request, s: Settings = Depends(get_settings)) -> None:
    check(request, s, "order-read", s.order_reads_per_ip_per_min, 60)


def limit_login(request: Request, s: Settings = Depends(get_settings)) -> None:
    check(request, s, "login", s.logins_per_ip_per_15min, 900)
