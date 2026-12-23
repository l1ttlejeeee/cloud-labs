"""Точка входу: FastAPI-застосунок CloudTasks."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from . import models  # noqa: F401  (реєструє таблиці в Base.metadata)
from .config import Settings
from .db import Base, make_engine
from .routers import admin, auth, tasks

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
VERSION = "1.0.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)  # створює таблиці, якщо їх ще немає
        yield
        engine.dispose()

    app = FastAPI(title="CloudTasks API", version=VERSION, lifespan=lifespan,
                  description="Менеджер задач з JWT-автентифікацією (лабораторна робота 1).")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        """Перевірка стану для Render health check: сервіс і з'єднання з БД."""
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("cloudtasks").exception("database health check failed")
            return JSONResponse({"status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ok", "db": engine.dialect.name, "version": VERSION})

    app.include_router(auth.router)
    app.include_router(tasks.router)
    app.include_router(admin.router)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app

