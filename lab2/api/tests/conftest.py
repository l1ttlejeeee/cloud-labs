import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.db import normalize_url
from app.main import create_app

# TEST_DATABASE_URL=postgresql://… — прогін на PostgreSQL; інакше — тимчасова SQLite.
# TEST_REDIS_URL=redis://… — прогін зі справжнім Redis; інакше — сховище в пам'яті.
PG_URL = os.getenv("TEST_DATABASE_URL")
REDIS_URL = os.getenv("TEST_REDIS_URL")


@pytest.fixture
def client(tmp_path):
    if PG_URL:
        eng = create_engine(normalize_url(PG_URL))
        with eng.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS tasks, users CASCADE"))
            for t in ("task_status", "task_priority", "user_role"):
                c.execute(text(f"DROP TYPE IF EXISTS {t}"))
        eng.dispose()
        url = PG_URL
    else:
        url = f"sqlite:///{tmp_path / 'test.db'}"
    if REDIS_URL:
        import redis
        redis.Redis.from_url(REDIS_URL).flushdb()
    settings = Settings(database_url=url, redis_url=REDIS_URL, jwt_secret="test-secret-0123456789abcdef0123456789",
                        jwt_ttl_minutes=5, admin_email="admin@example.com", login_max_failures=3)
    with TestClient(create_app(settings)) as c:
        yield c


def register(client, email="user@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
