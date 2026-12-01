import asyncio
import re
from datetime import datetime
from typing import Annotated

from anthropic.lib.tools import BetaAsyncAbstractMemoryTool, ToolError
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import CurrentUserDep
from app.db import Db
from app.errors import http_error
from app.models import Memory

MEMORY_ROOT = "/memories"
MEMORY_TOOL = "memory"
MODIFYING_COMMANDS = {"create", "str_replace", "insert", "delete", "rename"}
FILE_MAX_LENGTH = 20000
NAME_PATTERN = re.compile(r"[^\W_][\w\-. ]{0,99}")
LINE_NUMBER_WIDTH = 6

router = APIRouter(prefix="/api/memories", tags=["memories"])

_write_lock = asyncio.Lock()


class MemoryFile(BaseModel):
    name: str
    size: int
    updated_at: datetime


class MemoryFileContent(MemoryFile):
    content: str


class MemoryUpdate(BaseModel):
    content: Annotated[str, StringConstraints(max_length=FILE_MAX_LENGTH)]


def file_name(path: str) -> str:
    prefix = MEMORY_ROOT + "/"
    name = path.removeprefix(prefix) if path.startswith(prefix) else None
    if name is None or not NAME_PATTERN.fullmatch(name) or name.endswith("."):
        raise ToolError(
            f"Invalid path {path}. Use a file directly in {MEMORY_ROOT}, e.g. {MEMORY_ROOT}/medications.md "
            "(subdirectories are not supported)."
        )
    return name


def is_root(path: str) -> bool:
    return path.rstrip("/") == MEMORY_ROOT


def check_length(path: str, content: str) -> None:
    if len(content) > FILE_MAX_LENGTH:
        raise ToolError(
            f"File {path} would become too long ({len(content)} characters, allowed {FILE_MAX_LENGTH}). "
            "Summarize the content or split it into several files."
        )


def readable_size(size: int) -> str:
    if size < 1024:
        return f"{size}B"
    return f"{size / 1024:.1f}K"


def with_line_numbers(content: str, start: int = 1) -> str:
    return "\n".join(
        f"{str(number).rjust(LINE_NUMBER_WIDTH)}\t{line}"
        for number, line in enumerate(content.split("\n"), start=start)
    )


def missing_path(path: str) -> ToolError:
    return ToolError(f"The path {path} does not exist. Please provide a valid path.")


class MemoryTool(BetaAsyncAbstractMemoryTool):
    def __init__(self, sessions: async_sessionmaker[AsyncSession], user_id: int) -> None:
        super().__init__()
        self.sessions = sessions
        self.user_id = user_id

    def owned(self, name: str) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
        return (Memory.user_id == self.user_id, Memory.name == name)

    async def read(self, db: AsyncSession, path: str) -> str:
        content = await db.scalar(select(Memory.content).where(*self.owned(file_name(path))))
        if content is None:
            raise missing_path(path)
        return content

    async def write(self, db: AsyncSession, path: str, content: str) -> None:
        check_length(path, content)
        statement = insert(Memory).values(user_id=self.user_id, name=file_name(path), content=content)
        await db.execute(
            statement.on_conflict_do_update(
                index_elements=[Memory.user_id, Memory.name],
                set_={"content": statement.excluded.content, "updated_at": func.now()},
            )
        )
        await db.commit()

    async def view(self, command: BetaMemoryTool20250818ViewCommand) -> str:
        if is_root(command.path):
            return await self.directory_listing()

        async with self.sessions() as db:
            content = await self.read(db, command.path)
        start = 1
        if command.view_range and len(command.view_range) == 2:
            lines = content.split("\n")
            start = max(1, command.view_range[0])
            end = len(lines) if command.view_range[1] == -1 else command.view_range[1]
            content = "\n".join(lines[start - 1 : end])
        return f"Here's the content of {command.path} with line numbers:\n{with_line_numbers(content, start)}"

    async def directory_listing(self) -> str:
        async with self.sessions() as db:
            rows = (
                await db.execute(
                    select(Memory.name, Memory.content).where(Memory.user_id == self.user_id).order_by(Memory.name)
                )
            ).all()
        sizes = [(name, len(content.encode())) for name, content in rows]
        total = sum(size for _, size in sizes)
        listing = [f"{readable_size(total)}\t{MEMORY_ROOT}"] + [
            f"{readable_size(size)}\t{MEMORY_ROOT}/{name}" for name, size in sizes
        ]
        return (
            f"Here're the files and directories up to 2 levels deep in {MEMORY_ROOT}, "
            "excluding hidden items:\n" + "\n".join(listing)
        )

    async def create(self, command: BetaMemoryTool20250818CreateCommand) -> str:
        async with _write_lock, self.sessions() as db:
            await self.write(db, command.path, command.file_text)
        return f"File created successfully at: {command.path}"

    async def str_replace(self, command: BetaMemoryTool20250818StrReplaceCommand) -> str:
        new = getattr(command, "new_str", None) or ""
        async with _write_lock, self.sessions() as db:
            content = await self.read(db, command.path)
            occurrences = content.count(command.old_str)
            if occurrences == 0:
                raise ToolError(
                    f"No replacement was performed, old_str `{command.old_str}` did not appear "
                    f"verbatim in {command.path}."
                )
            if occurrences > 1:
                raise ToolError(
                    f"No replacement was performed. Multiple occurrences of old_str "
                    f"`{command.old_str}` in {command.path}. Please ensure it is unique"
                )
            await self.write(db, command.path, content.replace(command.old_str, new))
        return "The memory file has been edited."

    async def insert(self, command: BetaMemoryTool20250818InsertCommand) -> str:
        async with _write_lock, self.sessions() as db:
            lines = (await self.read(db, command.path)).split("\n")
            if not 0 <= command.insert_line <= len(lines):
                raise ToolError(
                    f"Invalid `insert_line` parameter: {command.insert_line}. "
                    f"It should be within the range of lines of the file: [0, {len(lines)}]"
                )
            lines.insert(command.insert_line, command.insert_text.rstrip("\n"))
            await self.write(db, command.path, "\n".join(lines))
        return f"The file {command.path} has been edited."

    async def delete(self, command: BetaMemoryTool20250818DeleteCommand) -> str:
        if is_root(command.path):
            raise ToolError(f"Cannot delete the {MEMORY_ROOT} directory itself")
        async with _write_lock, self.sessions() as db:
            result = await db.execute(delete(Memory).where(*self.owned(file_name(command.path))))
            await db.commit()
        if result.rowcount == 0:
            raise ToolError(f"The path {command.path} does not exist")
        return f"Successfully deleted {command.path}"

    async def rename(self, command: BetaMemoryTool20250818RenameCommand) -> str:
        old, new = file_name(command.old_path), file_name(command.new_path)
        async with _write_lock, self.sessions() as db:
            if await db.scalar(select(Memory.name).where(*self.owned(new))):
                raise ToolError(f"The destination {command.new_path} already exists")
            result = await db.execute(
                update(Memory).where(*self.owned(old)).values(name=new, updated_at=func.now())
            )
            await db.commit()
        if result.rowcount == 0:
            raise ToolError(f"The path {command.old_path} does not exist")
        return f"Successfully renamed {command.old_path} to {command.new_path}"


def file_content(memory: Memory) -> MemoryFileContent:
    return MemoryFileContent(
        name=memory.name, content=memory.content, size=len(memory.content), updated_at=memory.updated_at
    )


async def owned_memory(name: str, user: CurrentUserDep, db: Db) -> Memory:
    memory = await db.get(Memory, (user.id, name))
    if memory is None:
        raise http_error(404, "memory_not_found")
    return memory


OwnedMemory = Annotated[Memory, Depends(owned_memory)]


@router.get("")
async def list_memories(user: CurrentUserDep, db: Db) -> list[MemoryFile]:
    memories = await db.scalars(select(Memory).where(Memory.user_id == user.id).order_by(Memory.name))
    return [
        MemoryFile(name=memory.name, size=len(memory.content), updated_at=memory.updated_at) for memory in memories
    ]


@router.get("/{name}")
async def get_memory(memory: OwnedMemory) -> MemoryFileContent:
    return file_content(memory)


@router.put("/{name}")
async def update_memory(memory: OwnedMemory, body: MemoryUpdate, db: Db) -> MemoryFileContent:
    memory.content = body.content
    await db.commit()
    await db.refresh(memory)
    return file_content(memory)


@router.delete("/{name}", status_code=204)
async def delete_memory(memory: OwnedMemory, db: Db) -> Response:
    await db.delete(memory)
    await db.commit()
    return Response(status_code=204)
