"""Налаштування застосунку зі змінних середовища (12-factor)."""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field

log = logging.getLogger("cloudtasks")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./cloudtasks.db"
    redis_url: str | None = None
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_ttl_minutes: int = 60
    admin_email: str | None = None
    # Створювати таблиці під час запуску. У docker compose схему створює окремий
    # контейнер migrate, а репліки API запускаються з AUTO_CREATE_SCHEMA=false.
    auto_create_schema: bool = True
    login_max_failures: int = 5
    login_lock_seconds: int = 15 * 60
    stats_ttl_seconds: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        secret = os.getenv("JWT_SECRET")
        if not secret:
            log.warning("JWT_SECRET is not set: using a random secret (tokens reset on restart)")
            secret = secrets.token_urlsafe(32)
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            redis_url=os.getenv("REDIS_URL") or None,
            jwt_secret=secret,
            jwt_ttl_minutes=int(os.getenv("JWT_TTL_MINUTES", "60")),
            admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower() or None,
            auto_create_schema=_bool("AUTO_CREATE_SCHEMA", True),
            login_max_failures=int(os.getenv("LOGIN_MAX_FAILURES", "5")),
            login_lock_seconds=int(os.getenv("LOGIN_LOCK_SECONDS", str(15 * 60))),
            stats_ttl_seconds=int(os.getenv("STATS_TTL_SECONDS", "30")),
        )
