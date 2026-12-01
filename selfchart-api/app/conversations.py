import asyncio
from collections.abc import AsyncIterable, Coroutine
from datetime import date, datetime
from typing import Annotated, Any

import anthropic
from anthropic.types.beta import BetaMessageParam
from fastapi import APIRouter, Depends, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.analyses import user_analyses
from app.blood_pressure import BloodPressureData, ReadingLoader, reading_span, readings_between
from app.api_keys import AnthropicClient
from app.auth import CurrentUserDep
from app.claude import TITLE_MAX_LENGTH, answer_stream, api_error_detail, create_title
from app.db import Db, Sessions
from app.errors import error_detail, http_error
from app.instructions import effective_instructions
from app.memories import MemoryTool
from app.messages import (
    PARAGRAPH_BREAK,
    Content,
    Role,
    content_text,
    is_tool_record,
    modified_memory_file,
    read_blood_pressure_period,
    read_file,
    read_trainings_period,
    text_block,
    unique_names,
)
from app.models import BloodPressureReading, Conversation, Message, Training
from app.trainings import TrainingData, TrainingLoader, training_span, trainings_between

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

_background_tasks: set[asyncio.Task[Any]] = set()


class ConversationSummary(BaseModel):
    id: int
    title: str
    updated_at: datetime


class MessageView(BaseModel):
    role: Role
    text: str
    files: list[str]
    blood_pressure: list[str]
    trainings: list[str]
    memories: list[str]


class ConversationDetail(BaseModel):
    id: int
    title: str
    messages: list[MessageView]


class NewConversation(BaseModel):
    id: int


class Question(BaseModel):
    text: str = Field(min_length=1)


def message_view(message: Message) -> MessageView:
    return MessageView(
        role=message.role,
        text=content_text(message.content),
        files=unique_names(message.content, read_file),
        blood_pressure=unique_names(message.content, read_blood_pressure_period),
        trainings=unique_names(message.content, read_trainings_period),
        memories=unique_names(message.content, modified_memory_file),
    )


async def conversation_messages(db: AsyncSession, conversation_id: int) -> list[MessageView]:
    messages = await db.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id)
    )
    return [view for view in map(message_view, messages) if view.text]


async def add_message(db: AsyncSession, conversation_id: int, role: Role, content: Content) -> int:
    message = Message(conversation_id=conversation_id, role=role, content=content)
    db.add(message)
    await db.flush()
    message_id = message.id
    await db.execute(update(Conversation).where(Conversation.id == conversation_id).values(updated_at=func.now()))
    await db.commit()
    return message_id


async def delete_message(db: AsyncSession, message_id: int) -> None:
    await db.execute(delete(Message).where(Message.id == message_id))
    await db.commit()


async def set_title(db: AsyncSession, conversation_id: int, title: str) -> None:
    await db.execute(update(Conversation).where(Conversation.id == conversation_id).values(title=title))
    await db.commit()


async def owned_conversation(conversation_id: int, user: CurrentUserDep, db: Db) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conversation is None:
        raise http_error(404, "conversation_not_found")
    return conversation


OwnedConversation = Annotated[Conversation, Depends(owned_conversation)]


@router.get("")
async def list_conversations(user: CurrentUserDep, db: Db) -> list[ConversationSummary]:
    conversations = await db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    return [ConversationSummary(id=c.id, title=c.title, updated_at=c.updated_at) for c in conversations]


@router.post("", status_code=201)
async def create_conversation(user: CurrentUserDep, db: Db) -> NewConversation:
    conversation = Conversation(user_id=user.id, title="")
    db.add(conversation)
    await db.commit()
    return NewConversation(id=conversation.id)


@router.get("/{conversation_id}")
async def get_conversation(conversation: OwnedConversation, db: Db) -> ConversationDetail:
    return ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        messages=await conversation_messages(db, conversation.id),
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation: OwnedConversation, db: Db) -> Response:
    await db.delete(conversation)
    await db.commit()
    return Response(status_code=204)


def in_background(work: Coroutine[Any, Any, Any]) -> None:
    task = asyncio.create_task(work)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def save_message(
    sessions: async_sessionmaker[AsyncSession], conversation_id: int, role: Role, content: Content
) -> int:
    async with sessions() as db:
        return await add_message(db, conversation_id, role, content)


async def remove_message(sessions: async_sessionmaker[AsyncSession], message_id: int) -> None:
    async with sessions() as db:
        await delete_message(db, message_id)


async def save_title(sessions: async_sessionmaker[AsyncSession], conversation_id: int, title: str) -> None:
    async with sessions() as db:
        await set_title(db, conversation_id, title)


def blood_pressure_loader(sessions: async_sessionmaker[AsyncSession], user_id: int) -> ReadingLoader:
    async def load(from_date: date, to_date: date, limit: int) -> list[BloodPressureReading]:
        async with sessions() as db:
            return await readings_between(db, user_id, from_date, to_date, limit)

    return load


def trainings_loader(sessions: async_sessionmaker[AsyncSession], user_id: int) -> TrainingLoader:
    async def load(from_date: date, to_date: date, limit: int) -> list[Training]:
        async with sessions() as db:
            return await trainings_between(db, user_id, from_date, to_date, limit)

    return load


def error_event(detail: dict[str, Any]) -> ServerSentEvent:
    return ServerSentEvent(event="error", data=detail)


@router.post("/{conversation_id}/messages", response_class=EventSourceResponse)
async def ask(
    question: Question,
    conversation: OwnedConversation,
    user: CurrentUserDep,
    client: AnthropicClient,
    sessions: Sessions,
) -> AsyncIterable[ServerSentEvent]:
    conversation_id = conversation.id
    async with sessions() as db:
        history: list[BetaMessageParam] = [
            {"role": view.role, "content": view.text} for view in await conversation_messages(db, conversation_id)
        ]
        analyses = await user_analyses(db, user.id)
        span = await reading_span(db, user.id)
        exercise = await training_span(db, user.id)
    blood_pressure = BloodPressureData(span, blood_pressure_loader(sessions, user.id)) if span else None
    trainings = TrainingData(exercise, trainings_loader(sessions, user.id)) if exercise else None
    question_id = await save_message(sessions, conversation_id, "user", text_block(question.text))

    title_task = None
    if not history:
        await save_title(sessions, conversation_id, question.text[:TITLE_MAX_LENGTH])
        title_task = asyncio.create_task(create_title(client, question.text))

    parts: list[str] = []
    blocks: Content = []
    stop_reason = None
    settled = False
    try:
        try:
            async for stream in answer_stream(
                client,
                effective_instructions(user),
                analyses,
                blood_pressure,
                trainings,
                MemoryTool(sessions, user.id),
                [*history, {"role": "user", "content": question.text}],
                date.today(),
            ):
                async for event in stream:
                    if event.type == "content_block_start":
                        if event.content_block.type == "text" and parts:
                            parts.append(PARAGRAPH_BREAK)
                            yield ServerSentEvent(event="text", data=PARAGRAPH_BREAK)
                    elif event.type == "text":
                        parts.append(event.text)
                        yield ServerSentEvent(event="text", data=event.text)
                    elif event.type == "content_block_stop":
                        block = event.content_block.model_dump()
                        if filename := read_file(block):
                            yield ServerSentEvent(event="file", data=filename)
                        elif period := read_blood_pressure_period(block):
                            yield ServerSentEvent(event="blood_pressure", data=period)
                        elif period := read_trainings_period(block):
                            yield ServerSentEvent(event="trainings", data=period)
                        elif memory_file := modified_memory_file(block):
                            yield ServerSentEvent(event="memory", data=memory_file)
                message = await stream.get_final_message()
                stop_reason = message.stop_reason
                blocks.extend(block.model_dump(mode="json", exclude_none=True) for block in message.content)
        except anthropic.APIError as error:
            await remove_message(sessions, question_id)
            settled = True
            yield error_event(api_error_detail(error))
            return

        if stop_reason == "refusal":
            await remove_message(sessions, question_id)
            settled = True
            yield error_event(error_detail("claude_refused"))
            return

        await save_message(sessions, conversation_id, "assistant", blocks)
        settled = True

        if title_task and (title := await title_task):
            await save_title(sessions, conversation_id, title)
            yield ServerSentEvent(event="title", data=title)

        if stop_reason == "max_tokens":
            yield error_event(error_detail("claude_max_tokens"))
        else:
            yield ServerSentEvent(event="done")
    finally:
        if title_task and not title_task.done():
            title_task.cancel()
        if not settled:
            if parts:
                tool_blocks = [block for block in blocks if is_tool_record(block)]
                partial = [*tool_blocks, *text_block("".join(parts))]
                in_background(save_message(sessions, conversation_id, "assistant", partial))
            else:
                in_background(remove_message(sessions, question_id))
