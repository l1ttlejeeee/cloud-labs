"""Перевірка доступу до дошок і публікація подій."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Activity, Board, Membership, Role, Task, User
from .security import current_user


def membership(db: Session, board_id: int, user_id: int) -> Membership | None:
    return db.scalar(select(Membership).where(Membership.board_id == board_id, Membership.user_id == user_id))


def board_access(board_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Membership:
    """Учасник дошки; для сторонніх — 404, щоб не розкривати, що дошка існує."""
    m = membership(db, board_id, user.id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Board not found")
    return m


def owner_only(m: Membership) -> None:
    if m.role != Role.owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the board owner can do this")


def task_access(task_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Task:
    task = db.get(Task, task_id)
    if task is None or membership(db, task.board_id, user.id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


def emit(request: Request, db: Session, board_id: int, actor: User, event: str, data: dict,
         activity: dict | None = None) -> None:
    """Записує дію в журнал дошки (у поточній транзакції) і після commit розсилає подію."""
    if activity is not None:
        db.add(Activity(board_id=board_id, actor_id=actor.id, action=event, details=activity))
    db.commit()
    request.app.state.broker.publish(board_id, {
        "type": event, "board_id": board_id, "data": data,
        "actor": {"id": actor.id, "name": actor.name}, "via": request.app.state.settings.instance,
    })


def get_board(db: Session, board_id: int) -> Board:
    return db.get(Board, board_id)
