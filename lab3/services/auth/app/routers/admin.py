"""Адміністрування: користувачі — з власної БД, задачі — запитом до сервісу задач."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import AdminUser, Stats
from ..security import require_admin
from ..tasks_client import TasksUnavailable

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=Stats)
def stats(request: Request, db: Session = Depends(get_db)) -> Stats:
    try:
        t = request.app.state.tasks_client.get("/internal/stats")
    except TasksUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Tasks service unavailable") from None
    users = db.scalar(select(func.count()).select_from(User)) or 0
    return Stats(users=users, tasks=t["tasks"], by_status=t["by_status"])


@router.get("/users", response_model=list[AdminUser])
def users(request: Request, db: Session = Depends(get_db)) -> list[AdminUser]:
    try:
        counts = request.app.state.tasks_client.get("/internal/task-counts")["counts"]
    except TasksUnavailable:
        counts = None  # список користувачів усе одно показуємо — частковий збій
    rows = db.scalars(select(User).order_by(User.id)).all()
    return [AdminUser(id=u.id, email=u.email, role=u.role, created_at=u.created_at,
                      task_count=None if counts is None else counts.get(str(u.id), 0)) for u in rows]
