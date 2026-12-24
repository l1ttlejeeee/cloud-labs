"""Наскрізна перевірка запущеного стека (docker compose): події в реальному часі між репліками.

python scripts/e2e.py http://localhost:8090
Відкриває кілька WebSocket-з'єднань через балансувальник (вони потрапляють на різні репліки),
створює задачі через REST і вимірює, за скільки мілісекунд подія доходить до кожного клієнта."""
import asyncio
import json
import secrets
import statistics
import sys
import time
import urllib.request

import websockets

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8090"
WS = BASE.replace("http", "ws", 1)
PASSWORD = secrets.token_urlsafe(12)   # тестовий пароль


def call(path, body=None, token=None, method=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"))
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"null"), r.headers.get("X-Served-By")


async def next_event(ws, type_, timeout=5):
    end = time.monotonic() + timeout
    while True:
        msg = json.loads(await asyncio.wait_for(ws.recv(), max(0.01, end - time.monotonic())))
        if msg["type"] == type_:
            return msg


async def main():
    stamp = int(time.time())
    a = call("/api/auth/register", {"email": f"e2e-a-{stamp}@example.com", "name": "Тестер А", "password": PASSWORD})[0]["access_token"]
    b = call("/api/auth/register", {"email": f"e2e-b-{stamp}@example.com", "name": "Тестер Б", "password": PASSWORD})[0]["access_token"]
    board = call("/api/boards", {"name": "E2E"}, a)[0]
    call(f"/api/boards/{board['id']}/members", {"email": f"e2e-b-{stamp}@example.com"}, a)

    # З'єднання, доки не матимемо клієнтів на двох різних репліках.
    sockets = []
    for i in range(12):
        ws = await websockets.connect(f"{WS}/ws/boards/{board['id']}?token={(a, b)[i % 2]}")
        hello = json.loads(await ws.recv())
        sockets.append((ws, hello["data"]["instance"]))
        if len({inst for _, inst in sockets}) >= 2 and len(sockets) >= 4:
            break
    instances = sorted({inst for _, inst in sockets})
    print(f"WebSocket-клієнтів: {len(sockets)}, репліки: {', '.join(instances)}, брокер: {hello['data']['broker']}")
    assert len(instances) >= 2, "усі з'єднання потрапили на одну репліку"
    for ws, _ in sockets:            # пропускаємо події присутності
        while True:
            try:
                await asyncio.wait_for(ws.recv(), 0.3)
            except asyncio.TimeoutError:
                break

    latencies, cross = [], 0
    for n in range(20):
        t0 = time.perf_counter()
        task, served_by = await asyncio.to_thread(call, f"/api/boards/{board['id']}/tasks", {"title": f"Задача {n}"}, b)
        for ws, inst in sockets:
            ev = await next_event(ws, "task.created")
            assert ev["data"]["id"] == task["id"] and ev["via"] == served_by
            latencies.append((time.perf_counter() - t0) * 1000)
            cross += inst != served_by
    lat = sorted(latencies)
    print(f"подій доставлено: {len(lat)} (з них між різними репліками: {cross})")
    print(f"затримка від POST до отримання події: p50 {statistics.median(lat):.1f} мс, "
          f"p95 {lat[int(len(lat) * 0.95) - 1]:.1f} мс, max {lat[-1]:.1f} мс")
    assert cross > 0
    for ws, _ in sockets:
        await ws.close()
    print("OK")


asyncio.run(main())
