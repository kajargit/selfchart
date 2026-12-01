import base64
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic.lib.tools import ToolError

from app import claude
from app.blood_pressure import BloodPressureData, ReadingSpan
from app.claude import (
    api_error_detail,
    clean_title,
    create_title,
    read_analysis_tool,
    read_blood_pressure_tool,
    read_trainings_tool,
    system_prompt,
)
from app.models import Analysis, BloodPressureReading, Training
from app.trainings import TrainingData, TrainingSpan

PDF = b"%PDF-1.7\n%test\n"
TODAY = date(2026, 11, 29)
SPAN = ReadingSpan(12, datetime(2026, 10, 1, 7, 30), datetime(2026, 11, 28, 21, 0))
TRAINING_SPAN = TrainingSpan(40, datetime(2025, 3, 2, 9, 0), datetime(2026, 11, 28, 7, 15))


def reading(measured_at: datetime, note: str | None = None) -> BloodPressureReading:
    return BloodPressureReading(
        user_id=1, measured_at=measured_at, systolic=128, diastolic=84, pulse=66, note=note
    )


def training(started_at: datetime, **changes) -> Training:
    values = {
        "user_id": 1,
        "garmin_activity_id": 1,
        "started_at": started_at,
        "activity_type": "running",
        "name": "Hommikujooks",
        "duration_seconds": 1830.0,
        "moving_duration_seconds": 1800.0,
        "distance_m": 5120.0,
        "average_hr": 142,
        "max_hr": 168,
        "average_speed": 2.8,
        "elevation_gain": 35.4,
        "calories": 410,
        "hr_zone_1_seconds": 60.0,
        "hr_zone_2_seconds": 600.0,
        "hr_zone_3_seconds": 900.0,
        "hr_zone_4_seconds": 240.0,
        "hr_zone_5_seconds": None,
        "raw": {},
    }
    return Training(**{**values, **changes})


class Loader:
    def __init__(self, readings: list) -> None:
        self.readings = readings
        self.calls: list[tuple[date, date, int]] = []

    async def __call__(self, from_date: date, to_date: date, limit: int) -> list:
        self.calls.append((from_date, to_date, limit))
        return self.readings[:limit]


def analysis(filename: str, stored_filename: str, media_type: str = "application/pdf", kind: str = "Vereanalüüs") -> Analysis:
    return Analysis(
        user_id=1,
        original_filename=filename,
        stored_filename=stored_filename,
        media_type=media_type,
        study_date=date(2026, 9, 10),
        kind=kind,
    )


def store(files_dir: Path, item: Analysis, content: bytes) -> None:
    path = files_dir / str(item.user_id) / item.stored_filename
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(content)


def test_system_prompt_has_instructions_memory_rules_files_and_date():
    prompt = system_prompt(
        "Vasta lühidalt.",
        [analysis("veri.pdf", "a.pdf"), analysis("ekg.txt", "b.txt", kind="EKG")],
        None,
        None,
        TODAY,
    )
    assert prompt.startswith("Vasta lühidalt.\n\n")
    assert claude.MEMORY_PROMPT in prompt
    assert "- veri.pdf (2026-09-10, Vereanalüüs)\n- ekg.txt (2026-09-10, EKG)" in prompt
    assert prompt.endswith("Today's date: 2026-11-29")


def test_system_prompt_without_files_says_so():
    prompt = system_prompt("Vasta lühidalt.", [], None, None, TODAY)
    assert claude.NO_FILES_PROMPT in prompt
    assert claude.NO_BLOOD_PRESSURE_PROMPT in prompt
    assert claude.NO_TRAININGS_PROMPT in prompt
    assert "read_analysis" not in prompt
    assert "read_blood_pressure" not in prompt
    assert "read_trainings" not in prompt


def test_system_prompt_describes_blood_pressure_readings():
    prompt = system_prompt("x", [], SPAN, None, TODAY)
    assert "12 readings from 2026-10-01 to 2026-11-28" in prompt
    assert "read_blood_pressure" in prompt
    assert prompt.endswith("Today's date: 2026-11-29")


def test_system_prompt_describes_trainings():
    prompt = system_prompt("x", [], None, TRAINING_SPAN, TODAY)
    assert "40 trainings from 2025-03-02 to 2026-11-28" in prompt
    assert "read_trainings" in prompt
    assert prompt.endswith("Today's date: 2026-11-29")


def test_read_trainings_schema_is_strict():
    schema = read_trainings_tool(Loader([])).to_dict()
    assert schema["name"] == "read_trainings"
    assert schema["strict"] is True
    assert schema["input_schema"]["required"] == ["from_date", "to_date"]


async def test_read_trainings_returns_lines_for_period():
    loader = Loader([
        training(datetime(2026, 11, 27, 7, 5)),
        training(
            datetime(2026, 11, 28, 18, 0),
            activity_type="road_biking",
            name=None,
            duration_seconds=4000.0,
            average_speed=7.5,
            average_hr=None,
            max_hr=None,
            elevation_gain=None,
            calories=None,
            hr_zone_1_seconds=None,
            hr_zone_2_seconds=None,
            hr_zone_3_seconds=None,
            hr_zone_4_seconds=None,
        ),
        training(
            datetime(2026, 11, 28, 19, 0),
            activity_type="strength_training",
            name=None,
            distance_m=None,
            average_speed=None,
            hr_zone_1_seconds=None,
            hr_zone_2_seconds=None,
            hr_zone_3_seconds=None,
            hr_zone_4_seconds=None,
        ),
    ])
    result = await read_trainings_tool(loader).call({"from_date": "2026-11-27", "to_date": "2026-11-28"})
    assert result == (
        '2026-11-27 07:05 running "Hommikujooks", duration 30:30, 5.12 km, pace 5:57 /km, avg HR 142, '
        "max HR 168, ascent 35 m, 410 kcal, HR zones 1-5 min 1/10/15/4/0\n"
        "2026-11-28 18:00 road_biking, duration 1:06:40, 5.12 km, 27.0 km/h\n"
        "2026-11-28 19:00 strength_training, duration 30:30, avg HR 142, max HR 168, ascent 35 m, 410 kcal"
    )
    assert loader.calls == [(date(2026, 11, 27), date(2026, 11, 28), claude.MAX_TOOL_TRAININGS + 1)]


async def test_read_trainings_says_when_period_is_empty():
    result = await read_trainings_tool(Loader([])).call({"from_date": "2026-01-01", "to_date": "2026-01-31"})
    assert result == "No trainings in this period."


@pytest.mark.parametrize(
    "tool_input",
    [{"from_date": "2026-11-28", "to_date": "2026-11-01"}, {"from_date": "eile", "to_date": "2026-11-01"}],
)
async def test_read_trainings_rejects_bad_period(tool_input):
    with pytest.raises(ToolError):
        await read_trainings_tool(Loader([])).call(tool_input)


async def test_read_trainings_asks_for_shorter_period_when_too_many():
    loader = Loader([training(datetime(2026, 11, 1, 7, 0))] * (claude.MAX_TOOL_TRAININGS + 1))
    with pytest.raises(ToolError, match="shorter period"):
        await read_trainings_tool(loader).call({"from_date": "2020-01-01", "to_date": "2026-11-28"})


def test_read_blood_pressure_schema_is_strict():
    schema = read_blood_pressure_tool(Loader([])).to_dict()
    assert schema["name"] == "read_blood_pressure"
    assert schema["strict"] is True
    assert schema["input_schema"]["required"] == ["from_date", "to_date"]
    assert schema["input_schema"]["additionalProperties"] is False


async def test_read_blood_pressure_returns_lines_for_period():
    loader = Loader([reading(datetime(2026, 11, 27, 7, 5)), reading(datetime(2026, 11, 28, 21, 0), "pärast trenni")])
    result = await read_blood_pressure_tool(loader).call({"from_date": "2026-11-27", "to_date": "2026-11-28"})
    assert result == (
        "2026-11-27 07:05 128/84 mmHg, pulse 66\n"
        "2026-11-28 21:00 128/84 mmHg, pulse 66, note: pärast trenni"
    )
    assert loader.calls == [(date(2026, 11, 27), date(2026, 11, 28), claude.MAX_TOOL_READINGS + 1)]


async def test_read_blood_pressure_says_when_period_is_empty():
    result = await read_blood_pressure_tool(Loader([])).call({"from_date": "2026-01-01", "to_date": "2026-01-31"})
    assert result == "No readings in this period."


@pytest.mark.parametrize(
    "tool_input",
    [{"from_date": "2026-11-28", "to_date": "2026-11-27"}, {"from_date": "eile", "to_date": "2026-11-27"}],
)
async def test_read_blood_pressure_rejects_bad_period(tool_input):
    loader = Loader([])
    with pytest.raises(ToolError):
        await read_blood_pressure_tool(loader).call(tool_input)
    assert loader.calls == []


async def test_read_blood_pressure_asks_for_shorter_period_when_too_many():
    loader = Loader([reading(datetime(2026, 11, 1, 7, 0))] * (claude.MAX_TOOL_READINGS + 1))
    with pytest.raises(ToolError, match="shorter period"):
        await read_blood_pressure_tool(loader).call({"from_date": "2020-01-01", "to_date": "2026-11-28"})


def test_read_analysis_schema_allows_only_listed_files():
    schema = read_analysis_tool([analysis("veri.pdf", "a.pdf"), analysis("ekg.txt", "b.txt")]).to_dict()
    assert schema["name"] == "read_analysis"
    assert schema["strict"] is True
    assert schema["input_schema"]["properties"]["filename"]["enum"] == ["ekg.txt", "veri.pdf"]
    assert schema["input_schema"]["additionalProperties"] is False


async def test_read_analysis_returns_pdf_as_document(files_dir):
    item = analysis("veri.pdf", "a.pdf")
    store(files_dir, item, PDF)
    [block] = await read_analysis_tool([item]).call({"filename": "veri.pdf"})
    assert block["type"] == "document"
    assert block["title"] == "veri.pdf"
    assert block["source"]["media_type"] == "application/pdf"
    assert base64.standard_b64decode(block["source"]["data"]) == PDF


async def test_read_analysis_returns_text_file_as_text(files_dir):
    item = analysis("ekg.txt", "b.txt", media_type="text/plain; charset=utf-8")
    store(files_dir, item, "Rütm korrapärane".encode("utf-8"))
    assert await read_analysis_tool([item]).call({"filename": "ekg.txt"}) == "Rütm korrapärane"


async def test_read_analysis_rejects_unlisted_file():
    with pytest.raises(ToolError):
        await read_analysis_tool([analysis("veri.pdf", "a.pdf")]).call({"filename": "muu.pdf"})


async def test_read_analysis_reports_missing_stored_file():
    with pytest.raises(ToolError):
        await read_analysis_tool([analysis("veri.pdf", "a.pdf")]).call({"filename": "veri.pdf"})


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Vereanalüüsi tulemused", "Vereanalüüsi tulemused"),
        ('  "Vereanalüüs."  ', "Vereanalüüs"),
        ("„Kolesterool“", "Kolesterool"),
        ("x" * 100, "x" * 80),
        ("  ", None),
    ],
)
def test_clean_title(text, expected):
    assert clean_title(text) == expected


class FakeMessages:
    def __init__(self, result) -> None:
        self.result = result
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def fake_client(result) -> SimpleNamespace:
    return SimpleNamespace(messages=FakeMessages(result))


def title_response(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def status_error(cls: type[anthropic.APIStatusError], status_code: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("x", response=httpx2.Response(status_code, request=request), body=None)


async def test_title_is_created_with_low_effort():
    client = fake_client(title_response("„Vereanalüüs.“"))
    assert await create_title(client, "Kuidas mu veri on?") == "Vereanalüüs"
    [call] = client.messages.calls
    assert (call["model"], call["output_config"]) == (claude.MODEL, {"effort": "low"})
    assert call["messages"] == [{"role": "user", "content": "Kuidas mu veri on?"}]


@pytest.mark.parametrize(
    "result",
    [title_response("Pealkiri", stop_reason="max_tokens"), status_error(anthropic.InternalServerError, 500)],
)
async def test_title_failure_gives_none(result):
    assert await create_title(fake_client(result), "küsimus") is None


@pytest.mark.parametrize(
    "error, expected",
    [
        (status_error(anthropic.AuthenticationError, 401), {"code": "api_key_invalid", "params": {"provider": "anthropic"}}),
        (status_error(anthropic.PermissionDeniedError, 403), {"code": "api_key_invalid", "params": {"provider": "anthropic"}}),
        (status_error(anthropic.RateLimitError, 429), {"code": "claude_rate_limited", "params": {}}),
        (status_error(anthropic.InternalServerError, 529), {"code": "claude_failed", "params": {"status": 529}}),
        (anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com")), {"code": "claude_unreachable", "params": {}}),
    ],
)
def test_api_errors_become_codes(error, expected):
    assert api_error_detail(error) == expected


class FakeRunnerMessages:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    def tool_runner(self, **kwargs):
        self.kwargs = kwargs
        return "runner"


async def test_answer_stream_request(files_dir):
    messages = FakeRunnerMessages()
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    memory_tool = object()
    history = [{"role": "user", "content": "q"}]
    blood_pressure = BloodPressureData(SPAN, Loader([]))
    trainings = TrainingData(TRAINING_SPAN, Loader([]))
    result = claude.answer_stream(
        client,
        "Vasta lühidalt.",
        [analysis("veri.pdf", "a.pdf")],
        blood_pressure,
        trainings,
        memory_tool,
        history,
        TODAY,
    )
    kwargs = messages.kwargs
    assert result == "runner"
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_config"] == {"effort": "high"}
    assert kwargs["thinking"] == {"type": "adaptive"}
    assert (kwargs["fallbacks"], kwargs["betas"]) == ("default", ["server-side-fallback-2026-07-01"])
    assert kwargs["stream"] is True
    assert kwargs["messages"] == history
    assert kwargs["system"].startswith("Vasta lühidalt.")
    assert "12 readings" in kwargs["system"]
    assert "40 trainings" in kwargs["system"]
    assert [getattr(t, "name", t) for t in kwargs["tools"]] == [
        "read_analysis",
        "read_blood_pressure",
        "read_trainings",
        memory_tool,
    ]


async def test_answer_stream_without_files_has_only_memory_tool():
    messages = FakeRunnerMessages()
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    memory_tool = object()
    claude.answer_stream(client, "x", [], None, None, memory_tool, [], TODAY)
    assert messages.kwargs["tools"] == [memory_tool]
