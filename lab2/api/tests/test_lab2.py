"""Тести можливостей ЛР 2: Redis (захист від підбору пароля, кеш), схема БД, стійкість."""
import time

from app.config import Settings
from app.db import make_engine
from app.kv import MemoryKV, RedisKV
from app.migrate import create_schema

from .conftest import register


def login(client, password, email="user@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_login_throttling(client):
    register(client)
    for _ in range(3):  # login_max_failures=3 у тестових налаштуваннях
        assert login(client, "wrongpass1").status_code == 401
    r = login(client, "password123")  # навіть правильний пароль — після ліміту
    assert r.status_code == 429 and int(r.headers["Retry-After"]) == 900
    # Інший обліковий запис не заблоковано.
    register(client, "other@example.com")
    assert login(client, "password123", "other@example.com").status_code == 200


def test_successful_login_resets_counter(client):
    register(client)
    for _ in range(2):
        login(client, "wrongpass1")
    assert login(client, "password123").status_code == 200
    for _ in range(2):
        assert login(client, "wrongpass1").status_code == 401  # лічильник почався з нуля
    assert login(client, "password123").status_code == 200


def test_stats_cache_and_invalidation(client):
    admin = register(client, "admin@example.com")
    r1 = client.get("/api/admin/stats", headers=admin)
    r2 = client.get("/api/admin/stats", headers=admin)
    assert r1.headers["X-Cache"] == "MISS" and r2.headers["X-Cache"] == "HIT"
    assert r1.json() == r2.json() and r1.json()["tasks"] == 0
    tid = client.post("/api/tasks", json={"title": "a"}, headers=admin).json()["id"]
    r3 = client.get("/api/admin/stats", headers=admin)
    assert r3.headers["X-Cache"] == "MISS" and r3.json()["tasks"] == 1  # кеш скинуто
    client.patch(f"/api/tasks/{tid}", json={"status": "done"}, headers=admin)
    assert client.get("/api/admin/stats", headers=admin).json()["by_status"]["done"] == 1
    client.delete(f"/api/tasks/{tid}", headers=admin)
    assert client.get("/api/admin/stats", headers=admin).json()["tasks"] == 0
    register(client)
    assert client.get("/api/admin/stats", headers=admin).json()["users"] == 2


def test_memory_kv_ttl():
    kv = MemoryKV()
    kv.set("a", "1", ttl=1)
    assert kv.get("a") == "1"
    assert kv.incr("n", ttl=1) == 1 and kv.incr("n", ttl=1) == 2
    time.sleep(1.05)
    assert kv.get("a") is None and kv.incr("n", ttl=1) == 1


def test_redis_unavailable_degrades_gracefully():
    kv = RedisKV("redis://127.0.0.1:1/0")  # нікого не слухає
    assert kv.ping() is False and kv.get("x") is None and kv.incr("x", 10) == 0
    kv.set("x", "1", 10)
    kv.delete("x")  # не кидає винятків


def test_api_works_when_redis_is_down(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app
    s = Settings(database_url=f"sqlite:///{tmp_path / 'x.db'}", redis_url="redis://127.0.0.1:1/0",
                 jwt_secret="test-secret-0123456789abcdef0123456789")
    with TestClient(create_app(s)) as c:
        h = c.get("/health").json()
        assert h["status"] == "ok" and h["cache"] == "unavailable"
        assert register(c)  # реєстрація і вхід працюють без Redis
        assert login(c, "password123").status_code == 200


def test_create_schema_is_idempotent(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 's.db'}")
    create_schema(engine)
    create_schema(engine)  # повторний запуск контейнера migrate не падає
    engine.dispose()
