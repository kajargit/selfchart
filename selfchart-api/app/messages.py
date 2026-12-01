from collections.abc import Callable
from typing import Any, Literal

from app.memories import MEMORY_ROOT, MEMORY_TOOL, MODIFYING_COMMANDS

READ_ANALYSIS_TOOL = "read_analysis"
READ_ANALYSIS_INPUT = "filename"
READ_BLOOD_PRESSURE_TOOL = "read_blood_pressure"
READ_TRAININGS_TOOL = "read_trainings"
PERIOD_SEPARATOR = "/"
PARAGRAPH_BREAK = "\n\n"

Role = Literal["user", "assistant"]
Content = list[dict[str, Any]]


def text_block(text: str) -> Content:
    return [{"type": "text", "text": text}]


def content_text(content: Content) -> str:
    return PARAGRAPH_BREAK.join(block["text"] for block in content if block.get("type") == "text")


def read_file(block: dict[str, Any]) -> str | None:
    if block.get("type") == "tool_use" and block.get("name") == READ_ANALYSIS_TOOL:
        return block["input"].get(READ_ANALYSIS_INPUT)
    return None


def tool_period(block: dict[str, Any], tool: str) -> str | None:
    if block.get("type") == "tool_use" and block.get("name") == tool:
        tool_input = block["input"]
        return f"{tool_input.get('from_date')}{PERIOD_SEPARATOR}{tool_input.get('to_date')}"
    return None


def read_blood_pressure_period(block: dict[str, Any]) -> str | None:
    return tool_period(block, READ_BLOOD_PRESSURE_TOOL)


def read_trainings_period(block: dict[str, Any]) -> str | None:
    return tool_period(block, READ_TRAININGS_TOOL)


def is_tool_record(block: dict[str, Any]) -> bool:
    return any(
        find(block) for find in (read_file, read_blood_pressure_period, read_trainings_period, modified_memory_file)
    )


def modified_memory_file(block: dict[str, Any]) -> str | None:
    if block.get("type") != "tool_use" or block.get("name") != MEMORY_TOOL:
        return None
    tool_input = block["input"]
    if tool_input.get("command") not in MODIFYING_COMMANDS:
        return None
    path = tool_input.get("new_path") or tool_input.get("path") or ""
    return path.removeprefix(MEMORY_ROOT + "/") or None


def unique_names(content: Content, find: Callable[[dict[str, Any]], str | None]) -> list[str]:
    return list(dict.fromkeys(name for block in content if (name := find(block))))
