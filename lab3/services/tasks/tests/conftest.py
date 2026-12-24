import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.db import normalize_url
from app.main import create_app

PG_URL = os.getenv("TEST_DATABASE_URL")
SECRET = "test-secret-0123456789abcdef0123456789"
INTERNAL = "internal-token-for-tests"


@pytest.fixture
def client(tmp_path):
    if PG_URL:
        eng = create_engine(normalize_url(PG_URL))
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA IF EXISTS test_tasks CASCADE"))
        eng.dispose()
        url = PG_URL
    else:
        url = f"sqlite:///{tmp_path / 'tasks.db'}"
    settings = Settings(database_url=url, jwt_secret=SECRET, internal_token=INTERNAL,
                        db_schema="test_tasks" if PG_URL else None)
    with TestClient(create_app(settings)) as c:
        yield c


def token(user_id=1, role="user", secret=SECRET, ttl=60):
    """Токен у тому форматі, який видає auth-service."""
    payload = {"sub": str(user_id), "role": role, "exp": int(time.time()) + ttl}
    return {"Authorization": f"Bearer {jwt.encode(payload, secret, algorithm='HS256')}"}
