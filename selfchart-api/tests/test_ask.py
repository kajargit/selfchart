import asyncio
import json
from collections.abc import AsyncIterator
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app import conversations
from app.api_keys import anthropic_client
from app.conversations import Question
from app.instructions import DEFAULT_INSTRUCTIONS
from app.models import BloodPressureReading, Message, Training, User
from tests.support import TEST_USERNAME, add_user, app_with, logged_in_client

FAKE_CLIENT = object()
READ_BLOCK = {"type": "tool_use", "id": "t1", "name": "read_analysis", "input": {"filename": "veri.pdf"}}
BLOOD_PRESSURE_BLOCK = {
    "type": "tool_use",
    "id": "t3",
    "name": "read_blood_pressure",
    "input": {"from_date": "2026-11-01", "to_date": "2026-11-28"},
}
TRAININGS_BLOCK = {
    "type": "tool_use",
    "id": "t4",
    "name": "read_trainings",
    "input": {"from_date": "2026-10-01", "to_date": "2026-11-28"},
}
MEMORY_BLOCK = {"type": "tool_use", "id": "t2", "name": "memory", "input": {"command": "create", "path": "/memories/ravimid.md"}}


class Block:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.type = data["type"]

    def model_dump(self, **kwargs) -> dict[str, Any]:
        return self.data


def start(block_type: str) -> SimpleNamespace:
    return SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type=block_type))


def text(value: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=value)


def stop(data: dict[str, Any]) -> SimpleNamespace:
    return SimpleNamespace(type="content_block_stop", content_block=Block(data))


class FakeStream:
    def __init__(self, events: list, content: list[dict[str, Any]], stop_reason: str = "end_turn", error: Exception | None = None) -> None:
        self.events = events
        self.content = content
        self.stop_reason = stop_reason
        self.error = error

    async def _events(self):
        for event in self.events:
            yield event
        if self.error:
            raise self.error

    def __aiter__(self):
        return self._events()

    async def get_final_message(self) -> SimpleNamespace:
        return SimpleNamespace(stop_reason=self.stop_reason, content=[Block(c) for c in self.content])


TOOL_TURN = FakeStream(
    [
        start("tool_use"),
        stop(READ_BLOCK),
        start("tool_use"),
        stop(BLOOD_PRESSURE_BLOCK),
        start("tool_use"),
        stop(TRAININGS_BLOCK),
        start("tool_use"),
        stop(MEMORY_BLOCK),
    ],
    [READ_BLOCK, BLOOD_PRESSURE_BLOCK, TRAININGS_BLOCK, MEMORY_BLOCK],
    stop_reason="tool_use",
)


def answer_turn(stop_reason: str = "end_turn") -> FakeStream:
    return FakeStream(
        [start("text"), text("Esimene."), start("text"), text("Teine.")],
        [{"type": "text", "text": "Esimene."}, {"type": "text", "text": "Teine."}],
        stop_reason=stop_reason,
    )


class Runner:
    def __init__(self, monkeypatch, *streams: FakeStream) -> None:
        self.streams = streams
        self.calls: list[dict[str, Any]] = []
        monkeypatch.setattr(conversations, "answer_stream", self)

    def __call__(self, client, instructions, analyses, blood_pressure, trainings, memory_tool, messages, today):
        self.calls.append(
            {
                "client": client,
                "instructions": instructions,
                "messages": messages,
                "analyses": analyses,
                "blood_pressure": blood_pressure,
                "trainings": trainings,
            }
        )
        return self._streams()

    async def _streams(self):
        for stream in self.streams:
            yield stream


@pytest.fixture
def titles(monkeypatch) -> list[str]:
    asked = []

    async def fake_title(client, question: str) -> str | None:
        asked.append(question)
        return "Vere pealkiri"

    monkeypatch.setattr(conversations, "create_title", fake_title)
    return asked


def protected_app(engine: AsyncEngine):
    app = app_with(engine, conversations.router)
    app.dependency_overrides[anthropic_client] = lambda: FAKE_CLIENT
    return app


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(protected_app(engine)) as client:
        yield client


async def create(client: AsyncClient) -> int:
    return (await client.post("/api/conversations")).json()["id"]


def sse_events(body: str) -> list[tuple[str, Any]]:
    events = []
    for chunk in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in chunk.splitlines() if not line.startswith(":") and ": " in line)
        events.append((fields.get("event"), json.loads(fields["data"]) if "data" in fields else None))
    return events


async def ask(client: AsyncClient, conversation_id: int, question: str = "Kuidas mu veri on?") -> list[tuple[str, Any]]:
    response = await client.post(f"/api/conversations/{conversation_id}/messages", json={"text": question})
    assert response.status_code == 200, response.text
    return sse_events(response.text)


async def stored_messages(engine: AsyncEngine) -> list[tuple[str, list]]:
    async with AsyncSession(engine) as db:
        return [(m.role, m.content) for m in await db.scalars(select(Message).order_by(Message.id))]


async def test_answer_is_streamed_and_saved(client, engine, monkeypatch, titles):
    runner = Runner(monkeypatch, TOOL_TURN, answer_turn())
    conversation_id = await create(client)

    events = await ask(client, conversation_id)

    assert events == [
        ("file", "veri.pdf"),
        ("blood_pressure", "2026-11-01/2026-11-28"),
        ("trainings", "2026-10-01/2026-11-28"),
        ("memory", "ravimid.md"),
        ("text", "Esimene."),
        ("text", "\n\n"),
        ("text", "Teine."),
        ("title", "Vere pealkiri"),
        ("done", None),
    ]
    [call] = runner.calls
    assert call["client"] is FAKE_CLIENT
    assert call["instructions"] == DEFAULT_INSTRUCTIONS["et"]
    assert call["messages"] == [{"role": "user", "content": "Kuidas mu veri on?"}]
    assert titles == ["Kuidas mu veri on?"]
    detail = (await client.get(f"/api/conversations/{conversation_id}")).json()
    assert detail["title"] == "Vere pealkiri"
    assert detail["messages"] == [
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
            "text": "Esimene.\n\nTeine.",
            "files": ["veri.pdf"],
            "blood_pressure": ["2026-11-01/2026-11-28"],
            "trainings": ["2026-10-01/2026-11-28"],
            "memories": ["ravimid.md"],
        },
    ]


async def test_follow_up_sends_text_history_and_keeps_title(client, monkeypatch, titles):
    Runner(monkeypatch, TOOL_TURN, answer_turn())
    conversation_id = await create(client)
    await ask(client, conversation_id)
    runner = Runner(monkeypatch, answer_turn())

    events = await ask(client, conversation_id, "Aga kolesterool?")

    assert ("title", "Vere pealkiri") not in events
    assert events[-1] == ("done", None)
    assert titles == ["Kuidas mu veri on?"]
    assert runner.calls[0]["messages"] == [
        {"role": "user", "content": "Kuidas mu veri on?"},
        {"role": "assistant", "content": "Esimene.\n\nTeine."},
        {"role": "user", "content": "Aga kolesterool?"},
    ]


async def test_custom_instructions_are_used(client, engine, monkeypatch, titles):
    async with AsyncSession(engine) as db:
        user = await db.scalar(select(User).where(User.username == TEST_USERNAME))
        user.assistant_instructions = "Vasta lühidalt."
        await db.commit()
    runner = Runner(monkeypatch, answer_turn())
    await ask(client, await create(client))
    assert runner.calls[0]["instructions"] == "Vasta lühidalt."


def rate_limit_error() -> anthropic.RateLimitError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.RateLimitError("x", response=httpx2.Response(429, request=request), body=None)


async def test_api_error_removes_question(client, engine, monkeypatch, titles):
    Runner(monkeypatch, FakeStream([start("text"), text("Osa")], [], error=rate_limit_error()))
    events = await ask(client, await create(client))
    assert events[-1] == ("error", {"code": "claude_rate_limited", "params": {}})
    assert await stored_messages(engine) == []


async def test_refusal_removes_question(client, engine, monkeypatch, titles):
    Runner(monkeypatch, FakeStream([], [], stop_reason="refusal"))
    events = await ask(client, await create(client))
    assert events == [("error", {"code": "claude_refused", "params": {}})]
    assert await stored_messages(engine) == []


async def test_cut_off_answer_is_saved_with_error(client, engine, monkeypatch, titles):
    Runner(monkeypatch, answer_turn(stop_reason="max_tokens"))
    events = await ask(client, await create(client))
    assert events[-1] == ("error", {"code": "claude_max_tokens", "params": {}})
    assert [role for role, _ in await stored_messages(engine)] == ["user", "assistant"]


async def test_missing_title_keeps_question_as_title(client, monkeypatch):
    async def no_title(client, question):
        return None

    monkeypatch.setattr(conversations, "create_title", no_title)
    Runner(monkeypatch, answer_turn())
    conversation_id = await create(client)
    events = await ask(client, conversation_id, "x" * 100)
    assert [name for name, _ in events if name == "title"] == []
    assert (await client.get(f"/api/conversations/{conversation_id}")).json()["title"] == "x" * 80


async def add_reading(engine: AsyncEngine, username: str, measured_at: datetime) -> None:
    async with AsyncSession(engine) as db:
        user_id = await db.scalar(select(User.id).where(User.username == username))
        db.add(
            BloodPressureReading(user_id=user_id, measured_at=measured_at, systolic=128, diastolic=84, pulse=66)
        )
        await db.commit()


async def test_without_readings_blood_pressure_is_not_offered(client, monkeypatch, titles):
    runner = Runner(monkeypatch, answer_turn())
    await ask(client, await create(client))
    assert runner.calls[0]["blood_pressure"] is None


async def test_own_readings_are_offered_to_claude(client, engine, monkeypatch, titles):
    await add_user(engine, "bob")
    await add_reading(engine, TEST_USERNAME, datetime(2026, 11, 1, 7, 0))
    await add_reading(engine, TEST_USERNAME, datetime(2026, 11, 28, 21, 0))
    await add_reading(engine, "bob", datetime(2026, 11, 28, 8, 0))
    runner = Runner(monkeypatch, answer_turn())
    await ask(client, await create(client))

    blood_pressure = runner.calls[0]["blood_pressure"]
    assert (blood_pressure.span.count, blood_pressure.span.first, blood_pressure.span.last) == (
        2,
        datetime(2026, 11, 1, 7, 0),
        datetime(2026, 11, 28, 21, 0),
    )
    readings = await blood_pressure.load(date(2026, 11, 28), date(2026, 11, 28), 10)
    assert [r.measured_at for r in readings] == [datetime(2026, 11, 28, 21, 0)]


async def add_training(engine: AsyncEngine, username: str, activity_id: int, started_at: datetime) -> None:
    async with AsyncSession(engine) as db:
        user_id = await db.scalar(select(User.id).where(User.username == username))
        db.add(
            Training(
                user_id=user_id,
                garmin_activity_id=activity_id,
                started_at=started_at,
                activity_type="running",
                duration_seconds=1800.0,
                raw={},
            )
        )
        await db.commit()


async def test_without_trainings_they_are_not_offered(client, monkeypatch, titles):
    runner = Runner(monkeypatch, answer_turn())
    await ask(client, await create(client))
    assert runner.calls[0]["trainings"] is None


async def test_own_trainings_are_offered_to_claude(client, engine, monkeypatch, titles):
    await add_user(engine, "bob")
    await add_training(engine, TEST_USERNAME, 1, datetime(2026, 10, 1, 7, 0))
    await add_training(engine, TEST_USERNAME, 2, datetime(2026, 11, 28, 18, 0))
    await add_training(engine, "bob", 3, datetime(2026, 11, 28, 8, 0))
    runner = Runner(monkeypatch, answer_turn())
    await ask(client, await create(client))

    trainings = runner.calls[0]["trainings"]
    assert (trainings.span.count, trainings.span.first, trainings.span.last) == (
        2,
        datetime(2026, 10, 1, 7, 0),
        datetime(2026, 11, 28, 18, 0),
    )
    found = await trainings.load(date(2026, 11, 28), date(2026, 11, 28), 10)
    assert [training.garmin_activity_id for training in found] == [2]


async def test_checks_happen_before_stream(engine, monkeypatch, titles):
    runner = Runner(monkeypatch, answer_turn())
    await add_user(engine, "bob")
    async with logged_in_client(protected_app(engine)) as alice:
        conversation_id = await create(alice)
        assert (await alice.post(f"/api/conversations/{conversation_id}/messages", json={"text": ""})).status_code == 422
        async with logged_in_client(protected_app(engine), "bob") as bob:
            response = await bob.post(f"/api/conversations/{conversation_id}/messages", json={"text": "q"})
            assert response.status_code == 404
    async with logged_in_client(app_with(engine, conversations.router)) as without_key:
        response = await without_key.post(f"/api/conversations/{conversation_id}/messages", json={"text": "q"})
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "api_key_missing"
    assert runner.calls == []
    assert await stored_messages(engine) == []


async def disconnect_after(engine: AsyncEngine, monkeypatch, events_before_disconnect: int, *streams: FakeStream) -> None:
    Runner(monkeypatch, *streams)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        user = await db.scalar(select(User).where(User.username == TEST_USERNAME))
        conversation = conversations.Conversation(user_id=user.id, title="t")
        db.add(conversation)
        await db.commit()
    generator = conversations.ask(Question(text="q"), conversation, user, FAKE_CLIENT, sessions)
    for _ in range(events_before_disconnect):
        await anext(generator)
    await generator.aclose()
    await asyncio.gather(*conversations._background_tasks)


async def test_disconnect_saves_partial_answer_with_tools(engine, monkeypatch, titles):
    await disconnect_after(engine, monkeypatch, 5, TOOL_TURN, answer_turn())
    [question, answer] = await stored_messages(engine)
    assert question == ("user", [{"type": "text", "text": "q"}])
    assert answer == (
        "assistant",
        [READ_BLOCK, BLOOD_PRESSURE_BLOCK, TRAININGS_BLOCK, MEMORY_BLOCK, {"type": "text", "text": "Esimene."}],
    )


async def test_disconnect_before_text_removes_question(engine, monkeypatch, titles):
    await disconnect_after(engine, monkeypatch, 1, TOOL_TURN, answer_turn())
    assert await stored_messages(engine) == []
