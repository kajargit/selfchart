import os

for name, value in {
    "DATABASE_URL": "sqlite+aiosqlite://",
    "SESSION_COOKIE_SECURE": "false",
}.items():
    os.environ.setdefault(name, value)

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app import auth
from app.config import get_settings
from app.models import User
from app.passwords import hash_password
from tests.support import TEST_PASSWORD, TEST_USERNAME, Clock, auth_app, client_for, create_engine_at


@pytest.fixture(autouse=True)
def files_dir(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "files"
    path.mkdir()
    monkeypatch.setenv("FILES_DIR", str(path))
    return path


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def clock(monkeypatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(auth, "utcnow", lambda: clock.now)
    return clock


@pytest.fixture
async def empty_engine(tmp_path) -> AsyncIterator[AsyncEngine]:
    engine = await create_engine_at(tmp_path / "empty.db")
    yield engine
    await engine.dispose()


@pytest.fixture
async def engine(tmp_path) -> AsyncIterator[AsyncEngine]:
    engine = await create_engine_at(tmp_path / "test.db")
    async with AsyncSession(engine) as session:
        session.add(User(username=TEST_USERNAME, password_hash=hash_password(TEST_PASSWORD)))
        await session.commit()
    yield engine
    await engine.dispose()


@pytest.fixture
async def client(engine, clock) -> AsyncIterator[AsyncClient]:
    async with client_for(auth_app(engine)) as client:
        yield client


@pytest.fixture
async def empty_client(empty_engine, clock) -> AsyncIterator[AsyncClient]:
    async with client_for(auth_app(empty_engine)) as client:
        yield client
