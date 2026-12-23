"""分布式短租约（Redis SET NX PX + Lua 续期/释放），与单进程本地租约实现分离。"""

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from redis import Redis

_RENEW_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('PEXPIRE', KEYS[1], ARGV[2])
else
    return 0
end
"""

_RELEASE_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
else
    return 0
end
"""


@dataclass
class Lease:
    key: str
    token: str
    ttl_ms: int


class RedisLeaseManager:
    """基于 Redis 的跨进程互斥短租约（支持自动过期，进程崩溃不残留死锁）。"""

    def __init__(self, redis_client: Redis):
        self._redis = redis_client

    def acquire(self, key: str, ttl_seconds: int = 60) -> Optional[Lease]:
        ttl_ms = int(ttl_seconds * 1000)
        token = uuid.uuid4().hex
        ok = self._redis.set(key, token, nx=True, px=ttl_ms)
        if ok:
            return Lease(key=key, token=token, ttl_ms=ttl_ms)
        return None

    def renew(self, lease: Lease) -> bool:
        result = self._redis.eval(_RENEW_LUA, 1, lease.key, lease.token, str(lease.ttl_ms))
        return bool(result)

    def release(self, lease: Lease) -> bool:
        result = self._redis.eval(_RELEASE_LUA, 1, lease.key, lease.token)
        return bool(result)


class InMemoryLeaseManager:
    """单进程/测试环境的 TTL 租约实现（语义与 RedisLeaseManager 一致）。"""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def acquire(self, key: str, ttl_seconds: int = 60) -> Optional[Lease]:
        now = time.monotonic()
        with self._lock:
            existing = self._entries.get(key)
            if existing and existing[1] > now:
                return None
            token = uuid.uuid4().hex
            self._entries[key] = (token, now + ttl_seconds)
            return Lease(key=key, token=token, ttl_ms=int(ttl_seconds * 1000))

    def renew(self, lease: Lease) -> bool:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(lease.key)
            if not entry or entry[0] != lease.token or entry[1] <= now:
                return False
            self._entries[lease.key] = (lease.token, now + lease.ttl_ms / 1000.0)
            return True

    def release(self, lease: Lease) -> bool:
        with self._lock:
            entry = self._entries.get(lease.key)
            if entry and entry[0] == lease.token:
                self._entries.pop(lease.key, None)
                return True
            return False
