from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUserDep
from app.db import Db
from app.errors import http_error
from app.models import BloodPressureReading

NOTE_MAX_LENGTH = 500
CLOCK_TOLERANCE = timedelta(minutes=5)
REQUIRED_FIELDS = ("measured_at", "systolic", "diastolic", "pulse")

Systolic = Annotated[int, Field(ge=50, le=300)]
Diastolic = Annotated[int, Field(ge=30, le=200)]
Pulse = Annotated[int, Field(ge=20, le=250)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=NOTE_MAX_LENGTH)]

router = APIRouter(prefix="/api/blood-pressure", tags=["blood-pressure"])


@dataclass(frozen=True)
class ReadingSpan:
    count: int
    first: datetime
    last: datetime


ReadingLoader = Callable[[date, date, int], Awaitable[list[BloodPressureReading]]]


@dataclass(frozen=True)
class BloodPressureData:
    span: ReadingSpan
    load: ReadingLoader


async def reading_span(db: AsyncSession, user_id: int) -> ReadingSpan | None:
    count, first, last = (
        await db.execute(
            select(
                func.count(), func.min(BloodPressureReading.measured_at), func.max(BloodPressureReading.measured_at)
            ).where(BloodPressureReading.user_id == user_id)
        )
    ).one()
    return ReadingSpan(count, first, last) if count else None


async def readings_between(
    db: AsyncSession, user_id: int, from_date: date, to_date: date, limit: int
) -> list[BloodPressureReading]:
    readings = await db.scalars(
        select(BloodPressureReading)
        .where(
            BloodPressureReading.user_id == user_id,
            BloodPressureReading.measured_at >= datetime.combine(from_date, time.min),
            BloodPressureReading.measured_at < datetime.combine(to_date + timedelta(days=1), time.min),
        )
        .order_by(BloodPressureReading.measured_at, BloodPressureReading.id)
        .limit(limit)
    )
    return list(readings)


class ReadingView(BaseModel):
    id: int
    measured_at: datetime
    systolic: int
    diastolic: int
    pulse: int
    note: str | None


class NewReading(BaseModel):
    measured_at: AwareDatetime
    systolic: Systolic
    diastolic: Diastolic
    pulse: Pulse
    note: Note | None = None


class ReadingUpdate(BaseModel):
    measured_at: AwareDatetime | None = None
    systolic: Systolic | None = None
    diastolic: Diastolic | None = None
    pulse: Pulse | None = None
    note: Note | None = None


def reading_view(reading: BloodPressureReading) -> ReadingView:
    return ReadingView(
        id=reading.id,
        measured_at=reading.measured_at,
        systolic=reading.systolic,
        diastolic=reading.diastolic,
        pulse=reading.pulse,
        note=reading.note,
    )


def wall_time(measured_at: datetime) -> datetime:
    if measured_at > datetime.now(UTC) + CLOCK_TOLERANCE:
        raise http_error(422, "blood_pressure_measured_in_future")
    return measured_at.replace(tzinfo=None)


def note_or_none(note: str | None) -> str | None:
    return note or None


def check_pressures(systolic: int, diastolic: int) -> None:
    if systolic <= diastolic:
        raise http_error(422, "blood_pressure_systolic_not_above_diastolic")


async def owned_reading(reading_id: int, user: CurrentUserDep, db: Db) -> BloodPressureReading:
    reading = await db.scalar(
        select(BloodPressureReading).where(
            BloodPressureReading.id == reading_id, BloodPressureReading.user_id == user.id
        )
    )
    if reading is None:
        raise http_error(404, "blood_pressure_reading_not_found")
    return reading


OwnedReading = Annotated[BloodPressureReading, Depends(owned_reading)]


@router.get("")
async def list_readings(user: CurrentUserDep, db: Db) -> list[ReadingView]:
    readings = await db.scalars(
        select(BloodPressureReading)
        .where(BloodPressureReading.user_id == user.id)
        .order_by(BloodPressureReading.measured_at.desc(), BloodPressureReading.id.desc())
    )
    return [reading_view(reading) for reading in readings]


@router.post("", status_code=201)
async def create_reading(body: NewReading, user: CurrentUserDep, db: Db) -> ReadingView:
    check_pressures(body.systolic, body.diastolic)
    reading = BloodPressureReading(
        user_id=user.id,
        measured_at=wall_time(body.measured_at),
        systolic=body.systolic,
        diastolic=body.diastolic,
        pulse=body.pulse,
        note=note_or_none(body.note),
    )
    db.add(reading)
    await db.commit()
    await db.refresh(reading)
    return reading_view(reading)


@router.patch("/{reading_id}")
async def update_reading(body: ReadingUpdate, reading: OwnedReading, db: Db) -> ReadingView:
    for field in REQUIRED_FIELDS:
        if field in body.model_fields_set and getattr(body, field) is None:
            raise http_error(422, "blood_pressure_value_required", field=field)
    systolic = body.systolic or reading.systolic
    diastolic = body.diastolic or reading.diastolic
    check_pressures(systolic, diastolic)
    if body.measured_at is not None:
        reading.measured_at = wall_time(body.measured_at)
    reading.systolic = systolic
    reading.diastolic = diastolic
    reading.pulse = body.pulse or reading.pulse
    if "note" in body.model_fields_set:
        reading.note = note_or_none(body.note)
    await db.commit()
    await db.refresh(reading)
    return reading_view(reading)


@router.delete("/{reading_id}", status_code=204)
async def delete_reading(reading: OwnedReading, db: Db) -> Response:
    await db.delete(reading)
    await db.commit()
    return Response(status_code=204)
