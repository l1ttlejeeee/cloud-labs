"""Сховище «ключ — значення»: Redis у контейнері або в Render Key Value,
пам'ять процесу — коли REDIS_URL не задано (локальний запуск, тести).

Redis спільний для всіх реплік API: лічильник невдалих входів і кеш статистики
однакові, на яку б репліку не потрапив запит. Збій Redis не зупиняє API —
операції повертають «немає даних», а /health показує cache=unavailable."""
from __future__ import annotations

import logging
import threading
import time
from typing import Protocol

import redis

log = logging.getLogger("cloudtasks")


class KV(Protocol):
    backend: str

    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str, ttl: int) -> None: ...
    def incr(self, key: str, ttl: int) -> int: ...
    def delete(self, key: str) -> None: ...
    def ping(self) -> bool: ...


class MemoryKV:
    backend = "memory"

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def _alive(self, key: str) -> tuple[str, float] | None:
        item = self._data.get(key)
        if item and item[1] < time.monotonic():
            del self._data[key]
            return None
        return item

    def get(self, key: str) -> str | None:
        with self._lock:
            item = self._alive(key)
            return item[0] if item else None

    def set(self, key: str, value: str, ttl: int) -> None:
        with self._lock:
            self._data[key] = (value, time.monotonic() + ttl)

    def incr(self, key: str, ttl: int) -> int:
        with self._lock:
            item = self._alive(key)
            n = int(item[0]) + 1 if item else 1
            # Строк блокування відраховується від першої невдалої спроби.
            self._data[key] = (str(n), item[1] if item else time.monotonic() + ttl)
            return n

    def delete(self, key: str) -> None:
        with self._lock:
            self._data.pop(key, None)

    def ping(self) -> bool:
        return True


class RedisKV:
    backend = "redis"

    def __init__(self, url: str) -> None:
        self._r = redis.Redis.from_url(url, decode_responses=True,
                                       socket_timeout=1, socket_connect_timeout=1)

    def _safe(self, fn, default=None):
        try:
            return fn()
        except redis.RedisError as e:
            log.warning("redis unavailable: %s", e)
            return default

    def get(self, key: str) -> str | None:
        return self._safe(lambda: self._r.get(key))

    def set(self, key: str, value: str, ttl: int) -> None:
        self._safe(lambda: self._r.set(key, value, ex=ttl))

    def incr(self, key: str, ttl: int) -> int:
        def op() -> int:
            pipe = self._r.pipeline()
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)  # TTL лише для першої спроби
            return int(pipe.execute()[0])
        return self._safe(op, default=0)

    def delete(self, key: str) -> None:
        self._safe(lambda: self._r.delete(key))

    def ping(self) -> bool:
        return bool(self._safe(self._r.ping, default=False))


def make_kv(url: str | None) -> KV:
    return RedisKV(url) if url else MemoryKV()
