"""In-memory sliding-window rate limiter.

LIMITATION: counters live in this process only. With several worker processes each has its own counters, so the
effective limit is multiplied; use a shared store (e.g. Redis) before scaling out. The login lockout does not have
this weakness because it is stored in the database.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from app.core.errors import AppError


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "Too many requests. Please slow down and try again shortly.", details={"retry_after_seconds": retry_after}
        )
        self.headers = {"Retry-After": str(retry_after)}


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._clock = clock

    def check(self, key: str, limit: int, window_seconds: float = 60.0) -> None:
        now = self._clock()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            if len(q) >= limit:
                raise RateLimited(max(1, int(q[0] + window_seconds - now) + 1))
            q.append(now)
            if len(self._hits) > 50_000:  # bound memory: drop idle keys
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= now - window_seconds]:
                    del self._hits[k]
