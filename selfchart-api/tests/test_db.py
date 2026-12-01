from datetime import date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import make_engine
from app.models import (
    Analysis,
    ApiKey,
    Base,
    BloodPressureReading,
    Conversation,
    Memory,
    Message,
    Report,
    SettingsAuditEntry,
    Training,
    User,
    UserSession,
)

API_DIR = Path(__file__).resolve().parent.parent


def database_url(tmp_path: Path) -> str:
    return f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def migrated_url(tmp_path, monkeypatch):
    url = database_url(tmp_path)
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")
    return url


@pytest.fixture
async def migrated_engine(migrated_url):
    engine = make_engine(migrated_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(tmp_path):
    engine = make_engine(database_url(tmp_path))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        yield s
    await engine.dispose()


async def add_user(session: AsyncSession, username: str = "a") -> User:
    user = User(username=username, password_hash="x")
    session.add(user)
    await session.commit()
    return user


async def count(session: AsyncSession, model: type[Base]) -> int:
    return await session.scalar(select(func.count()).select_from(model))


async def test_migration_creates_all_model_tables(migrated_engine):
    async with migrated_engine.connect() as connection:
        tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    assert tables - {"alembic_version"} == set(Base.metadata.tables)


async def test_migration_matches_models(migrated_engine):
    async with migrated_engine.connect() as connection:
        diff = await connection.run_sync(
            lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
        )
    assert diff == []


async def test_migration_sets_default_language(migrated_engine):
    async with AsyncSession(migrated_engine) as s:
        await s.execute(text("INSERT INTO users (username, password_hash) VALUES ('a', 'x')"))
        await s.commit()
        assert await s.scalar(select(User.language)) == "et"


async def test_duplicate_username_is_rejected(session):
    await add_user(session, "a")
    session.add(User(username="a", password_hash="y"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_data_for_unknown_user_is_rejected(session):
    session.add(Conversation(user_id=999, title="t"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_deleting_user_removes_their_data(session):
    user = await add_user(session)
    conversation = Conversation(user_id=user.id, title="t")
    session.add(conversation)
    await session.flush()
    session.add_all([
        Message(conversation_id=conversation.id, role="user", content=[{"type": "text", "text": "q"}]),
        UserSession(token_hash="h", user_id=user.id, expires_at=datetime(2030, 1, 1)),
        ApiKey(user_id=user.id, provider="anthropic", api_key="k"),
        SettingsAuditEntry(user_id=user.id, event="api_key_changed", details={}),
        Analysis(
            user_id=user.id,
            original_filename="a.pdf",
            stored_filename="u.pdf",
            media_type="application/pdf",
            study_date=date(2026, 9, 10),
            kind="Vereanalüüs",
        ),
        Report(user_id=user.id, title="t", content="c"),
        Memory(user_id=user.id, name="ravimid.md", content="c"),
        BloodPressureReading(
            user_id=user.id, measured_at=datetime(2026, 11, 29, 8, 0), systolic=120, diastolic=80, pulse=60
        ),
        Training(
            user_id=user.id,
            garmin_activity_id=1,
            started_at=datetime(2026, 11, 29, 7, 0),
            activity_type="running",
            duration_seconds=1800.0,
            raw={},
        ),
    ])
    await session.commit()

    await session.delete(user)
    await session.commit()

    for model in (
        Conversation,
        Message,
        UserSession,
        ApiKey,
        SettingsAuditEntry,
        Analysis,
        Report,
        Memory,
        BloodPressureReading,
        Training,
    ):
        assert await count(session, model) == 0, model.__name__


async def test_deleting_conversation_removes_its_messages(session):
    user = await add_user(session)
    conversation = Conversation(user_id=user.id, title="t")
    session.add(conversation)
    await session.flush()
    session.add(Message(conversation_id=conversation.id, role="assistant", content=[]))
    await session.commit()

    await session.delete(conversation)
    await session.commit()

    assert await count(session, Message) == 0


async def test_message_role_must_be_user_or_assistant(session):
    user = await add_user(session)
    conversation = Conversation(user_id=user.id, title="t")
    session.add(conversation)
    await session.flush()
    session.add(Message(conversation_id=conversation.id, role="system", content=[]))
    with pytest.raises(IntegrityError):
        await session.commit()


@pytest.mark.parametrize("title, content", [("", "c"), ("t", "")])
async def test_report_title_and_content_must_not_be_empty(session, title, content):
    user = await add_user(session)
    session.add(Report(user_id=user.id, title=title, content=content))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_same_api_key_provider_twice_for_same_user_is_rejected(session):
    user = await add_user(session)
    session.add_all([
        ApiKey(user_id=user.id, provider="garmin", api_key="one"),
        ApiKey(user_id=user.id, provider="garmin", api_key="two"),
    ])
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_api_keys_for_different_providers_and_users_are_allowed(session):
    a = await add_user(session, "a")
    b = await add_user(session, "b")
    session.add_all([
        ApiKey(user_id=a.id, provider="anthropic", api_key="a-anthropic"),
        ApiKey(user_id=a.id, provider="garmin", api_key="a-garmin"),
        ApiKey(user_id=b.id, provider="anthropic", api_key="b-anthropic"),
    ])
    await session.commit()
    assert await count(session, ApiKey) == 3


async def test_same_memory_name_twice_for_same_user_is_rejected(session):
    user = await add_user(session)
    session.add(Memory(user_id=user.id, name="ravimid.md", content="one"))
    await session.commit()
    session.expunge_all()
    session.add(Memory(user_id=user.id, name="ravimid.md", content="two"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_same_memory_name_for_different_users_is_allowed(session):
    a = await add_user(session, "a")
    b = await add_user(session, "b")
    session.add_all([
        Memory(user_id=a.id, name="ravimid.md", content="a"),
        Memory(user_id=b.id, name="ravimid.md", content="b"),
    ])
    await session.commit()
    assert await count(session, Memory) == 2


def analysis(user_id: int, stored_filename: str) -> Analysis:
    return Analysis(
        user_id=user_id,
        original_filename="veri.pdf",
        stored_filename=stored_filename,
        media_type="application/pdf",
        study_date=date(2026, 9, 10),
        kind="Vereanalüüs",
    )


async def test_same_analysis_filename_twice_for_same_user_is_rejected(session):
    user = await add_user(session)
    session.add_all([analysis(user.id, "1.pdf"), analysis(user.id, "2.pdf")])
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_same_analysis_filename_for_different_users_is_allowed(session):
    a = await add_user(session, "a")
    b = await add_user(session, "b")
    session.add_all([analysis(a.id, "1.pdf"), analysis(b.id, "2.pdf")])
    await session.commit()
    assert await count(session, Analysis) == 2


async def test_systolic_must_be_above_diastolic(session):
    user = await add_user(session)
    session.add(
        BloodPressureReading(user_id=user.id, measured_at=datetime(2026, 11, 29, 8, 0), systolic=80, diastolic=80, pulse=60)
    )
    with pytest.raises(IntegrityError):
        await session.commit()
