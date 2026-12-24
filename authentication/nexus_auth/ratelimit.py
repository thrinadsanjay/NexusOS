"""Sliding-window rate limiting with lockout, keyed by account, device or address."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window: float, lockout: float = 0.0, clock=time.monotonic) -> None:
        self.limit, self.window, self.lockout, self.clock = limit, window, lockout, clock
        self.events: dict[str, deque[float]] = defaultdict(deque)
        self.locked_until: dict[str, float] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Record an attempt; False when over the limit (or locked out)."""
        now = self.clock()
        with self.lock:
            if self.locked_until.get(key, 0) > now:
                return False
            q = self.events[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                if self.lockout:
                    self.locked_until[key] = now + self.lockout
                return False
            q.append(now)
            return True

    def reset(self, key: str) -> None:
        with self.lock:
            self.events.pop(key, None)
            self.locked_until.pop(key, None)

    def retry_after(self, key: str) -> float:
        with self.lock:
            return max(0.0, self.locked_until.get(key, 0) - self.clock())
