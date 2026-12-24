import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.db import normalize_url
from app.main import create_app

PG_URL = os.getenv("TEST_DATABASE_URL")
REDIS_URL = os.getenv("TEST_REDIS_URL")
SECRET = "test-secret-0123456789abcdef0123456789"


def make_settings(tmp_path, redis_url=None, instance="test"):
    if PG_URL:
        return Settings(database_url=PG_URL, jwt_secret=SECRET, db_schema="test_teams", redis_url=redis_url, instance=instance)
    return Settings(database_url=f"sqlite:///{tmp_path / 'teams.db'}", jwt_secret=SECRET, redis_url=redis_url, instance=instance)


@pytest.fixture
def settings(tmp_path):
    if PG_URL:
        eng = create_engine(normalize_url(PG_URL))
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA IF EXISTS test_teams CASCADE"))
        eng.dispose()
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def register(client, email="alice@example.com", name="Аліса", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "name": name, "password": password})
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}", "token": token}


def hdr(h):
    return {"Authorization": h["Authorization"]}


def board(client, h, name="Проєкт"):
    r = client.post("/api/boards", json={"name": name}, headers=hdr(h))
    assert r.status_code == 201, r.text
    return r.json()
