import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.db import normalize_url
from app.main import create_app
from app.tasks_client import TasksUnavailable

PG_URL = os.getenv("TEST_DATABASE_URL")
SECRET = "test-secret-0123456789abcdef0123456789"


class FakeTasks:
    """Підміна сервісу задач: тести auth-service не залежать від іншого сервісу."""
    def __init__(self):
        self.down = False
        self.responses = {"/internal/stats": {"tasks": 3, "by_status": {"todo": 2, "in_progress": 0, "done": 1}},
                          "/internal/task-counts": {"counts": {"1": 3}}}
        self.calls = []

    def get(self, path):
        self.calls.append(path)
        if self.down:
            raise TasksUnavailable("down")
        return self.responses[path]


@pytest.fixture
def fake_tasks():
    return FakeTasks()


@pytest.fixture
def client(tmp_path, fake_tasks):
    if PG_URL:
        eng = create_engine(normalize_url(PG_URL))
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA IF EXISTS test_auth CASCADE"))
        eng.dispose()
        url = PG_URL
    else:
        url = f"sqlite:///{tmp_path / 'auth.db'}"
    settings = Settings(database_url=url, jwt_secret=SECRET, jwt_ttl_minutes=5, admin_email="admin@example.com",
                        db_schema="test_auth" if PG_URL else None)
    with TestClient(create_app(settings, tasks_client=fake_tasks)) as c:
        yield c


def register(client, email="user@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
