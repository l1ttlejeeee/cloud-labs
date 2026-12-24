"""CloudTasks Teams: спільні дошки задач з оновленнями в реальному часі."""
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

from . import models  # noqa: F401
from .config import Settings
from .db import init_schema, make_engine
from .metrics import instrument
from .realtime import Hub, make_broker
from .routers import auth, boards, live, tasks

STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[1] / "static"))
VERSION = "1.0.0"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url, settings.db_schema)
    hub = Hub()
    broker = make_broker(hub, settings.redis_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_schema(engine, settings.db_schema)
        await broker.start()
        yield
        await broker.stop()
        engine.dispose()

    app = FastAPI(title="CloudTasks Teams API", version=VERSION, lifespan=lifespan,
                  description="Навчальний проєкт: спільні дошки задач з оновленнями в реальному часі.")
    app.state.settings = settings
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)
    app.state.hub = hub
    app.state.broker = broker
    instrument(app, "teams")

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Served-By"] = settings.instance
        return response

    @app.get("/health", tags=["service"])
    def health() -> JSONResponse:
        info = {"version": VERSION, "instance": settings.instance, "broker": broker.ping(),
                "websockets": hub.connections()}
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:  # noqa: BLE001
            logging.getLogger("teams").exception("database health check failed")
            return JSONResponse({**info, "status": "error", "db": "unavailable"}, status_code=503)
        return JSONResponse({**info, "status": "ok", "db": engine.dialect.name})

    app.include_router(auth.router)
    app.include_router(boards.router)
    app.include_router(tasks.router)
    app.include_router(live.router)
    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app
