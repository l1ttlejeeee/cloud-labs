from .conftest import INTERNAL, token


def test_crud(client):
    h = token(1)
    r = client.post("/api/tasks", json={"title": "  Звіт ЛР1  ", "priority": "high", "due_date": "2026-12-20"}, headers=h)
    assert r.status_code == 201
    t = r.json()
    assert t["title"] == "Звіт ЛР1" and t["status"] == "todo" and t["due_date"] == "2026-12-20"
    tid = t["id"]
    assert client.get(f"/api/tasks/{tid}", headers=h).json()["priority"] == "high"
    r = client.patch(f"/api/tasks/{tid}", json={"status": "done", "description": "готово"}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "done" and r.json()["title"] == "Звіт ЛР1"
    assert client.patch(f"/api/tasks/{tid}", json={"due_date": None}, headers=h).json()["due_date"] is None
    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 204
    assert client.get(f"/api/tasks/{tid}", headers=h).status_code == 404


def test_validation(client):
    h = token(1)
    assert client.post("/api/tasks", json={"title": "   "}, headers=h).status_code == 422
    assert client.post("/api/tasks", json={"title": "x" * 201}, headers=h).status_code == 422
    assert client.post("/api/tasks", json={"title": "a", "status": "nope"}, headers=h).status_code == 422
    tid = client.post("/api/tasks", json={"title": "a"}, headers=h).json()["id"]
    assert client.patch(f"/api/tasks/{tid}", json={"title": None}, headers=h).status_code == 422
    assert client.patch(f"/api/tasks/{tid}", json={"title": "  "}, headers=h).status_code == 422


def test_isolation_between_users(client):
    alice, bob = token(1), token(2)
    tid = client.post("/api/tasks", json={"title": "secret"}, headers=alice).json()["id"]
    assert client.get("/api/tasks", headers=bob).json()["total"] == 0
    for method in ("get", "patch", "delete"):
        kw = {"json": {"status": "done"}} if method == "patch" else {}
        assert getattr(client, method)(f"/api/tasks/{tid}", headers=bob, **kw).status_code == 404
    assert client.get(f"/api/tasks/{tid}", headers=alice).json()["status"] == "todo"


def test_filter_search_pagination(client):
    h = token(1)
    for i in range(25):
        client.post("/api/tasks", json={"title": f"Task {i}", "status": "done" if i % 5 == 0 else "todo",
                                        "description": "cloud" if i == 7 else ""}, headers=h)
    page = client.get("/api/tasks?limit=10&offset=20", headers=h).json()
    assert page["total"] == 25 and len(page["items"]) == 5
    assert page["items"][-1]["title"] == "Task 0"  # нові — першими
    assert client.get("/api/tasks?status=done", headers=h).json()["total"] == 5
    found = client.get("/api/tasks?q=CLOUD", headers=h).json()
    assert found["total"] == 1 and found["items"][0]["title"] == "Task 7"
    assert client.get("/api/tasks?limit=1000", headers=h).status_code == 422


def test_token_is_verified_locally(client):
    assert client.get("/api/tasks").status_code == 401
    assert client.get("/api/tasks", headers=token(secret="other-secret-0123456789abcdef0123456789")).status_code == 401
    assert client.get("/api/tasks", headers=token(ttl=-1)).status_code == 401
    assert client.get("/api/tasks", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_internal_endpoints_require_token(client):
    for user_id, n in ((1, 2), (2, 1)):
        for i in range(n):
            client.post("/api/tasks", json={"title": f"t{i}", "status": "done" if i else "todo"}, headers=token(user_id))
    assert client.get("/internal/stats").status_code == 403
    assert client.get("/internal/stats", headers={"X-Internal-Token": "wrong"}).status_code == 403
    hdr = {"X-Internal-Token": INTERNAL}
    assert client.get("/internal/stats", headers=hdr).json() == {"tasks": 3, "by_status": {"todo": 2, "in_progress": 0, "done": 1}}
    assert client.get("/internal/task-counts", headers=hdr).json() == {"counts": {"1": 2, "2": 1}}


def test_health_and_docs(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["service"] == "tasks"
    assert client.get("/docs/tasks").status_code == 200
    assert client.get("/api/auth/me").status_code == 404


def test_prometheus_metrics(client):
    client.get("/health")
    client.get("/api/tasks")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/api/tasks",service="tasks",status="401"}' in body
    assert "http_request_duration_seconds_bucket" in body and 'route="/health"' not in body
