"""Small in-memory sliding-window rate limiter.

Applied to the expensive endpoints (agent execution, uploads, simulations).
It is per-process; a multi-instance deployment would swap this for Redis.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimited


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                retry = max(0.0, window_seconds - (now - q[0]))
                raise RateLimited(
                    "Too many requests. Please slow down.", {"retry_after_seconds": round(retry, 1)}
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def rate_limit(request: Request) -> None:
    """FastAPI dependency."""
    client = request.client.host if request.client else "unknown"
    limiter.check(f"{client}:{request.url.path}", get_settings().rate_limit_per_minute)
