import hashlib
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.models import User, UserSession
from tests.support import START, TEST_PASSWORD, TEST_USERNAME


async def login(client: AsyncClient, username: str = TEST_USERNAME, password: str = TEST_PASSWORD):
    return await client.post("/api/auth/login", json={"username": username, "password": password})


async def setup(client: AsyncClient, username: str = "omanik", password: str = TEST_PASSWORD, language: str = "en"):
    return await client.post(
        "/api/auth/setup", json={"username": username, "password": password, "language": language}
    )


async def sessions(engine: AsyncEngine) -> list[UserSession]:
    async with AsyncSession(engine) as session:
        return list(await session.scalars(select(UserSession)))


async def user_count(engine: AsyncEngine) -> int:
    async with AsyncSession(engine) as session:
        return await session.scalar(select(func.count()).select_from(User))


async def test_login_sets_httponly_session_cookie(client):
    response = await login(client)
    assert response.status_code == 200
    assert response.json()["username"] == TEST_USERNAME
    cookie_header = response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "max-age=3600" in cookie_header
    assert "secure" not in cookie_header
    assert (await client.get("/api/auth/me")).json()["username"] == TEST_USERNAME


async def test_cookie_is_secure_when_configured(client, monkeypatch):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    response = await login(client)
    assert "secure" in response.headers["set-cookie"].lower()


async def test_language_defaults_to_estonian(client):
    assert (await login(client)).json()["language"] == "et"
    assert (await client.get("/api/auth/me")).json()["language"] == "et"


async def test_language_can_be_changed(client):
    await login(client)
    response = await client.put("/api/auth/me/language", json={"language": "en"})
    assert response.status_code == 200
    assert response.json()["language"] == "en"
    assert (await client.get("/api/auth/me")).json()["language"] == "en"


@pytest.mark.parametrize("language", ["de", "", "EN", None])
async def test_unsupported_language_is_rejected(client, language):
    await login(client)
    assert (await client.put("/api/auth/me/language", json={"language": language})).status_code == 422
    assert (await client.get("/api/auth/me")).json()["language"] == "et"


async def test_language_change_requires_login(client):
    assert (await client.put("/api/auth/me/language", json={"language": "en"})).status_code == 401


async def test_session_token_is_stored_only_as_hash(client, engine):
    await login(client)
    token = client.cookies["session"]
    [stored] = await sessions(engine)
    assert stored.token_hash != token
    assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()


@pytest.mark.parametrize("username, password", [(TEST_USERNAME, "vale!parool"), ("olematu", TEST_PASSWORD)])
async def test_failed_login_gives_same_error_and_no_cookie(client, engine, username, password):
    response = await login(client, username, password)
    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "invalid_credentials", "params": {}}
    assert "set-cookie" not in response.headers
    assert await sessions(engine) == []


async def test_too_long_password_is_rejected_before_hashing(client):
    assert (await login(client, password="x" * 201)).status_code == 422


async def test_me_without_cookie_is_unauthorized(client):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["detail"] == {"code": "not_logged_in", "params": {}}


async def test_me_with_unknown_token_is_unauthorized(client):
    client.cookies.set("session", "olematu-token")
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_session_expires_after_idle_timeout(client, clock):
    await login(client)
    clock.advance(timedelta(minutes=61))
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_activity_extends_session(client, clock, engine):
    await login(client)
    clock.advance(timedelta(minutes=50))
    assert (await client.get("/api/auth/me")).status_code == 200
    clock.advance(timedelta(minutes=50))
    response = await client.get("/api/auth/me")
    assert response.status_code == 200
    assert "max-age=3600" in response.headers["set-cookie"].lower()
    [stored] = await sessions(engine)
    assert stored.expires_at == clock.now + timedelta(hours=1)


async def test_session_is_not_rewritten_within_refresh_interval(client, clock, engine):
    await login(client)
    [before] = await sessions(engine)
    clock.advance(timedelta(minutes=2))
    response = await client.get("/api/auth/me")
    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    [after] = await sessions(engine)
    assert after.expires_at == before.expires_at


async def test_session_ends_at_max_age_despite_activity(client, clock):
    await login(client)
    max_end = START + timedelta(days=3)
    while clock.now + timedelta(minutes=50) < max_end:
        clock.advance(timedelta(minutes=50))
        assert (await client.get("/api/auth/me")).status_code == 200
    clock.now = max_end
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_logout_deletes_session_and_cookie(client, engine):
    await login(client)
    response = await client.post("/api/auth/logout")
    assert response.status_code == 204
    assert await sessions(engine) == []
    assert "session" not in client.cookies
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_login_removes_users_expired_sessions(client, engine):
    async with AsyncSession(engine) as session:
        user_id = await session.scalar(select(User.id))
        session.add(UserSession(
            token_hash="vana",
            user_id=user_id,
            created_at=START - timedelta(days=5),
            expires_at=START - timedelta(days=4),
        ))
        await session.commit()
    await login(client)
    stored = await sessions(engine)
    assert len(stored) == 1
    assert stored[0].token_hash != "vana"


async def test_empty_database_needs_setup(empty_client):
    assert (await empty_client.get("/api/auth/setup")).json() == {"needs_setup": True}


async def test_setup_creates_user_and_signs_in(empty_client):
    response = await setup(empty_client)
    assert response.status_code == 201
    assert (response.json()["username"], response.json()["language"]) == ("omanik", "en")
    assert (await empty_client.get("/api/auth/me")).json()["username"] == "omanik"
    assert (await empty_client.get("/api/auth/setup")).json() == {"needs_setup": False}


async def test_setup_is_refused_once_a_user_exists(empty_client, empty_engine):
    assert (await setup(empty_client)).status_code == 201
    response = await setup(empty_client, username="bob")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "setup_done"
    assert await user_count(empty_engine) == 1


async def test_existing_installation_does_not_need_setup(client):
    assert (await client.get("/api/auth/setup")).json() == {"needs_setup": False}
    assert (await setup(client, username="sissetungija")).status_code == 409


@pytest.mark.parametrize("password, code", [("lühike!", "password_too_short"), ("pikkparool1", "password_needs_special")])
async def test_setup_rejects_weak_password(empty_client, password, code):
    response = await setup(empty_client, password=password)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == code
    assert (await empty_client.get("/api/auth/setup")).json() == {"needs_setup": True}


@pytest.mark.parametrize("username", ["", " omanik", "omanik ", "x" * 51])
async def test_setup_rejects_invalid_username(empty_client, username):
    assert (await setup(empty_client, username=username)).status_code == 422
