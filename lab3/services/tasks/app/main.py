"""Мікросервіс задач: CRUD задач користувача."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from . import models  # noqa: F401
from .config import Settings
from .db import init_schema, make_engine
from .metrics import instrument
from .routers import internal, tasks

VERSION = "3.0.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url, settings.db_schema)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_schema(engine, settings.db_schema)
        yield
        engine.dispose()

    app = FastAPI(title="CloudTasks — tasks-service", version=VERSION, lifespan=lifespan,
                  docs_url="/docs/tasks", openapi_url="/openapi/tasks.json", redoc_url=None,
                  description="Лабораторна робота 3: сервіс задач.")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)

    instrument(app, "tasks")

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Served-By"] = f"tasks/{settings.instance}"
        return response

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        info = {"architecture": "microservices", "service": "tasks", "version": VERSION, "instance": settings.instance}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("cloudtasks.tasks").exception("database health check failed")
            return JSONResponse({**info, "status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({**info, "status": "ok", "db": engine.dialect.name})

    app.include_router(tasks.router)
    app.include_router(internal.router)
    return app
