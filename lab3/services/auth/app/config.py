"""Налаштування сервісу автентифікації."""
from __future__ import annotations

import logging
import os
import secrets
import socket
from dataclasses import dataclass, field

log = logging.getLogger("cloudtasks.auth")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./auth.db"
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_ttl_minutes: int = 60
    admin_email: str | None = None
    db_schema: str | None = None
    # Адреса сервісу задач і спільний токен для внутрішніх запитів між сервісами.
    tasks_url: str = "http://tasks:8000"
    internal_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    tasks_timeout: float = 5.0
    instance: str = field(default_factory=socket.gethostname)

    @classmethod
    def from_env(cls) -> "Settings":
        def required_secret(name: str) -> str:
            value = os.getenv(name)
            if not value:
                log.warning("%s is not set: using a random value", name)
                value = secrets.token_urlsafe(32)
            return value
        return cls(
            database_url=os.getenv("DATABASE_URL", "").strip() or cls.database_url,
            jwt_secret=required_secret("JWT_SECRET"),
            jwt_ttl_minutes=int(os.getenv("JWT_TTL_MINUTES", "60")),
            admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower() or None,
            db_schema=os.getenv("DB_SCHEMA", "").strip() or None,
            tasks_url=os.getenv("TASKS_URL", cls.tasks_url).rstrip("/"),
            internal_token=required_secret("INTERNAL_TOKEN"),
            tasks_timeout=float(os.getenv("TASKS_TIMEOUT", "5")),
            instance=os.getenv("INSTANCE_NAME") or socket.gethostname(),
        )
