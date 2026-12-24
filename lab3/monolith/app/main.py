"""Моноліт CloudTasks: автентифікація, задачі, адміністрування і веб-клієнт в одному процесі."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from . import models  # noqa: F401  (реєструє таблиці)
from .config import Settings
from .db import init_schema, make_engine
from .routers import admin, auth, tasks

STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[2] / "static"))
VERSION = "3.0.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url, settings.db_schema)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_schema(engine, settings.db_schema)
        yield
        engine.dispose()

    app = FastAPI(title="CloudTasks — моноліт", version=VERSION, lifespan=lifespan,
                  description="Лабораторна робота 3: монолітна версія.")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Served-By"] = f"monolith/{settings.instance}"
        return response

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        info = {"architecture": "monolith", "service": "monolith", "version": VERSION, "instance": settings.instance}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("cloudtasks").exception("database health check failed")
            return JSONResponse({**info, "status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({**info, "status": "ok", "db": engine.dialect.name})

    app.include_router(auth.router)
    app.include_router(tasks.router)
    app.include_router(admin.router)
    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
