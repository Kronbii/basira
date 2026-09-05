"""In-process token-bucket rate limiting.

Sized for a single-process deployment (the v1 on-prem/one-container story). Buckets live
in memory, so a multi-worker deployment limits per worker — good enough to stop a token
being brute-forced or a public link being scraped, and replaceable by Redis later without
touching call sites.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class TokenBucketLimiter:
    """Per-key token bucket: `capacity` burst, refilled at `refill_per_second`."""

    capacity: float
    refill_per_second: float
    _buckets: dict[str, tuple[float, float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, key: str, *, cost: float = 1.0) -> bool:
        """Consume `cost` tokens for `key`. False when the bucket is empty."""
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
            if tokens < cost:
                self._buckets[key] = (tokens, now)
                return False
            self._buckets[key] = (tokens - cost, now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


# Public share links are unauthenticated: allow a small burst (a patient opening the PDF
# a few times, a WhatsApp preview fetch) then throttle hard per source IP.
PUBLIC_REPORT_LIMITER = TokenBucketLimiter(capacity=20, refill_per_second=0.2)

_ALL: tuple[TokenBucketLimiter, ...] = (PUBLIC_REPORT_LIMITER,)


def reset_all() -> None:
    """Clear every limiter — used by tests to keep cases independent."""
    for limiter in _ALL:
        limiter.reset()
