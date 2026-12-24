"""Схеми запитів і відповідей API."""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .models import Priority, Role, Status


def _strip_required(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("must not be blank")
    return v


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=128)
    _email = field_validator("email")(lambda v: v.lower())
    _name = field_validator("name")(_strip_required)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    _email = field_validator("email")(lambda v: v.lower())


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    name: str


class BoardIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    _name = field_validator("name")(_strip_required)


class BoardPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)


class MemberOut(BaseModel):
    user: UserOut
    role: Role


class BoardOut(BaseModel):
    id: int
    name: str
    description: str
    role: Role                  # роль поточного користувача
    members: list[MemberOut]
    task_counts: dict[Status, int]
    created_at: datetime


class MemberIn(BaseModel):
    email: EmailStr
    _email = field_validator("email")(lambda v: v.lower())


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    status: Status = Status.todo
    priority: Priority = Priority.medium
    assignee_id: int | None = None
    due_date: date | None = None
    _title = field_validator("title")(_strip_required)


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: Status | None = None
    priority: Priority | None = None
    assignee_id: int | None = None
    due_date: date | None = None
    position: float | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    board_id: int
    title: str
    description: str
    status: Status
    priority: Priority
    position: float
    assignee_id: int | None
    due_date: date | None
    created_by: int | None
    created_at: datetime
    updated_at: datetime
    comment_count: int = 0


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    _body = field_validator("body")(_strip_required)


class CommentOut(BaseModel):
    id: int
    task_id: int
    author: UserOut | None
    body: str
    created_at: datetime


class ActivityOut(BaseModel):
    id: int
    actor: UserOut | None
    action: str
    details: dict
    created_at: datetime
