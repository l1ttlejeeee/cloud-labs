"""Мікросервіс автентифікації: користувачі, JWT, адміністрування."""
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
from .routers import admin, auth
from .tasks_client import TasksClient

VERSION = "3.0.0"


def create_app(settings: Settings | None = None, tasks_client=None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url, settings.db_schema)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_schema(engine, settings.db_schema)
        yield
        engine.dispose()

    app = FastAPI(title="CloudTasks — auth-service", version=VERSION, lifespan=lifespan,
                  docs_url="/docs/auth", openapi_url="/openapi/auth.json", redoc_url=None,
                  description="Лабораторна робота 3: сервіс автентифікації.")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)
    app.state.tasks_client = tasks_client or TasksClient(settings)

    instrument(app, "auth")

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Served-By"] = f"auth/{settings.instance}"
        return response

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        info = {"architecture": "microservices", "service": "auth", "version": VERSION, "instance": settings.instance}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("cloudtasks.auth").exception("database health check failed")
            return JSONResponse({**info, "status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({**info, "status": "ok", "db": engine.dialect.name})

    app.include_router(auth.router)
    app.include_router(admin.router)
    return app
