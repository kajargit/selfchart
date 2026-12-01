import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import Db
from app.errors import http_error
from app.models import User, UserSession
from app.passwords import MAX_PASSWORD_LENGTH, hash_password, password_problem, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_COOKIE = "session"
SESSION_IDLE_TIMEOUT = timedelta(hours=1)
SESSION_MAX_AGE = timedelta(days=3)
SESSION_REFRESH_INTERVAL = timedelta(minutes=5)

Language = Literal["et", "en"]
SessionToken = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


class LoginRequest(BaseModel):
    username: str
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class SetupRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50, pattern=r"^\S(.*\S)?$")
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)
    language: Language


class SetupStatus(BaseModel):
    needs_setup: bool


class CurrentUser(BaseModel):
    id: int
    username: str
    language: Language


class LanguageUpdate(BaseModel):
    language: Language


@cache
def dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def next_expiry(created_at: datetime, now: datetime) -> datetime:
    return min(now + SESSION_IDLE_TIMEOUT, created_at + SESSION_MAX_AGE)


def set_session_cookie(response: Response, token: str, expires_at: datetime, now: datetime) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int((expires_at - now).total_seconds()),
        httponly=True,
        secure=get_settings().session_cookie_secure,
        samesite="lax",
    )


def not_logged_in() -> HTTPException:
    return http_error(401, "not_logged_in")


def current_user_view(user: User) -> CurrentUser:
    return CurrentUser(id=user.id, username=user.username, language=user.language)


async def current_user(response: Response, db: Db, session_token: SessionToken = None) -> User:
    if not session_token:
        raise not_logged_in()
    session = await db.get(UserSession, hash_token(session_token))
    now = utcnow()
    if session is None or session.expires_at <= now:
        raise not_logged_in()

    expiry = next_expiry(session.created_at, now)
    if expiry - session.expires_at >= SESSION_REFRESH_INTERVAL:
        session.expires_at = expiry
        await db.commit()
        set_session_cookie(response, session_token, expiry, now)

    return await db.get_one(User, session.user_id)


CurrentUserDep = Annotated[User, Depends(current_user)]
LOGIN_REQUIRED = [Depends(current_user)]


async def start_session(db: AsyncSession, user: User, response: Response) -> None:
    now = utcnow()
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    expires_at = next_expiry(now, now)
    db.add(UserSession(token_hash=hash_token(token), user_id=user.id, created_at=now, expires_at=expires_at))
    await db.commit()
    set_session_cookie(response, token, expires_at, now)


async def user_count(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(User))


@router.post("/login")
async def login(body: LoginRequest, response: Response, db: Db) -> CurrentUser:
    user = await db.scalar(select(User).where(User.username == body.username))
    password_ok = verify_password(user.password_hash if user else dummy_hash(), body.password)
    if user is None or not password_ok:
        raise http_error(401, "invalid_credentials")

    await start_session(db, user, response)
    return current_user_view(user)


@router.get("/setup")
async def setup_status(db: Db) -> SetupStatus:
    return SetupStatus(needs_setup=await user_count(db) == 0)


@router.post("/setup", status_code=201)
async def setup(body: SetupRequest, response: Response, db: Db) -> CurrentUser:
    if await user_count(db):
        raise http_error(409, "setup_done")
    problem = password_problem(body.password)
    if problem:
        raise http_error(422, problem)
    user = User(username=body.username, password_hash=hash_password(body.password), language=body.language)
    db.add(user)
    await db.flush()
    if await user_count(db) != 1:
        await db.rollback()
        raise http_error(409, "setup_done")
    await start_session(db, user, response)
    return current_user_view(user)


@router.post("/logout", status_code=204)
async def logout(db: Db, session_token: SessionToken = None) -> Response:
    if session_token:
        await db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(session_token)))
        await db.commit()
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=get_settings().session_cookie_secure, samesite="lax"
    )
    return response


@router.get("/me")
async def me(user: CurrentUserDep) -> CurrentUser:
    return current_user_view(user)


@router.put("/me/language")
async def set_language(body: LanguageUpdate, user: CurrentUserDep, db: Db) -> CurrentUser:
    user.language = body.language
    await db.commit()
    return current_user_view(user)


def require_password(user: User, password: str | None, code: str) -> None:
    if not password:
        raise http_error(403, code)
    if not verify_password(user.password_hash, password):
        raise http_error(403, "wrong_password")
