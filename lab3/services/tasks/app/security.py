"""Перевірка JWT, виданого auth-service, і захист внутрішніх ендпоінтів."""
from __future__ import annotations

import hmac
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_ALG = "HS256"
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    """Користувач, відомий лише з токена: сервіс задач не має таблиці користувачів."""
    id: int
    role: str


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, request.app.state.settings.jwt_secret,
                             algorithms=[_ALG], options={"require": ["exp", "sub"]})
        return Principal(id=int(payload["sub"]), role=str(payload.get("role", "user")))
    except (jwt.PyJWTError, ValueError):
        raise unauthorized from None


def internal_only(request: Request, x_internal_token: str | None = Header(None)) -> None:
    expected = request.app.state.settings.internal_token
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Internal endpoint")
