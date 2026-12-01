import asyncio
import base64
from datetime import date
from typing import Any

import anthropic
from anthropic import AsyncAnthropic
from anthropic.lib.tools import BetaAsyncAbstractMemoryTool, BetaAsyncFunctionTool, BetaAsyncStreamingToolRunner, ToolError, beta_async_tool
from anthropic.types.beta import BetaMessageParam, BetaRequestDocumentBlockParam

from app.analyses import stored_path
from app.blood_pressure import BloodPressureData, ReadingLoader, ReadingSpan
from app.errors import error_detail
from app.messages import READ_ANALYSIS_INPUT, READ_ANALYSIS_TOOL, READ_BLOOD_PRESSURE_TOOL, READ_TRAININGS_TOOL
from app.models import Analysis, BloodPressureReading, Training
from app.trainings import TrainingData, TrainingLoader, TrainingSpan

MODEL = "claude-opus-5-5"
MAX_TOKENS = 64000
EFFORT = "high"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TITLE_MAX_TOKENS = 2000
TITLE_EFFORT = "low"
TITLE_MAX_LENGTH = 80
MAX_TOOL_READINGS = 500
MAX_TOOL_TRAININGS = 500
PACE_TYPES = ("running", "walking", "hiking")
TITLE_STRIP = "\"'„“”«»"

MEMORY_PROMPT = """\
Memory:
- Keep important information about the user that comes from conversations and is not in the study files: \
medications and doses, diagnoses, complaints and symptoms, doctor's recommendations and planned check-ups, \
preferences about answers. Note the date when the user said it.
- Do not write test values or study file contents to memory. The files are the source of truth and can always \
be read again.
- All notes are about the owner of the application. If the user talks about someone else, for example a family \
member, do not write it to memory.
- Keep memory tidy: update existing files, delete outdated information (for example a finished medication) and \
do not create new files needlessly. Write the notes in the same language you answer in."""

FILES_PROMPT = """\
The user's study files are listed below. Read a file with the read_analysis tool and read only the files that \
relate to the question. Each line shows the study date and kind after the filename."""

NO_FILES_PROMPT = "The user has not uploaded any study files."

BLOOD_PRESSURE_PROMPT = """\
The user records blood pressure measurements at home: {count} readings from {first} to {last}. Read them with \
the read_blood_pressure tool when they relate to the question. Times are the user's local time."""

NO_BLOOD_PRESSURE_PROMPT = "The user has not recorded any blood pressure readings."

TRAININGS_PROMPT = """\
The user's trainings are imported from Garmin Connect: {count} trainings from {first} to {last}. Read them with \
the read_trainings tool when they relate to the question, for example physical activity, fitness or how exercise \
relates to blood pressure or test results. Times are the user's local time."""

NO_TRAININGS_PROMPT = "The user has not imported any trainings."

TITLE_PROMPT = """\
Write a short title for the user's question for a conversation list: at most 5 words, in the language of the \
question, without quotes or a trailing period. Reply with the title only."""


def file_line(analysis: Analysis) -> str:
    return f"- {analysis.original_filename} ({analysis.study_date.isoformat()}, {analysis.kind})"


def blood_pressure_prompt(span: ReadingSpan | None) -> str:
    if span is None:
        return NO_BLOOD_PRESSURE_PROMPT
    return BLOOD_PRESSURE_PROMPT.format(
        count=span.count, first=span.first.date().isoformat(), last=span.last.date().isoformat()
    )


def trainings_prompt(span: TrainingSpan | None) -> str:
    if span is None:
        return NO_TRAININGS_PROMPT
    return TRAININGS_PROMPT.format(
        count=span.count, first=span.first.date().isoformat(), last=span.last.date().isoformat()
    )


def system_prompt(
    instructions: str,
    analyses: list[Analysis],
    readings: ReadingSpan | None,
    trainings: TrainingSpan | None,
    today: date,
) -> str:
    files = "\n".join([FILES_PROMPT, *map(file_line, analyses)]) if analyses else NO_FILES_PROMPT
    return "\n\n".join(
        [
            instructions,
            MEMORY_PROMPT,
            files,
            blood_pressure_prompt(readings),
            trainings_prompt(trainings),
            f"Today's date: {today.isoformat()}",
        ]
    )


def pdf_document(content: bytes, filename: str) -> BetaRequestDocumentBlockParam:
    return {
        "type": "document",
        "source": {
            "type": "base64",
            "media_type": "application/pdf",
            "data": base64.standard_b64encode(content).decode("ascii"),
        },
        "title": filename,
    }


def read_analysis_tool(analyses: list[Analysis]) -> BetaAsyncFunctionTool:
    by_name = {analysis.original_filename: analysis for analysis in analyses}

    async def read_analysis(filename: str) -> str | list[BetaRequestDocumentBlockParam]:
        analysis = by_name.get(filename)
        if analysis is None:
            raise ToolError(f"The file {filename} is not in the list.")
        try:
            content = await asyncio.to_thread(stored_path(analysis).read_bytes)
        except OSError as error:
            raise ToolError(f"The file {filename} could not be read.") from error
        if analysis.media_type == "application/pdf":
            return [pdf_document(content, filename)]
        return content.decode("utf-8")

    return beta_async_tool(
        read_analysis,
        name=READ_ANALYSIS_TOOL,
        description="Returns the content of one of the user's study files: a PDF as a document, a text file as text.",
        input_schema={
            "type": "object",
            "properties": {
                READ_ANALYSIS_INPUT: {
                    "type": "string",
                    "enum": sorted(by_name),
                    "description": "The filename from the list of study files.",
                }
            },
            "required": [READ_ANALYSIS_INPUT],
            "additionalProperties": False,
        },
        strict=True,
    )


def reading_line(reading: BloodPressureReading) -> str:
    line = f"{reading.measured_at:%Y-%m-%d %H:%M} {reading.systolic}/{reading.diastolic} mmHg, pulse {reading.pulse}"
    return f"{line}, note: {reading.note}" if reading.note else line


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ToolError(f"{value} is not a date in the form YYYY-MM-DD.") from error


def read_blood_pressure_tool(load: ReadingLoader) -> BetaAsyncFunctionTool:
    async def read_blood_pressure(from_date: str, to_date: str) -> str:
        start, end = parse_date(from_date), parse_date(to_date)
        if start > end:
            raise ToolError("from_date must not be after to_date.")
        readings = await load(start, end, MAX_TOOL_READINGS + 1)
        if len(readings) > MAX_TOOL_READINGS:
            raise ToolError(f"More than {MAX_TOOL_READINGS} readings in this period. Request a shorter period.")
        return "\n".join(map(reading_line, readings)) or "No readings in this period."

    return beta_async_tool(
        read_blood_pressure,
        name=READ_BLOOD_PRESSURE_TOOL,
        description=(
            "Returns the user's blood pressure readings between two dates, both inclusive, oldest first: "
            "time, systolic/diastolic in mmHg, pulse per minute and the user's note if any."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "from_date": {"type": "string", "format": "date", "description": "First day, YYYY-MM-DD."},
                "to_date": {"type": "string", "format": "date", "description": "Last day, YYYY-MM-DD."},
            },
            "required": ["from_date", "to_date"],
            "additionalProperties": False,
        },
        strict=True,
    )


def clock(seconds: float) -> str:
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def training_line(training: Training) -> str:
    title = f"{training.started_at:%Y-%m-%d %H:%M} {training.activity_type}"
    parts = [f'{title} "{training.name}"' if training.name else title, f"duration {clock(training.duration_seconds)}"]
    if training.distance_m:
        parts.append(f"{training.distance_m / 1000:.2f} km")
    if training.average_speed:
        if any(kind in training.activity_type for kind in PACE_TYPES):
            parts.append(f"pace {clock(1000 / training.average_speed)} /km")
        else:
            parts.append(f"{training.average_speed * 3.6:.1f} km/h")
    if training.average_hr:
        parts.append(f"avg HR {training.average_hr}")
    if training.max_hr:
        parts.append(f"max HR {training.max_hr}")
    if training.elevation_gain:
        parts.append(f"ascent {training.elevation_gain:.0f} m")
    if training.calories:
        parts.append(f"{training.calories} kcal")
    zones = [
        training.hr_zone_1_seconds,
        training.hr_zone_2_seconds,
        training.hr_zone_3_seconds,
        training.hr_zone_4_seconds,
        training.hr_zone_5_seconds,
    ]
    if any(zones):
        parts.append("HR zones 1-5 min " + "/".join(f"{(zone or 0) / 60:.0f}" for zone in zones))
    return ", ".join(parts)


def read_trainings_tool(load: TrainingLoader) -> BetaAsyncFunctionTool:
    async def read_trainings(from_date: str, to_date: str) -> str:
        start, end = parse_date(from_date), parse_date(to_date)
        if start > end:
            raise ToolError("from_date must not be after to_date.")
        trainings = await load(start, end, MAX_TOOL_TRAININGS + 1)
        if len(trainings) > MAX_TOOL_TRAININGS:
            raise ToolError(f"More than {MAX_TOOL_TRAININGS} trainings in this period. Request a shorter period.")
        return "\n".join(map(training_line, trainings)) or "No trainings in this period."

    return beta_async_tool(
        read_trainings,
        name=READ_TRAININGS_TOOL,
        description=(
            "Returns the user's trainings between two dates, both inclusive, oldest first: start time, sport, "
            "name, duration, distance, pace or speed, average and max heart rate, ascent, calories and minutes in "
            "heart rate zones 1-5, when available."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "from_date": {"type": "string", "format": "date", "description": "First day, YYYY-MM-DD."},
                "to_date": {"type": "string", "format": "date", "description": "Last day, YYYY-MM-DD."},
            },
            "required": ["from_date", "to_date"],
            "additionalProperties": False,
        },
        strict=True,
    )


def answer_stream(
    client: AsyncAnthropic,
    instructions: str,
    analyses: list[Analysis],
    blood_pressure: BloodPressureData | None,
    trainings: TrainingData | None,
    memory_tool: BetaAsyncAbstractMemoryTool,
    messages: list[BetaMessageParam],
    today: date,
) -> BetaAsyncStreamingToolRunner[None]:
    tools: list[Any] = [read_analysis_tool(analyses)] if analyses else []
    if blood_pressure:
        tools.append(read_blood_pressure_tool(blood_pressure.load))
    if trainings:
        tools.append(read_trainings_tool(trainings.load))
    return client.beta.messages.tool_runner(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system_prompt(
            instructions,
            analyses,
            blood_pressure and blood_pressure.span,
            trainings and trainings.span,
            today,
        ),
        tools=[*tools, memory_tool],
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT},
        cache_control={"type": "ephemeral"},
        fallbacks="default",
        betas=[FALLBACK_BETA],
        messages=messages,
        stream=True,
    )


def clean_title(text: str) -> str | None:
    title = text.strip().strip(TITLE_STRIP).rstrip(".").strip()
    return title[:TITLE_MAX_LENGTH] or None


async def create_title(client: AsyncAnthropic, question: str) -> str | None:
    try:
        response = await client.messages.create(
            model=MODEL,
            max_tokens=TITLE_MAX_TOKENS,
            system=TITLE_PROMPT,
            output_config={"effort": TITLE_EFFORT},
            messages=[{"role": "user", "content": question}],
        )
    except anthropic.APIError:
        return None
    if response.stop_reason != "end_turn":
        return None
    return clean_title("".join(block.text for block in response.content if block.type == "text"))


def api_error_detail(error: anthropic.APIError) -> dict[str, Any]:
    if isinstance(error, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return error_detail("api_key_invalid", provider="anthropic")
    if isinstance(error, anthropic.RateLimitError):
        return error_detail("claude_rate_limited")
    if isinstance(error, anthropic.APIConnectionError):
        return error_detail("claude_unreachable")
    if isinstance(error, anthropic.APIStatusError):
        return error_detail("claude_failed", status=error.status_code)
    return error_detail("claude_failed")
