import re
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.blood_pressure import NewReading
from app.models import BloodPressureReading

LINE = re.compile(
    r"^(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})\s+(?P<hour>\d{1,2}):(?P<minute>\d{2})\s+"
    r"(?P<systolic>\d+)\s*/\s*(?P<diastolic>\d+)\s+(?P<pulse>\d+)(?:\s+(?P<note>.+?))?\s*$"
)


@dataclass
class ImportResult:
    imported: int = 0
    duplicates: int = 0
    invalid_lines: list[int] = field(default_factory=list)


def parse_line(line: str, now: datetime) -> BloodPressureReading:
    match = LINE.match(line)
    if match is None:
        raise ValueError("unrecognised line")
    parts = match.groupdict()
    measured_at = datetime(
        int(parts["year"]), int(parts["month"]), int(parts["day"]), int(parts["hour"]), int(parts["minute"])
    )
    if measured_at > now:
        raise ValueError("measured in the future")
    try:
        reading = NewReading(
            measured_at=measured_at.astimezone(),
            systolic=int(parts["systolic"]),
            diastolic=int(parts["diastolic"]),
            pulse=int(parts["pulse"]),
            note=parts["note"],
        )
    except ValidationError as error:
        raise ValueError("value out of range") from error
    if reading.systolic <= reading.diastolic:
        raise ValueError("systolic not above diastolic")
    return BloodPressureReading(
        measured_at=measured_at,
        systolic=reading.systolic,
        diastolic=reading.diastolic,
        pulse=reading.pulse,
        note=reading.note or None,
    )


async def import_readings(db: AsyncSession, user_id: int, lines: list[str], now: datetime) -> ImportResult:
    result = ImportResult()
    existing = set(
        await db.scalars(select(BloodPressureReading.measured_at).where(BloodPressureReading.user_id == user_id))
    )
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            reading = parse_line(line, now)
        except ValueError:
            result.invalid_lines.append(number)
            continue
        if reading.measured_at in existing:
            result.duplicates += 1
            continue
        reading.user_id = user_id
        db.add(reading)
        existing.add(reading.measured_at)
        result.imported += 1
    await db.commit()
    return result
