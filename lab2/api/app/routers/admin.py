"""Адміністрування: доступно лише ролі admin."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Status, Task, User
from ..schemas import AdminUser, Stats
from ..security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

STATS_KEY = "admin_stats"


@router.get("/stats", response_model=Stats)
def stats(request: Request, response: Response, db: Session = Depends(get_db)) -> Stats:
    """Статистика кешується в Redis на STATS_TTL_SECONDS; кеш скидається при зміні даних."""
    kv = request.app.state.kv
    cached = kv.get(STATS_KEY)
    if cached:
        response.headers["X-Cache"] = "HIT"
        return Stats.model_validate_json(cached)
    by_status = {s: 0 for s in Status}
    for st, n in db.execute(select(Task.status, func.count()).group_by(Task.status)):
        by_status[st] = n
    result = Stats(users=db.scalar(select(func.count()).select_from(User)) or 0,
                   tasks=sum(by_status.values()), by_status=by_status)
    kv.set(STATS_KEY, result.model_dump_json(), request.app.state.settings.stats_ttl_seconds)
    response.headers["X-Cache"] = "MISS"
    return result


@router.get("/users", response_model=list[AdminUser])
def users(db: Session = Depends(get_db)) -> list[AdminUser]:
    rows = db.execute(select(User, func.count(Task.id)).outerjoin(Task).group_by(User.id).order_by(User.id))
    return [AdminUser(id=u.id, email=u.email, role=u.role, created_at=u.created_at, task_count=n) for u, n in rows]
