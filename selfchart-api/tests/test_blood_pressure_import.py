from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.blood_pressure_import import import_readings, parse_line
from app.models import BloodPressureReading
from tests.support import add_user

NOW = datetime(2026, 11, 29, 12, 0)


def test_line_with_note_is_parsed():
    reading = parse_line("03.10.2026  7:05  131/82 70 pärast trenni ", NOW)
    assert (reading.measured_at, reading.systolic, reading.diastolic, reading.pulse, reading.note) == (
        datetime(2026, 10, 3, 7, 5),
        131,
        82,
        70,
        "pärast trenni",
    )


def test_line_without_note_has_no_note():
    assert parse_line("03.10.2026 21:40 118/76 58", NOW).note is None


@pytest.mark.parametrize(
    "line",
    [
        "3/10/2026 21:40 118/76 58",
        "31.02.2026 21:40 118/76 58",
        "03.10.2026 21:40 118/76",
        "03.10.2026 21:40 76/118 58",
        "03.10.2026 21:40 350/76 58",
        "03.10.2026 21:40 118/76 300",
        "03.12.2026 21:40 118/76 58",
    ],
)
def test_invalid_line_is_rejected(line):
    with pytest.raises(ValueError):
        parse_line(line, NOW)


async def test_import_skips_blank_duplicate_and_invalid_lines(engine):
    user_id = await add_user(engine, "bob")
    lines = [
        "03.10.2026 07:05 131/82 70",
        "",
        "03.10.2026 07:05 129/80 69",
        "vigane rida",
        "04.10.2026 21:40 118/76 58 õhtul",
    ]
    async with AsyncSession(engine) as db:
        first = await import_readings(db, user_id, lines, NOW)
    async with AsyncSession(engine) as db:
        again = await import_readings(db, user_id, lines, NOW)
        stored = list(await db.scalars(select(BloodPressureReading).order_by(BloodPressureReading.measured_at)))

    assert (first.imported, first.duplicates, first.invalid_lines) == (2, 1, [4])
    assert (again.imported, again.duplicates) == (0, 3)
    assert [(r.systolic, r.note) for r in stored] == [(131, None), (118, "õhtul")]
