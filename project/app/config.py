"""Налаштування CloudTasks Teams зі змінних середовища."""
from __future__ import annotations

import logging
import os
import secrets
import socket
from dataclasses import dataclass, field

log = logging.getLogger("teams")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./teams.db"
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_ttl_minutes: int = 12 * 60
    db_schema: str | None = None
    # Redis: розсилка подій між репліками і присутність користувачів; без нього — пам'ять процесу.
    redis_url: str | None = None
    instance: str = field(default_factory=socket.gethostname)

    @classmethod
    def from_env(cls) -> "Settings":
        secret = os.getenv("JWT_SECRET")
        if not secret:
            log.warning("JWT_SECRET is not set: using a random secret (tokens reset on restart)")
            secret = secrets.token_urlsafe(32)
        return cls(
            database_url=os.getenv("DATABASE_URL", "").strip() or cls.database_url,
            jwt_secret=secret,
            jwt_ttl_minutes=int(os.getenv("JWT_TTL_MINUTES", str(12 * 60))),
            db_schema=os.getenv("DB_SCHEMA", "").strip() or None,
            redis_url=os.getenv("REDIS_URL", "").strip() or None,
            instance=os.getenv("INSTANCE_NAME") or socket.gethostname(),
        )
