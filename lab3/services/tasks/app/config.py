"""Налаштування сервісу задач."""
from __future__ import annotations

import logging
import os
import secrets
import socket
from dataclasses import dataclass, field

log = logging.getLogger("cloudtasks.tasks")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./tasks.db"
    # Той самий секрет, що й у auth-service: токен перевіряється локально, без запиту до auth.
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    internal_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    db_schema: str | None = None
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
            internal_token=required_secret("INTERNAL_TOKEN"),
            db_schema=os.getenv("DB_SCHEMA", "").strip() or None,
            instance=os.getenv("INSTANCE_NAME") or socket.gethostname(),
        )
