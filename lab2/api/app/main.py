"""Точка входу: API CloudTasks (контейнер `api`)."""
from __future__ import annotations

import logging
import os
import socket
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from . import models  # noqa: F401
from .config import Settings
from .db import make_engine
from .kv import make_kv
from .migrate import create_schema
from .routers import admin, auth, tasks

VERSION = "2.0.0"
INSTANCE = os.getenv("INSTANCE_NAME") or socket.gethostname()  # у Docker — ідентифікатор контейнера

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_create_schema:
            create_schema(engine)
        yield
        engine.dispose()

    app = FastAPI(title="CloudTasks API", version=VERSION, lifespan=lifespan,
                  description="Менеджер задач з JWT-автентифікацією (лабораторна робота 2: контейнери).")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)
    app.state.kv = make_kv(settings.redis_url)

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        # Показує, яка репліка API обробила запит (балансування в nginx).
        response = await call_next(request)
        response.headers["X-Served-By"] = INSTANCE
        return response

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        """Стан репліки: з'єднання з БД і зі сховищем Redis."""
        body = {"status": "ok", "version": VERSION, "instance": INSTANCE,
                "db": engine.dialect.name, "cache": app.state.kv.backend}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("cloudtasks").exception("database health check failed")
            return JSONResponse({**body, "status": "error", "db": "unavailable"}, status_code=503)
        if not app.state.kv.ping():
            body["cache"] = "unavailable"  # API працює і без Redis
        return JSONResponse(body)

    app.include_router(auth.router)
    app.include_router(tasks.router)
    app.include_router(admin.router)
    return app
