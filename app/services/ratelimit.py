"""Small in-memory sliding-window rate limiter.

Good enough for a single Render web service. For multi-instance deployments,
replace this with a shared store such as Redis.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, identifier: str) -> RateDecision:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.setdefault(identifier, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                reset = max(1, int(self.window_seconds - (now - bucket[0])))
                return RateDecision(False, self.limit, 0, reset)
            bucket.append(now)
            remaining = self.limit - len(bucket)
            reset = max(1, int(self.window_seconds - (now - bucket[0])))
            return RateDecision(True, self.limit, remaining, reset)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
