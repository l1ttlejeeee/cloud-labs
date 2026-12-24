"""Задачі дошки (канбан) і коментарі."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..access import board_access, emit, membership, task_access
from ..db import get_db
from ..models import Comment, Membership, Status, Task, User
from ..schemas import CommentIn, CommentOut, TaskIn, TaskOut, TaskPatch, UserOut
from ..security import current_user

router = APIRouter(tags=["tasks"])
STATUS_UA = {Status.todo: "До виконання", Status.in_progress: "У роботі", Status.done: "Виконано"}


def task_out(db: Session, t: Task) -> TaskOut:
    out = TaskOut.model_validate(t)
    out.comment_count = db.scalar(select(func.count()).select_from(Comment).where(Comment.task_id == t.id)) or 0
    return out


def check_assignee(db: Session, board_id: int, assignee_id: int | None) -> None:
    if assignee_id is not None and membership(db, board_id, assignee_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assignee must be a board member")


@router.get("/api/boards/{board_id}/tasks", response_model=list[TaskOut])
def list_tasks(m: Membership = Depends(board_access), q: str | None = Query(None, max_length=100),
               assignee_id: int | None = None, db: Session = Depends(get_db)) -> list[TaskOut]:
    cond = [Task.board_id == m.board_id]
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Task.title.ilike(like), Task.description.ilike(like)))
    if assignee_id is not None:
        cond.append(Task.assignee_id == assignee_id)
    counts = dict(db.execute(select(Comment.task_id, func.count()).join(Task).where(*cond).group_by(Comment.task_id)).all())
    tasks = db.scalars(select(Task).where(*cond).order_by(Task.status, Task.position, Task.id)).all()
    return [TaskOut.model_validate(t).model_copy(update={"comment_count": counts.get(t.id, 0)}) for t in tasks]


@router.post("/api/boards/{board_id}/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(body: TaskIn, request: Request, m: Membership = Depends(board_access),
                user: User = Depends(current_user), db: Session = Depends(get_db)) -> TaskOut:
    check_assignee(db, m.board_id, body.assignee_id)
    last = db.scalar(select(func.max(Task.position)).where(Task.board_id == m.board_id, Task.status == body.status))
    task = Task(board_id=m.board_id, created_by=user.id, position=(last or 0) + 1000, **body.model_dump())
    db.add(task)
    db.flush()
    out = task_out(db, task)
    emit(request, db, m.board_id, user, "task.created", out.model_dump(mode="json"), {"title": task.title})
    return out


@router.get("/api/tasks/{task_id}", response_model=TaskOut)
def get_task(task: Task = Depends(task_access), db: Session = Depends(get_db)) -> TaskOut:
    return task_out(db, task)


@router.patch("/api/tasks/{task_id}", response_model=TaskOut)
def update_task(body: TaskPatch, request: Request, task: Task = Depends(task_access),
                user: User = Depends(current_user), db: Session = Depends(get_db)) -> TaskOut:
    changes = body.model_dump(exclude_unset=True)
    for key in ("title", "status", "priority", "description", "position"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} must not be null")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
        if not changes["title"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "title must not be blank")
    if "assignee_id" in changes:
        check_assignee(db, task.board_id, changes["assignee_id"])
    moved = "status" in changes and changes["status"] != task.status
    details = {"title": task.title}
    if moved:
        details.update({"from": STATUS_UA[task.status], "to": STATUS_UA[changes["status"]]})
    for key, value in changes.items():
        setattr(task, key, value)
    db.flush()
    out = task_out(db, task)
    # Переміщення в межах колонки не потрапляє до журналу дій, лише розсилається.
    record = moved or bool(set(changes) - {"position"})
    emit(request, db, task.board_id, user, "task.moved" if moved else "task.updated", out.model_dump(mode="json"),
         details if record else None)
    return out


@router.delete("/api/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(request: Request, task: Task = Depends(task_access), user: User = Depends(current_user),
                db: Session = Depends(get_db)) -> Response:
    board_id, task_id, title = task.board_id, task.id, task.title
    db.delete(task)
    emit(request, db, board_id, user, "task.deleted", {"id": task_id}, {"title": title})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/tasks/{task_id}/comments", response_model=list[CommentOut])
def list_comments(task: Task = Depends(task_access), db: Session = Depends(get_db)) -> list[CommentOut]:
    rows = db.scalars(select(Comment).where(Comment.task_id == task.id).order_by(Comment.created_at, Comment.id))
    return [CommentOut(id=c.id, task_id=c.task_id, body=c.body, created_at=c.created_at,
                       author=UserOut.model_validate(c.author) if c.author else None) for c in rows]


@router.post("/api/tasks/{task_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(body: CommentIn, request: Request, task: Task = Depends(task_access),
                user: User = Depends(current_user), db: Session = Depends(get_db)) -> CommentOut:
    c = Comment(task_id=task.id, author_id=user.id, body=body.body)
    db.add(c)
    db.flush()
    out = CommentOut(id=c.id, task_id=task.id, body=c.body, created_at=c.created_at, author=UserOut.model_validate(user))
    emit(request, db, task.board_id, user, "comment.created", out.model_dump(mode="json"), {"title": task.title})
    return out
