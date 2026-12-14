import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.config import settings
from app.db import DatabaseNotConfiguredError
from app.services import auth_service
from app.services.auth_service import AuthUser

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str = ""


def _token_from(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(settings.auth_cookie_name)


async def current_user(request: Request) -> AuthUser:
    """Admin sessions are checked against the database. Any other signed-in session is a User."""
    payload = auth_service.read_token(_token_from(request))
    if payload is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    if payload.get("role") == "user":
        user = AuthUser(id=int(payload.get("sub") or 0), username=str(payload.get("username") or "User"), role="user")
        request.state.user = user
        return user
    try:
        user = await asyncio.to_thread(auth_service.load_active_user, int(payload.get("sub") or 0))
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="The login database is not configured.") from exc
    if user is None or not user.is_admin:
        raise HTTPException(status_code=401, detail="Your session has ended. Sign in again.")
    request.state.user = user
    return user


async def require_admin(user: AuthUser = Depends(current_user)) -> AuthUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only an Admin can perform this action.")
    return user


@router.post("/auth/login")
async def login(body: LoginRequest, response: Response):
    try:
        user = await asyncio.to_thread(auth_service.sign_in, body.username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DatabaseNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="The login database is not configured.") from exc
    response.set_cookie(
        settings.auth_cookie_name,
        auth_service.issue_token(user),
        max_age=settings.auth_token_ttl_minutes * 60,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="strict",
        path="/",
    )
    return {"user": user.public()}


@router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie(settings.auth_cookie_name, path="/", samesite="strict")
    return {"ok": True}


@router.get("/auth/me")
async def me(user: AuthUser = Depends(current_user)):
    return {"user": user.public()}
