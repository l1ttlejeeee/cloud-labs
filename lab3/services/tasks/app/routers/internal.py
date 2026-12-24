"""Внутрішні ендпоінти для auth-service (через шлюз недоступні, захищені токеном)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Status, Task
from ..schemas import InternalStats, TaskCounts
from ..security import internal_only

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(internal_only)])


@router.get("/stats", response_model=InternalStats)
def stats(db: Session = Depends(get_db)) -> InternalStats:
    by_status = {s: 0 for s in Status}
    for st, n in db.execute(select(Task.status, func.count()).group_by(Task.status)):
        by_status[st] = n
    return InternalStats(tasks=sum(by_status.values()), by_status=by_status)


@router.get("/task-counts", response_model=TaskCounts)
def task_counts(db: Session = Depends(get_db)) -> TaskCounts:
    rows = db.execute(select(Task.owner_id, func.count()).group_by(Task.owner_id))
    return TaskCounts(counts={str(owner): n for owner, n in rows})
