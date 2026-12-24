"""Адміністрування: доступно лише ролі admin."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Status, Task, User
from ..schemas import AdminUser, Stats
from ..security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)) -> Stats:
    by_status = {s: 0 for s in Status}
    for st, n in db.execute(select(Task.status, func.count()).group_by(Task.status)):
        by_status[st] = n
    return Stats(users=db.scalar(select(func.count()).select_from(User)) or 0,
                 tasks=sum(by_status.values()), by_status=by_status)


@router.get("/users", response_model=list[AdminUser])
def users(db: Session = Depends(get_db)) -> list[AdminUser]:
    rows = db.execute(select(User, func.count(Task.id)).outerjoin(Task).group_by(User.id).order_by(User.id))
    return [AdminUser(id=u.id, email=u.email, role=u.role, created_at=u.created_at, task_count=n) for u, n in rows]
