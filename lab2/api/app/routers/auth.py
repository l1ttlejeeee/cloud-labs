"""Реєстрація, вхід і профіль користувача."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Role, User
from ..schemas import Credentials, TokenOut, UserOut
from .admin import STATS_KEY
from ..security import create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Хеш для порівняння, коли користувача не існує: час відповіді однаковий
# для «немає такого email» і «невірний пароль».
_DUMMY_HASH = hash_password("dummy-password")


def _token(request: Request, user: User) -> TokenOut:
    s = request.app.state.settings
    return TokenOut(access_token=create_token(user, s.jwt_secret, s.jwt_ttl_minutes),
                    expires_in=s.jwt_ttl_minutes * 60)


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: Credentials, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    admin_email = request.app.state.settings.admin_email
    user = User(email=body.email, password_hash=hash_password(body.password),
                role=Role.admin if admin_email and body.email == admin_email else Role.user)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered") from None
    db.refresh(user)
    request.app.state.kv.delete(STATS_KEY)
    return _token(request, user)


@router.post("/login", response_model=TokenOut)
def login(body: Credentials, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    s, kv = request.app.state.settings, request.app.state.kv
    key = f"login_fail:{body.email}"
    # Захист від підбору пароля: лічильник у Redis спільний для всіх реплік API.
    if int(kv.get(key) or 0) >= s.login_max_failures:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed login attempts, try later",
                            headers={"Retry-After": str(s.login_lock_seconds)})
    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(body.password, user.password_hash if user else _DUMMY_HASH) or user is None:
        kv.incr(key, s.login_lock_seconds)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    kv.delete(key)
    return _token(request, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user
