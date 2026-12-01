import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import garmin
from app.api_keys import required_api_key
from app.auth import CurrentUserDep
from app.db import Db
from app.errors import http_error
from app.models import Training

PAGE_SIZE = 100
SYNC_OVERLAP = timedelta(days=1)
PRIVATE_FIELDS = {"startLatitude", "startLongitude", "endLatitude", "endLongitude", "locationName"}
PRIVATE_PREFIX = "owner"
HR_ZONES = range(1, 6)

router = APIRouter(prefix="/api/trainings", tags=["trainings"])

_sync_lock = asyncio.Lock()


class TrainingView(BaseModel):
    id: int
    started_at: datetime
    activity_type: str
    name: str | None
    duration_seconds: float
    moving_duration_seconds: float | None
    distance_m: float | None
    average_hr: int | None
    max_hr: int | None
    average_speed: float | None
    elevation_gain: float | None
    calories: int | None
    hr_zone_seconds: list[float | None]


@dataclass(frozen=True)
class TrainingSpan:
    count: int
    first: datetime
    last: datetime


TrainingLoader = Callable[[date, date, int], Awaitable[list[Training]]]


@dataclass(frozen=True)
class TrainingData:
    span: TrainingSpan
    load: TrainingLoader


async def training_span(db: AsyncSession, user_id: int) -> TrainingSpan | None:
    count, first, last = (
        await db.execute(
            select(func.count(), func.min(Training.started_at), func.max(Training.started_at)).where(
                Training.user_id == user_id
            )
        )
    ).one()
    return TrainingSpan(count, first, last) if count else None


async def trainings_between(
    db: AsyncSession, user_id: int, from_date: date, to_date: date, limit: int
) -> list[Training]:
    trainings = await db.scalars(
        select(Training)
        .where(
            Training.user_id == user_id,
            Training.started_at >= datetime.combine(from_date, time.min),
            Training.started_at < datetime.combine(to_date + timedelta(days=1), time.min),
        )
        .order_by(Training.started_at, Training.id)
        .limit(limit)
    )
    return list(trainings)


class SyncResult(BaseModel):
    imported: int
    existing: int


@dataclass(frozen=True)
class GarminActivity:
    activity_id: int
    started_at: datetime
    activity_type: str
    duration_seconds: float
    raw: dict[str, Any]


def without_private(activity: dict[str, Any]) -> dict[str, Any]:
    return {
        name: value
        for name, value in activity.items()
        if name not in PRIVATE_FIELDS and not name.startswith(PRIVATE_PREFIX)
    }


def optional_int(value: Any) -> int | None:
    return None if value is None else round(value)


def parse_activity(activity: dict[str, Any]) -> GarminActivity:
    try:
        activity_id = int(activity["activityId"])
        started_at = datetime.fromisoformat(activity["startTimeLocal"])
        activity_type = str(activity["activityType"]["typeKey"])
        duration_seconds = float(activity["duration"])
    except (KeyError, TypeError, ValueError) as error:
        raise garmin.GarminUnexpectedResponse() from error
    return GarminActivity(activity_id, started_at, activity_type, duration_seconds, without_private(activity))


def training_from(user_id: int, activity: GarminActivity) -> Training:
    raw = activity.raw
    zones = {f"hr_zone_{zone}_seconds": raw.get(f"hrTimeInZone_{zone}") for zone in HR_ZONES}
    return Training(
        user_id=user_id,
        garmin_activity_id=activity.activity_id,
        started_at=activity.started_at,
        activity_type=activity.activity_type,
        name=raw.get("activityName"),
        duration_seconds=activity.duration_seconds,
        moving_duration_seconds=raw.get("movingDuration"),
        distance_m=raw.get("distance"),
        average_hr=optional_int(raw.get("averageHR")),
        max_hr=optional_int(raw.get("maxHR")),
        average_speed=raw.get("averageSpeed"),
        elevation_gain=raw.get("elevationGain"),
        calories=optional_int(raw.get("calories")),
        raw=raw,
        **zones,
    )


def training_view(training: Training) -> TrainingView:
    return TrainingView(
        id=training.id,
        started_at=training.started_at,
        activity_type=training.activity_type,
        name=training.name,
        duration_seconds=training.duration_seconds,
        moving_duration_seconds=training.moving_duration_seconds,
        distance_m=training.distance_m,
        average_hr=training.average_hr,
        max_hr=training.max_hr,
        average_speed=training.average_speed,
        elevation_gain=training.elevation_gain,
        calories=training.calories,
        hr_zone_seconds=[getattr(training, f"hr_zone_{zone}_seconds") for zone in HR_ZONES],
    )


async def garmin_pages(
    http: httpx.AsyncClient, api_key: str, start_date: date | None, end_date: date | None
) -> AsyncIterator[list[GarminActivity]]:
    seen: set[int] = set()
    start = 0
    while True:
        page = [
            parse_activity(activity)
            for activity in await garmin.activities(
                http, api_key, start=start, limit=PAGE_SIZE, start_date=start_date, end_date=end_date
            )
        ]
        if page and all(activity.activity_id in seen for activity in page):
            raise garmin.GarminUnexpectedResponse()
        seen.update(activity.activity_id for activity in page)
        yield page
        if len(page) < PAGE_SIZE:
            return
        start += PAGE_SIZE


async def sync_trainings(
    db: AsyncSession, http: httpx.AsyncClient, user_id: int, api_key: str, today: date
) -> SyncResult:
    async with _sync_lock:
        latest = await db.scalar(select(func.max(Training.started_at)).where(Training.user_id == user_id))
        start_date = (latest - SYNC_OVERLAP).date() if latest else None
        end_date = today if start_date else None
        known = set(await db.scalars(select(Training.garmin_activity_id).where(Training.user_id == user_id)))
        imported = existing = 0
        async for page in garmin_pages(http, api_key, start_date, end_date):
            for activity in page:
                if activity.activity_id in known:
                    existing += 1
                    continue
                db.add(training_from(user_id, activity))
                known.add(activity.activity_id)
                imported += 1
        await db.commit()
    return SyncResult(imported=imported, existing=existing)


async def garmin_http() -> AsyncIterator[httpx.AsyncClient]:
    async with garmin.http_client() as http:
        yield http


GarminHttp = Annotated[httpx.AsyncClient, Depends(garmin_http)]


@router.get("")
async def list_trainings(user: CurrentUserDep, db: Db) -> list[TrainingView]:
    trainings = await db.scalars(
        select(Training)
        .where(Training.user_id == user.id)
        .order_by(Training.started_at.desc(), Training.id.desc())
    )
    return [training_view(training) for training in trainings]


@router.post("/sync")
async def sync(user: CurrentUserDep, db: Db, http: GarminHttp) -> SyncResult:
    api_key = await required_api_key(db, user.id, "garmin")
    try:
        return await sync_trainings(db, http, user.id, api_key, date.today())
    except garmin.GarminKeyRejected:
        raise http_error(422, "api_key_invalid", provider="garmin")
    except garmin.GarminUnreachable:
        raise http_error(503, "provider_unreachable", provider="garmin")
    except garmin.GarminUnexpectedResponse:
        raise http_error(502, "garmin_unexpected_response")
