"""Підключення до бази даних (PostgreSQL у хмарі, SQLite локально)."""
from __future__ import annotations

import re
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


def normalize_url(url: str) -> str:
    """postgres:// і postgresql:// → postgresql+psycopg:// (драйвер psycopg 3)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str, schema: str | None = None) -> Engine:
    url = normalize_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    engine = create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=10)
    if schema:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise ValueError(f"invalid DB_SCHEMA: {schema!r}")
        # Таблиці без явної схеми потрапляють у схему сервісу.
        engine = engine.execution_options(schema_translate_map={None: schema})
    return engine


def init_schema(engine: Engine, schema: str | None) -> None:
    """Створює схему й таблиці; advisory lock — щоб репліки не створювали їх одночасно."""
    if engine.dialect.name != "postgresql":
        Base.metadata.create_all(engine)
        return
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:s))"), {"s": schema or "public"})
        if schema and not conn.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname = :s"), {"s": schema}):
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        Base.metadata.create_all(conn)


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.sessionmaker() as session:
        yield session
