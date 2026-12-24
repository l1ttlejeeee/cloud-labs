"""Дошки, учасники та журнал дій."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..access import board_access, emit, membership, owner_only
from ..db import get_db
from ..models import Activity, Board, Membership, Role, Status, Task, User
from ..schemas import ActivityOut, BoardIn, BoardOut, BoardPatch, MemberIn, MemberOut, UserOut
from ..security import current_user

router = APIRouter(prefix="/api/boards", tags=["boards"])


def board_out(db: Session, board: Board, role: Role) -> BoardOut:
    counts = {s: 0 for s in Status}
    for st, n in db.execute(select(Task.status, func.count()).where(Task.board_id == board.id).group_by(Task.status)):
        counts[st] = n
    members = sorted(board.members, key=lambda m: (m.role != Role.owner, m.joined_at))
    return BoardOut(id=board.id, name=board.name, description=board.description, role=role, created_at=board.created_at,
                    members=[MemberOut(user=UserOut.model_validate(m.user), role=m.role) for m in members],
                    task_counts=counts)


@router.get("", response_model=list[BoardOut])
def my_boards(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[BoardOut]:
    rows = db.execute(select(Board, Membership.role).join(Membership).where(Membership.user_id == user.id)
                      .options(selectinload(Board.members).selectinload(Membership.user)).order_by(Board.created_at))
    return [board_out(db, b, role) for b, role in rows]


@router.post("", response_model=BoardOut, status_code=status.HTTP_201_CREATED)
def create_board(body: BoardIn, request: Request, user: User = Depends(current_user),
                 db: Session = Depends(get_db)) -> BoardOut:
    board = Board(name=body.name, description=body.description)
    board.members.append(Membership(user=user, role=Role.owner))
    db.add(board)
    db.flush()
    emit(request, db, board.id, user, "board.created", {"name": board.name}, {"name": board.name})
    db.refresh(board)
    return board_out(db, board, Role.owner)


@router.get("/{board_id}", response_model=BoardOut)
def get_board(m: Membership = Depends(board_access), db: Session = Depends(get_db)) -> BoardOut:
    return board_out(db, m.board, m.role)


@router.patch("/{board_id}", response_model=BoardOut)
def update_board(body: BoardPatch, request: Request, m: Membership = Depends(board_access),
                 user: User = Depends(current_user), db: Session = Depends(get_db)) -> BoardOut:
    owner_only(m)
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes:
        changes["name"] = changes["name"].strip() or m.board.name
    for k, v in changes.items():
        setattr(m.board, k, v)
    emit(request, db, m.board_id, user, "board.updated", changes, {"fields": sorted(changes)})
    return board_out(db, m.board, m.role)


@router.delete("/{board_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_board(request: Request, m: Membership = Depends(board_access), user: User = Depends(current_user),
                 db: Session = Depends(get_db)) -> Response:
    owner_only(m)
    board_id = m.board_id
    db.delete(m.board)
    emit(request, db, board_id, user, "board.deleted", {})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{board_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(body: MemberIn, request: Request, m: Membership = Depends(board_access),
               user: User = Depends(current_user), db: Session = Depends(get_db)) -> MemberOut:
    owner_only(m)
    invitee = db.scalar(select(User).where(User.email == body.email))
    if invitee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User with this email is not registered")
    new = Membership(board_id=m.board_id, user_id=invitee.id, role=Role.member)
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already a member") from None
    out = MemberOut(user=UserOut.model_validate(invitee), role=Role.member)
    emit(request, db, m.board_id, user, "member.added", out.model_dump(mode="json"), {"name": invitee.name})
    return out


@router.delete("/{board_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(user_id: int, request: Request, m: Membership = Depends(board_access),
                  user: User = Depends(current_user), db: Session = Depends(get_db)) -> Response:
    if user_id != user.id:
        owner_only(m)
    target = membership(db, m.board_id, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if target.role == Role.owner:
        raise HTTPException(status.HTTP_409_CONFLICT, "The owner cannot leave the board")
    name = target.user.name
    db.delete(target)
    # Задачі вибулого учасника лишаються на дошці без виконавця.
    for task in db.scalars(select(Task).where(Task.board_id == m.board_id, Task.assignee_id == user_id)):
        task.assignee_id = None
    emit(request, db, m.board_id, user, "member.removed", {"user_id": user_id}, {"name": name})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{board_id}/activity", response_model=list[ActivityOut])
def activity(m: Membership = Depends(board_access), limit: int = Query(30, ge=1, le=200),
             db: Session = Depends(get_db)) -> list[ActivityOut]:
    rows = db.scalars(select(Activity).where(Activity.board_id == m.board_id)
                      .order_by(Activity.created_at.desc(), Activity.id.desc()).limit(limit))
    return [ActivityOut(id=a.id, actor=UserOut.model_validate(a.actor) if a.actor else None, action=a.action,
                        details=a.details or {}, created_at=a.created_at) for a in rows]
