"""Налаштування моноліту зі змінних середовища."""
from __future__ import annotations

import logging
import os
import secrets
import socket
from dataclasses import dataclass, field

log = logging.getLogger("cloudtasks")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./cloudtasks.db"
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_ttl_minutes: int = 60
    admin_email: str | None = None
    # Окрема схема PostgreSQL: моноліт і мікросервіси можуть ділити одну БД у хмарі.
    db_schema: str | None = None
    instance: str = field(default_factory=socket.gethostname)

    @classmethod
    def from_env(cls) -> "Settings":
        secret = os.getenv("JWT_SECRET")
        if not secret:
            log.warning("JWT_SECRET is not set: using a random secret (tokens reset on restart)")
            secret = secrets.token_urlsafe(32)
        database_url = os.getenv("DATABASE_URL", "").strip() or cls.database_url
        return cls(
            database_url=database_url,
            jwt_secret=secret,
            jwt_ttl_minutes=int(os.getenv("JWT_TTL_MINUTES", "60")),
            admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower() or None,
            db_schema=os.getenv("DB_SCHEMA", "").strip() or None,
            instance=os.getenv("INSTANCE_NAME") or socket.gethostname(),
        )
