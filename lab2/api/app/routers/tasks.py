"""CRUD задач поточного користувача."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Status, Task, User
from ..schemas import TaskCreate, TaskOut, TaskPage, TaskUpdate
from ..security import current_user
from .admin import STATS_KEY

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _own_task(task_id: int, user: User, db: Session) -> Task:
    task = db.get(Task, task_id)
    # Чужа задача — 404, а не 403: не розкриваємо, що такий id існує.
    if task is None or task.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


@router.get("", response_model=TaskPage)
def list_tasks(status_: Status | None = Query(None, alias="status"),
               q: str | None = Query(None, max_length=100, description="пошук у назві та описі"),
               limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
               user: User = Depends(current_user), db: Session = Depends(get_db)) -> TaskPage:
    cond = [Task.owner_id == user.id]
    if status_ is not None:
        cond.append(Task.status == status_)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Task.title.ilike(like), Task.description.ilike(like)))
    total = db.scalar(select(func.count()).select_from(Task).where(*cond)) or 0
    items = db.scalars(select(Task).where(*cond).order_by(Task.created_at.desc(), Task.id.desc())
                       .limit(limit).offset(offset)).all()
    return TaskPage(items=[TaskOut.model_validate(t) for t in items], total=total, limit=limit, offset=offset)


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(body: TaskCreate, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> Task:
    task = Task(owner_id=user.id, **body.model_dump())
    db.add(task)
    db.commit()
    request.app.state.kv.delete(STATS_KEY)
    db.refresh(task)
    return task


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Task:
    return _own_task(task_id, user, db)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> Task:
    task = _own_task(task_id, user, db)
    changes = body.model_dump(exclude_unset=True)
    for key in ("title", "status", "priority", "description"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} must not be null")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
        if not changes["title"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "title must not be blank")
    for key, value in changes.items():
        setattr(task, key, value)
    db.commit()
    request.app.state.kv.delete(STATS_KEY)
    db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> Response:
    db.delete(_own_task(task_id, user, db))
    db.commit()
    request.app.state.kv.delete(STATS_KEY)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
