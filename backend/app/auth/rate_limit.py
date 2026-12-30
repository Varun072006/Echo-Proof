"""Thread-safe sliding-window login rate limiter.

Honesty note: this limiter is in-process for single-replica Phase 0/local deployments.
Multi-replica production deployments should add proxy or PostgreSQL-backed limiting (Phase 5).
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self._window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def is_limited(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._events.get(key)
            if not bucket:
                return False
            self._prune(bucket, now)
            return len(bucket) >= self._max_attempts

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            self._prune(bucket, now)
            bucket.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear_all(self) -> None:
        with self._lock:
            self._events.clear()
