from collections.abc import AsyncIterator

import pytest
from anthropic.lib.tools import ToolError
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import memories
from app.memories import FILE_MAX_LENGTH, MemoryTool
from app.models import User
from tests.support import TEST_USERNAME, add_user, app_with, logged_in_client


@pytest.fixture
def sessions(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def user_id(sessions) -> int:
    async with sessions() as db:
        return await db.scalar(select(User.id).where(User.username == TEST_USERNAME))


@pytest.fixture
def tool(sessions, user_id) -> MemoryTool:
    return MemoryTool(sessions, user_id)


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, memories.router)) as client:
        yield client


def create(path: str, text: str) -> BetaMemoryTool20250818CreateCommand:
    return BetaMemoryTool20250818CreateCommand(command="create", path=path, file_text=text)


def view(path: str, view_range: list[int] | None = None) -> BetaMemoryTool20250818ViewCommand:
    return BetaMemoryTool20250818ViewCommand(command="view", path=path, view_range=view_range)


async def test_created_file_can_be_viewed_with_line_numbers(tool):
    await tool.create(create("/memories/medications.md", "line one\nline two"))
    result = await tool.view(view("/memories/medications.md"))
    assert result.endswith("     1\tline one\n     2\tline two")


async def test_view_range_returns_selected_lines(tool):
    await tool.create(create("/memories/a.md", "1\n2\n3\n4"))
    result = await tool.view(view("/memories/a.md", [2, 3]))
    assert result.endswith("     2\t2\n     3\t3")


async def test_root_lists_files_with_sizes(tool):
    await tool.create(create("/memories/a.md", "aa"))
    await tool.create(create("/memories/b.md", "bbb"))
    result = await tool.view(view("/memories"))
    assert result.splitlines()[1:] == ["5B\t/memories", "2B\t/memories/a.md", "3B\t/memories/b.md"]


async def test_create_overwrites_existing_file(tool):
    await tool.create(create("/memories/a.md", "old"))
    await tool.create(create("/memories/a.md", "new"))
    assert (await tool.view(view("/memories/a.md"))).endswith("\tnew")


@pytest.mark.parametrize("path", ["/memories/sub/a.md", "/other/a.md", "/memories/.hidden", "/memories/a."])
async def test_invalid_path_is_rejected(tool, path):
    with pytest.raises(ToolError):
        await tool.create(create(path, "x"))


async def test_too_long_file_is_rejected(tool):
    with pytest.raises(ToolError, match="too long"):
        await tool.create(create("/memories/a.md", "x" * (FILE_MAX_LENGTH + 1)))


async def test_str_replace_requires_unique_match(tool):
    await tool.create(create("/memories/a.md", "x x y"))
    with pytest.raises(ToolError, match="Multiple occurrences"):
        await tool.str_replace(BetaMemoryTool20250818StrReplaceCommand(command="str_replace", path="/memories/a.md", old_str="x", new_str="z"))
    with pytest.raises(ToolError, match="did not appear"):
        await tool.str_replace(BetaMemoryTool20250818StrReplaceCommand(command="str_replace", path="/memories/a.md", old_str="q", new_str="z"))
    await tool.str_replace(BetaMemoryTool20250818StrReplaceCommand(command="str_replace", path="/memories/a.md", old_str="y", new_str="z"))
    assert (await tool.view(view("/memories/a.md"))).endswith("\tx x z")


async def test_insert_adds_line(tool):
    await tool.create(create("/memories/a.md", "first\nthird"))
    await tool.insert(BetaMemoryTool20250818InsertCommand(command="insert", path="/memories/a.md", insert_line=1, insert_text="second\n"))
    assert (await tool.view(view("/memories/a.md"))).endswith("\tfirst\n     2\tsecond\n     3\tthird")
    with pytest.raises(ToolError, match="insert_line"):
        await tool.insert(BetaMemoryTool20250818InsertCommand(command="insert", path="/memories/a.md", insert_line=9, insert_text="x"))


async def test_rename_moves_file_and_refuses_existing_destination(tool):
    await tool.create(create("/memories/a.md", "a"))
    await tool.create(create("/memories/b.md", "b"))
    with pytest.raises(ToolError, match="already exists"):
        await tool.rename(BetaMemoryTool20250818RenameCommand(command="rename", old_path="/memories/a.md", new_path="/memories/b.md"))
    await tool.rename(BetaMemoryTool20250818RenameCommand(command="rename", old_path="/memories/a.md", new_path="/memories/c.md"))
    assert (await tool.view(view("/memories/c.md"))).endswith("\ta")
    with pytest.raises(ToolError):
        await tool.view(view("/memories/a.md"))


async def test_delete_removes_file(tool):
    await tool.create(create("/memories/a.md", "a"))
    await tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/a.md"))
    with pytest.raises(ToolError, match="does not exist"):
        await tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/a.md"))
    with pytest.raises(ToolError, match="directory itself"):
        await tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories"))


async def test_tool_sees_only_its_users_files(engine, sessions, tool):
    other = MemoryTool(sessions, await add_user(engine, "bob"))
    await tool.create(create("/memories/a.md", "alice"))
    await other.create(create("/memories/a.md", "bob"))
    assert (await tool.view(view("/memories/a.md"))).endswith("\talice")
    assert (await other.view(view("/memories/a.md"))).endswith("\tbob")
    assert (await other.view(view("/memories"))).count("/memories/a.md") == 1


async def test_api_lists_reads_updates_and_deletes_files(client, tool):
    await tool.create(create("/memories/b.md", "bbb"))
    await tool.create(create("/memories/a.md", "aa"))

    listed = (await client.get("/api/memories")).json()
    assert [(item["name"], item["size"]) for item in listed] == [("a.md", 2), ("b.md", 3)]

    assert (await client.get("/api/memories/a.md")).json()["content"] == "aa"

    updated = await client.put("/api/memories/a.md", json={"content": "uus"})
    assert updated.status_code == 200
    assert (updated.json()["content"], updated.json()["size"]) == ("uus", 3)

    assert (await client.delete("/api/memories/a.md")).status_code == 204
    response = await client.get("/api/memories/a.md")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "memory_not_found", "params": {}}


async def test_api_rejects_too_long_content(client, tool):
    await tool.create(create("/memories/a.md", "a"))
    response = await client.put("/api/memories/a.md", json={"content": "x" * (FILE_MAX_LENGTH + 1)})
    assert response.status_code == 422


async def test_api_hides_other_users_files(engine, sessions, client):
    other = MemoryTool(sessions, await add_user(engine, "bob"))
    await other.create(create("/memories/secret.md", "bob"))
    assert (await client.get("/api/memories")).json() == []
    assert (await client.get("/api/memories/secret.md")).status_code == 404
    assert (await client.delete("/api/memories/secret.md")).status_code == 404
