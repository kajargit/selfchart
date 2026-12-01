from collections.abc import AsyncIterator
from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app import conversations
from app.conversations import add_message, delete_message, set_title
from app.messages import text_block
from app.models import Conversation, Message
from tests.support import add_user, app_with, logged_in_client

PAST = datetime(2026, 1, 1, 12, 0, 0)

ASSISTANT_CONTENT = [
    {"type": "tool_use", "id": "t1", "name": "read_analysis", "input": {"filename": "veri.pdf"}},
    {"type": "tool_use", "id": "t2", "name": "read_analysis", "input": {"filename": "veri.pdf"}},
    {"type": "tool_use", "id": "t5", "name": "read_blood_pressure", "input": {"from_date": "2026-11-01", "to_date": "2026-11-28"}},
    {"type": "tool_use", "id": "t6", "name": "read_trainings", "input": {"from_date": "2026-10-01", "to_date": "2026-11-28"}},
    {"type": "tool_use", "id": "t3", "name": "memory", "input": {"command": "view", "path": "/memories"}},
    {"type": "tool_use", "id": "t4", "name": "memory", "input": {"command": "create", "path": "/memories/medications.md"}},
    {"type": "text", "text": "Esimene lõik."},
    {"type": "text", "text": "Teine lõik."},
]


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, conversations.router)) as client:
        yield client


@pytest.fixture
async def other_client(engine) -> AsyncIterator[AsyncClient]:
    await add_user(engine, "bob")
    async with logged_in_client(app_with(engine, conversations.router), "bob") as client:
        yield client


async def create(client: AsyncClient) -> int:
    response = await client.post("/api/conversations")
    assert response.status_code == 201
    return response.json()["id"]


async def set_updated_at(engine: AsyncEngine, conversation_id: int, value: datetime) -> None:
    async with AsyncSession(engine) as db:
        await db.execute(update(Conversation).where(Conversation.id == conversation_id).values(updated_at=value))
        await db.commit()


async def updated_at(engine: AsyncEngine, conversation_id: int) -> datetime:
    async with AsyncSession(engine) as db:
        return await db.scalar(select(Conversation.updated_at).where(Conversation.id == conversation_id))


async def message_count(engine: AsyncEngine) -> int:
    async with AsyncSession(engine) as db:
        return await db.scalar(select(func.count()).select_from(Message))


async def test_new_conversation_is_empty_and_untitled(client):
    conversation_id = await create(client)
    response = await client.get(f"/api/conversations/{conversation_id}")
    assert response.status_code == 200
    assert response.json() == {"id": conversation_id, "title": "", "messages": []}


async def test_conversations_are_listed_by_last_change(client, engine):
    older = await create(client)
    newer = await create(client)
    await set_updated_at(engine, older, datetime(2026, 2, 1))
    await set_updated_at(engine, newer, datetime(2026, 1, 1))
    listed = (await client.get("/api/conversations")).json()
    assert [item["id"] for item in listed] == [older, newer]
    assert set(listed[0]) == {"id", "title", "updated_at"}


async def test_messages_show_text_read_files_and_modified_memories(client, engine):
    conversation_id = await create(client)
    async with AsyncSession(engine) as db:
        await add_message(db, conversation_id, "user", text_block("Kuidas mu veri on?"))
        await add_message(db, conversation_id, "assistant", [ASSISTANT_CONTENT[0]])
        await add_message(db, conversation_id, "assistant", ASSISTANT_CONTENT)

    messages = (await client.get(f"/api/conversations/{conversation_id}")).json()["messages"]

    assert messages == [
        {
            "role": "user",
            "text": "Kuidas mu veri on?",
            "files": [],
            "blood_pressure": [],
            "trainings": [],
            "memories": [],
        },
        {
            "role": "assistant",
            "text": "Esimene lõik.\n\nTeine lõik.",
            "files": ["veri.pdf"],
            "blood_pressure": ["2026-11-01/2026-11-28"],
            "trainings": ["2026-10-01/2026-11-28"],
            "memories": ["medications.md"],
        },
    ]


async def test_adding_message_marks_conversation_changed(client, engine):
    conversation_id = await create(client)
    await set_updated_at(engine, conversation_id, PAST)
    async with AsyncSession(engine) as db:
        await add_message(db, conversation_id, "user", text_block("q"))
    assert await updated_at(engine, conversation_id) > PAST


async def test_deleted_message_disappears(client, engine):
    conversation_id = await create(client)
    async with AsyncSession(engine) as db:
        message_id = await add_message(db, conversation_id, "user", text_block("q"))
        await delete_message(db, message_id)
    assert (await client.get(f"/api/conversations/{conversation_id}")).json()["messages"] == []


async def test_title_can_be_set(client, engine):
    conversation_id = await create(client)
    async with AsyncSession(engine) as db:
        await set_title(db, conversation_id, "Vereanalüüs")
    assert (await client.get(f"/api/conversations/{conversation_id}")).json()["title"] == "Vereanalüüs"


async def test_deleting_conversation_removes_its_messages(client, engine):
    conversation_id = await create(client)
    async with AsyncSession(engine) as db:
        await add_message(db, conversation_id, "user", text_block("q"))
    assert (await client.delete(f"/api/conversations/{conversation_id}")).status_code == 204
    response = await client.get(f"/api/conversations/{conversation_id}")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "conversation_not_found", "params": {}}
    assert await message_count(engine) == 0


async def test_unknown_conversation_is_not_found(client):
    assert (await client.get("/api/conversations/999")).status_code == 404
    assert (await client.delete("/api/conversations/999")).status_code == 404


async def test_other_users_conversations_are_invisible(client, other_client):
    conversation_id = await create(client)
    assert (await other_client.get("/api/conversations")).json() == []
    assert (await other_client.get(f"/api/conversations/{conversation_id}")).status_code == 404
    assert (await other_client.delete(f"/api/conversations/{conversation_id}")).status_code == 404
    assert (await client.get(f"/api/conversations/{conversation_id}")).status_code == 200
