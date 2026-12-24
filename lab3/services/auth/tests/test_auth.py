import time

import jwt

from app.security import hash_password, verify_password
from .conftest import register


def test_password_hash_roundtrip():
    h = hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct horse" not in h
    assert verify_password("correct horse", h)
    assert not verify_password("wrong", h)
    assert not verify_password("x", "garbage")
    assert hash_password("same") != hash_password("same")  # різна сіль


def test_register_login_me(client):
    h = register(client, "Alice@Example.com")
    me = client.get("/api/auth/me", headers=h).json()
    assert me["email"] == "alice@example.com" and me["role"] == "user"
    r = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "password123"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer" and r.json()["expires_in"] == 300


def test_duplicate_and_validation(client):
    register(client)
    assert client.post("/api/auth/register", json={"email": "user@example.com", "password": "password123"}).status_code == 409
    assert client.post("/api/auth/register", json={"email": "bad", "password": "password123"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"}).status_code == 422


def test_login_failures_do_not_reveal_user(client):
    register(client)
    wrong_pw = client.post("/api/auth/login", json={"email": "user@example.com", "password": "wrongpass1"})
    no_user = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrongpass1"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


def test_token_required_and_checked(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    forged = jwt.encode({"sub": "1", "exp": int(time.time()) + 60}, "other-secret-0123456789abcdef0123456789", algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    expired = jwt.encode({"sub": "1", "exp": int(time.time()) - 1}, "test-secret-0123456789abcdef0123456789", algorithm="HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_token_carries_role_for_other_services(client):
    h = register(client, "admin@example.com")
    payload = jwt.decode(h["Authorization"][7:], "test-secret-0123456789abcdef0123456789", algorithms=["HS256"])
    assert payload["role"] == "admin" and payload["sub"] == "1"


def test_admin_aggregates_data_from_tasks_service(client, fake_tasks):
    user = register(client)
    admin = register(client, "admin@example.com")
    assert client.get("/api/admin/stats", headers=user).status_code == 403
    assert client.get("/api/admin/stats").status_code == 401
    s = client.get("/api/admin/stats", headers=admin).json()
    assert s == {"users": 2, "tasks": 3, "by_status": {"todo": 2, "in_progress": 0, "done": 1}}
    users = client.get("/api/admin/users", headers=admin).json()
    assert [(u["email"], u["task_count"]) for u in users] == [("user@example.com", 3), ("admin@example.com", 0)]
    assert fake_tasks.calls == ["/internal/stats", "/internal/task-counts"]


def test_partial_failure_when_tasks_service_is_down(client, fake_tasks):
    admin = register(client, "admin@example.com")
    fake_tasks.down = True
    r = client.get("/api/admin/stats", headers=admin)
    assert r.status_code == 503 and r.json()["detail"] == "Tasks service unavailable"
    users = client.get("/api/admin/users", headers=admin).json()
    assert users[0]["task_count"] is None
    # вхід і профіль працюють — сервіс автентифікації не залежить від сервісу задач
    assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": "password123"}).status_code == 200


def test_health_and_docs(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["service"] == "auth" and h["architecture"] == "microservices"
    assert client.get("/docs/auth").status_code == 200
    assert client.get("/openapi/auth.json").json()["info"]["title"] == "CloudTasks — auth-service"
    assert client.get("/api/tasks").status_code == 404


def test_prometheus_metrics(client):
    client.get("/health")
    client.get("/api/auth/me")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/api/auth/me",service="auth",status="401"}' in body
    assert "http_request_duration_seconds_bucket" in body and 'route="/health"' not in body
