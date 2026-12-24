"""Створення схеми БД. Запускається окремим контейнером `migrate` перед репліками API:
python -m app.migrate"""
from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import models  # noqa: F401  (реєструє таблиці)
from .config import Settings
from .db import Base, make_engine

log = logging.getLogger("cloudtasks")
_LOCK_ID = 7_246_315  # довільний ідентифікатор advisory lock


def create_schema(engine: Engine) -> None:
    """Ідемпотентне створення таблиць. У PostgreSQL — під advisory lock,
    щоб кілька процесів, що стартують одночасно, не створювали типи ENUM двічі."""
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
            Base.metadata.create_all(conn)
    else:
        Base.metadata.create_all(engine)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = make_engine(Settings.from_env().database_url)
    create_schema(engine)
    log.info("schema is up to date: %s", ", ".join(sorted(Base.metadata.tables)))
    engine.dispose()


if __name__ == "__main__":
    main()
