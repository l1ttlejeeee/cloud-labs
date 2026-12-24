import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app

from .conftest import REDIS_URL, board, hdr, make_settings, register


def recv_until(ws, type_):
    for _ in range(10):
        msg = ws.receive_json()
        if msg["type"] == type_:
            return msg
    raise AssertionError(f"no {type_}")


def test_websocket_requires_membership(client):
    alice, bob = register(client), register(client, "bob@example.com", "Борис")
    b = board(client, alice)
    for token in ("", "garbage", bob["token"]):
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/ws/boards/{b['id']}?token={token}") as ws:
                ws.receive_json()
        assert exc.value.code == 4403


def test_live_events_and_presence(client):
    alice, bob = register(client), register(client, "bob@example.com", "Борис")
    b = board(client, alice)
    client.post(f"/api/boards/{b['id']}/members", json={"email": "bob@example.com"}, headers=hdr(alice))
    bob_id = client.get("/api/auth/me", headers=hdr(bob)).json()["id"]
    with client.websocket_connect(f"/ws/boards/{b['id']}?token={alice['token']}") as ws:
        assert ws.receive_json()["type"] == "hello"
        assert len(recv_until(ws, "presence")["data"]["online"]) == 1
        with client.websocket_connect(f"/ws/boards/{b['id']}?token={bob['token']}") as ws_bob:
            ws_bob.receive_json()
            assert bob_id in recv_until(ws, "presence")["data"]["online"]
            # Борис створює задачу — Аліса отримує подію
            client.post(f"/api/boards/{b['id']}/tasks", json={"title": "Нова"}, headers=hdr(bob))
            ev = recv_until(ws, "task.created")
            assert ev["data"]["title"] == "Нова" and ev["actor"]["name"] == "Борис"
        assert recv_until(ws, "presence")["data"]["online"] == [client.get("/api/auth/me", headers=hdr(alice)).json()["id"]]


@pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL не задано")
def test_events_cross_replicas_via_redis(settings, tmp_path):
    """Дві репліки зі спільними БД і Redis: зміна через репліку B доходить до клієнта репліки A."""
    import redis
    redis.Redis.from_url(REDIS_URL).flushdb()
    a_settings = make_settings(tmp_path, REDIS_URL, "replica-a")
    b_settings = make_settings(tmp_path, REDIS_URL, "replica-b")
    with TestClient(create_app(a_settings)) as a, TestClient(create_app(b_settings)) as b:
        alice = register(a)
        brd = board(a, alice)
        with a.websocket_connect(f"/ws/boards/{brd['id']}?token={alice['token']}") as ws:
            assert ws.receive_json()["data"] == {"instance": "replica-a", "broker": "redis"}
            recv_until(ws, "presence")
            assert b.get("/health").json()["broker"] == "redis"
            b.post(f"/api/boards/{brd['id']}/tasks", json={"title": "З репліки B"}, headers=hdr(alice))
            ev = recv_until(ws, "task.created")
            assert ev["via"] == "replica-b" and ev["data"]["title"] == "З репліки B"
