import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import manage
from app.models import User
from app.passwords import hash_password, password_problem, verify_password
from tests.support import create_engine_at

VALID_PASSWORD = "salajane!1"


@pytest.fixture
async def engine(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path.as_posix()}")
    engine = await create_engine_at(path)
    yield engine
    await engine.dispose()


def answer_prompts(monkeypatch, *answers: str) -> None:
    replies = iter(answers)
    monkeypatch.setattr(manage.getpass, "getpass", lambda _prompt: next(replies))


async def users(engine) -> list[User]:
    async with AsyncSession(engine) as session:
        return list(await session.scalars(select(User)))


def test_correct_password_verifies():
    assert verify_password(hash_password(VALID_PASSWORD), VALID_PASSWORD)


def test_wrong_password_does_not_verify():
    assert not verify_password(hash_password(VALID_PASSWORD), "vale!parool")


@pytest.mark.parametrize(
    "password, problem",
    [("lühi!1", "password_too_short"), ("pikkparool1", "password_needs_special"), ("pikk parool 1", "password_needs_special"), (VALID_PASSWORD, None)],
)
def test_password_rules(password, problem):
    assert password_problem(password) == problem


async def test_create_user_stores_verifiable_hash(engine, monkeypatch):
    answer_prompts(monkeypatch, VALID_PASSWORD, VALID_PASSWORD)
    await manage.create_user("alice")
    [user] = await users(engine)
    assert user.username == "alice"
    assert user.language == "et"
    assert user.password_hash != VALID_PASSWORD
    assert verify_password(user.password_hash, VALID_PASSWORD)


@pytest.mark.parametrize("password", ["lühi!1", "pikkparool1"])
async def test_weak_password_is_rejected(engine, monkeypatch, password):
    answer_prompts(monkeypatch, password, password)
    with pytest.raises(SystemExit):
        await manage.create_user("alice")
    assert await users(engine) == []


async def test_mismatched_passwords_are_rejected(engine, monkeypatch):
    answer_prompts(monkeypatch, VALID_PASSWORD, "teine!parool")
    with pytest.raises(SystemExit):
        await manage.create_user("alice")
    assert await users(engine) == []


@pytest.mark.parametrize("second", ["alice", "bob"])
async def test_only_one_user_can_be_created(engine, monkeypatch, second):
    answer_prompts(monkeypatch, VALID_PASSWORD, VALID_PASSWORD, VALID_PASSWORD, VALID_PASSWORD)
    await manage.create_user("alice")
    with pytest.raises(SystemExit, match="one user per installation"):
        await manage.create_user(second)
    assert len(await users(engine)) == 1


async def test_missing_database_url_fails_loudly(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    answer_prompts(monkeypatch, VALID_PASSWORD, VALID_PASSWORD)
    with pytest.raises(ValidationError, match="database_url"):
        await manage.create_user("alice")
