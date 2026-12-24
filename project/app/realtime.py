"""Події в реальному часі: WebSocket-з'єднання цієї репліки, брокер подій між репліками
(Redis pub/sub або пам'ять процесу) і присутність користувачів на дошках."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict

import redis
import redis.asyncio as aioredis
from fastapi import WebSocket

log = logging.getLogger("teams.realtime")
PRESENCE_TTL = 60          # с: з'єднання без активності довше — вважається відключеним
CHANNEL = "teams:board:"


class Hub:
    """WebSocket-з'єднання, відкриті на цій репліці, згруповані за дошками."""

    def __init__(self) -> None:
        self.rooms: dict[int, set[WebSocket]] = defaultdict(set)

    def add(self, board_id: int, ws: WebSocket) -> None:
        self.rooms[board_id].add(ws)

    def remove(self, board_id: int, ws: WebSocket) -> None:
        self.rooms[board_id].discard(ws)
        if not self.rooms[board_id]:
            self.rooms.pop(board_id, None)

    def connections(self) -> int:
        return sum(len(r) for r in self.rooms.values())

    async def deliver(self, board_id: int, message: str) -> None:
        for ws in list(self.rooms.get(board_id, ())):
            try:
                await ws.send_text(message)
            except Exception:  # noqa: BLE001  клієнт уже відключився
                self.remove(board_id, ws)


class MemoryBroker:
    """Брокер в одному процесі: для локального запуску й тестів (одна репліка)."""
    kind = "memory"

    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.loop: asyncio.AbstractEventLoop | None = None
        self.presence: dict[int, dict[str, float]] = defaultdict(dict)

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()

    async def stop(self) -> None:
        pass

    def publish(self, board_id: int, event: dict) -> None:
        """Можна викликати з будь-якого потоку (синхронні ендпоінти FastAPI працюють у пулі потоків)."""
        message = json.dumps(event, default=str)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self.hub.deliver(board_id, message)))

    async def touch(self, board_id: int, conn: str) -> None:
        self.presence[board_id][conn] = time.time()

    async def leave(self, board_id: int, conn: str) -> None:
        self.presence[board_id].pop(conn, None)

    async def online(self, board_id: int) -> list[int]:
        now = time.time()
        live = {c: t for c, t in self.presence[board_id].items() if now - t < PRESENCE_TTL}
        self.presence[board_id] = live
        return sorted({int(c.split(":")[0]) for c in live})

    def ping(self) -> str:
        return "memory"


class RedisBroker(MemoryBroker):
    """Redis pub/sub: подія, опублікована будь-якою реплікою, доходить до клієнтів усіх реплік."""
    kind = "redis"

    def __init__(self, hub: Hub, url: str) -> None:
        super().__init__(hub)
        self.pub = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
        self.aio = aioredis.from_url(url, socket_connect_timeout=2)
        self.task: asyncio.Task | None = None

    async def start(self) -> None:
        await super().start()
        self.task = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
        await self.aio.aclose()
        self.pub.close()

    async def _listen(self) -> None:
        while True:  # перепідключення, якщо Redis тимчасово недоступний
            try:
                pubsub = self.aio.pubsub()
                await pubsub.psubscribe(CHANNEL + "*")
                async for msg in pubsub.listen():
                    if msg["type"] == "pmessage":
                        board_id = int(msg["channel"].decode().rsplit(":", 1)[1])
                        await self.hub.deliver(board_id, msg["data"].decode())
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("redis subscription lost: %s; reconnecting", exc)
                await asyncio.sleep(1)

    def publish(self, board_id: int, event: dict) -> None:
        try:
            self.pub.publish(CHANNEL + str(board_id), json.dumps(event, default=str))
        except redis.RedisError as exc:
            # Redis недоступний — подія дійде хоча б до клієнтів цієї репліки.
            log.warning("redis publish failed: %s; delivering locally", exc)
            super().publish(board_id, event)

    async def touch(self, board_id: int, conn: str) -> None:
        try:
            key = f"teams:presence:{board_id}"
            await self.aio.zadd(key, {conn: time.time()})
            await self.aio.expire(key, PRESENCE_TTL * 2)
        except redis.RedisError:
            await super().touch(board_id, conn)

    async def leave(self, board_id: int, conn: str) -> None:
        try:
            await self.aio.zrem(f"teams:presence:{board_id}", conn)
        except redis.RedisError:
            await super().leave(board_id, conn)

    async def online(self, board_id: int) -> list[int]:
        key = f"teams:presence:{board_id}"
        try:
            await self.aio.zremrangebyscore(key, 0, time.time() - PRESENCE_TTL)
            conns = await self.aio.zrange(key, 0, -1)
            return sorted({int(c.decode().split(":")[0]) for c in conns})
        except redis.RedisError:
            return await super().online(board_id)

    def ping(self) -> str:
        try:
            self.pub.ping()
            return "redis"
        except redis.RedisError:
            return "unavailable"


def make_broker(hub: Hub, url: str | None) -> MemoryBroker:
    return RedisBroker(hub, url) if url else MemoryBroker(hub)
