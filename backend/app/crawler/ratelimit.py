"""Per-domain request spacing shared by all crawl workers (Redis), so parallel jobs on the same
site still respect the configured delay."""

import time
from typing import Protocol

import redis

# Atomically reserve the next slot for a domain; returns how long the caller must wait (ms).
_RESERVE = """
local now = tonumber(ARGV[1])
local interval = tonumber(ARGV[2])
local next_at = tonumber(redis.call('GET', KEYS[1]) or '0')
local start = math.max(now, next_at)
redis.call('SET', KEYS[1], start + interval, 'PX', interval + 60000)
return start - now
"""


class DomainRateLimiter(Protocol):
    def wait(self, domain: str, interval_seconds: float) -> float: ...


class RedisDomainRateLimiter:
    def __init__(self, client: redis.Redis) -> None:
        self._client = client
        self._script = client.register_script(_RESERVE)

    def wait(self, domain: str, interval_seconds: float) -> float:
        now_ms = int(time.time() * 1000)
        wait_ms = int(self._script(keys=[f"crawl:next:{domain}"], args=[now_ms, int(interval_seconds * 1000)]))
        if wait_ms > 0:
            time.sleep(wait_ms / 1000)
        return wait_ms / 1000


class LocalDomainRateLimiter:
    """In-process version, used in tests."""

    def __init__(self) -> None:
        self._next: dict[str, float] = {}

    def wait(self, domain: str, interval_seconds: float) -> float:
        now = time.monotonic()
        start = max(now, self._next.get(domain, 0.0))
        self._next[domain] = start + interval_seconds
        if start > now:
            time.sleep(start - now)
        return start - now
