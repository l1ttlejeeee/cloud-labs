"""Налаштування застосунку зі змінних середовища (12-factor)."""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field

log = logging.getLogger("cloudtasks")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./cloudtasks.db"
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_ttl_minutes: int = 60
    admin_email: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        secret = os.getenv("JWT_SECRET")
        if not secret:
            # Без сталого секрету токени стають недійсними після кожного перезапуску.
            log.warning("JWT_SECRET is not set: using a random secret (tokens reset on restart)")
            secret = secrets.token_urlsafe(32)
        admin = os.getenv("ADMIN_EMAIL", "").strip().lower() or None
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            jwt_secret=secret,
            jwt_ttl_minutes=int(os.getenv("JWT_TTL_MINUTES", "60")),
            admin_email=admin,
        )
