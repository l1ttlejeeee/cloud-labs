from .conftest import board, hdr, register


def test_register_login_me(client):
    h = register(client, "Alice@Example.com", "  Аліса ")
    assert client.get("/api/auth/me", headers=hdr(h)).json()["name"] == "Аліса"
    assert client.post("/api/auth/register", json={"email": "alice@example.com", "name": "x", "password": "password123"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "password123"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong-pass"}).status_code == 401
    assert client.get("/api/boards").status_code == 401


def test_board_lifecycle_and_roles(client):
    alice, bob = register(client), register(client, "bob@example.com", "Борис")
    b = board(client, alice, "Курсова")
    assert b["role"] == "owner" and [m["user"]["name"] for m in b["members"]] == ["Аліса"]
    # сторонній користувач дошку не бачить
    assert client.get(f"/api/boards/{b['id']}", headers=hdr(bob)).status_code == 404
    assert client.get("/api/boards", headers=hdr(bob)).json() == []
    # запрошення
    assert client.post(f"/api/boards/{b['id']}/members", json={"email": "nobody@example.com"}, headers=hdr(alice)).status_code == 404
    r = client.post(f"/api/boards/{b['id']}/members", json={"email": "BOB@example.com"}, headers=hdr(alice))
    assert r.status_code == 201 and r.json()["role"] == "member"
    assert client.post(f"/api/boards/{b['id']}/members", json={"email": "bob@example.com"}, headers=hdr(alice)).status_code == 409
    got = client.get(f"/api/boards/{b['id']}", headers=hdr(bob)).json()
    assert got["role"] == "member" and len(got["members"]) == 2
    # учасник не може керувати дошкою
    assert client.patch(f"/api/boards/{b['id']}", json={"name": "x"}, headers=hdr(bob)).status_code == 403
    assert client.delete(f"/api/boards/{b['id']}", headers=hdr(bob)).status_code == 403
    assert client.patch(f"/api/boards/{b['id']}", json={"name": "Диплом"}, headers=hdr(alice)).json()["name"] == "Диплом"
    # власник не може вийти, учасник може
    me = client.get("/api/auth/me", headers=hdr(alice)).json()["id"]
    assert client.delete(f"/api/boards/{b['id']}/members/{me}", headers=hdr(alice)).status_code == 409
    bob_id = client.get("/api/auth/me", headers=hdr(bob)).json()["id"]
    assert client.delete(f"/api/boards/{b['id']}/members/{bob_id}", headers=hdr(bob)).status_code == 204
    assert client.get(f"/api/boards/{b['id']}", headers=hdr(bob)).status_code == 404
    assert client.delete(f"/api/boards/{b['id']}", headers=hdr(alice)).status_code == 204
    assert client.get("/api/boards", headers=hdr(alice)).json() == []


def test_tasks_kanban_and_comments(client):
    alice, bob = register(client), register(client, "bob@example.com", "Борис")
    b = board(client, alice)
    url = f"/api/boards/{b['id']}/tasks"
    t1 = client.post(url, json={"title": "  Схема БД ", "priority": "high"}, headers=hdr(alice)).json()
    t2 = client.post(url, json={"title": "API"}, headers=hdr(alice)).json()
    assert t1["title"] == "Схема БД" and t2["position"] > t1["position"]
    assert client.post(url, json={"title": "  "}, headers=hdr(alice)).status_code == 422
    bob_id = client.get("/api/auth/me", headers=hdr(bob)).json()["id"]
    # виконавцем може бути лише учасник
    assert client.patch(f"/api/tasks/{t1['id']}", json={"assignee_id": bob_id}, headers=hdr(alice)).status_code == 422
    client.post(f"/api/boards/{b['id']}/members", json={"email": "bob@example.com"}, headers=hdr(alice))
    r = client.patch(f"/api/tasks/{t1['id']}", json={"assignee_id": bob_id, "status": "in_progress", "position": 500}, headers=hdr(bob))
    assert r.status_code == 200 and r.json()["status"] == "in_progress" and r.json()["assignee_id"] == bob_id
    assert client.get(f"{url}?assignee_id={bob_id}", headers=hdr(alice)).json()[0]["id"] == t1["id"]
    assert [t["title"] for t in client.get(f"{url}?q=Схем", headers=hdr(bob)).json()] == ["Схема БД"]
    # коментарі
    c = client.post(f"/api/tasks/{t1['id']}/comments", json={"body": "Готово наполовину"}, headers=hdr(bob))
    assert c.status_code == 201 and c.json()["author"]["name"] == "Борис"
    assert client.get(url, headers=hdr(alice)).json()[0]["comment_count"] in (0, 1)
    assert [x["body"] for x in client.get(f"/api/tasks/{t1['id']}/comments", headers=hdr(alice)).json()] == ["Готово наполовину"]
    # учасник вибуває — задача лишається без виконавця
    client.delete(f"/api/boards/{b['id']}/members/{bob_id}", headers=hdr(alice))
    assert client.get(f"/api/tasks/{t1['id']}", headers=hdr(alice)).json()["assignee_id"] is None
    assert client.get(f"/api/tasks/{t1['id']}", headers=hdr(bob)).status_code == 404
    assert client.delete(f"/api/tasks/{t2['id']}", headers=hdr(alice)).status_code == 204
    # журнал дій — від нових до старих
    acts = [a["action"] for a in client.get(f"/api/boards/{b['id']}/activity", headers=hdr(alice)).json()]
    assert acts[0] == "task.deleted" and "task.moved" in acts and "comment.created" in acts and acts[-1] == "board.created"


def test_health_metrics_static(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["broker"] == "memory"
    assert client.get("/").status_code == 200
    assert "http_requests_total" in client.get("/metrics").text
