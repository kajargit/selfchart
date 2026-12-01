from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import garmin, trainings
from app.models import ApiKey, Training, User
from tests.support import add_user, app_with, logged_in_client

URL = "/api/trainings"
API_KEY = "garmin-key-a1b2"
TODAY = date(2026, 12, 1)


def activity(activity_id: int, started: str, **changes) -> dict:
    return {
        "activityId": activity_id,
        "activityName": f"Run {activity_id}",
        "activityType": {"typeKey": "running", "typeId": 1},
        "startTimeLocal": started,
        "duration": 1800.5,
        "movingDuration": 1750.0,
        "distance": 5000.0,
        "averageHR": 141.6,
        "maxHR": 168.0,
        "averageSpeed": 2.78,
        "elevationGain": 35.0,
        "calories": 410.4,
        "hrTimeInZone_1": 60.0,
        "hrTimeInZone_2": 600.0,
        "hrTimeInZone_3": 900.0,
        "hrTimeInZone_4": 240.0,
        "hrTimeInZone_5": 0.0,
        "startLatitude": 59.4,
        "startLongitude": 24.7,
        "endLatitude": 59.4,
        "endLongitude": 24.7,
        "locationName": "Tallinn",
        "ownerId": 123,
        "ownerFullName": "Test Person",
        **changes,
    }


class FakeGarmin:
    def __init__(self, activities: list[dict]) -> None:
        self.activities = activities
        self.requests: list[httpx.Request] = []
        self.status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == garmin.TOKEN_PATH:
            return httpx.Response(200, text="token")
        if self.status != 200:
            return httpx.Response(self.status)
        params = request.url.params
        start = int(params["start"])
        limit = int(params["limit"])
        matching = [
            item
            for item in self.activities
            if params.get("startDate", "") <= item["startTimeLocal"][:10] <= params.get("endDate", "9999")
        ]
        return httpx.Response(200, json=matching[start : start + limit])

    def activity_params(self) -> list[dict[str, str]]:
        return [dict(request.url.params) for request in self.requests if request.url.path == garmin.ACTIVITIES_PATH]


@pytest.fixture(autouse=True)
def small_pages(monkeypatch):
    monkeypatch.setattr(trainings, "PAGE_SIZE", 2)
    garmin.TOKENS.clear()
    yield
    garmin.TOKENS.clear()


@pytest.fixture
def fake() -> FakeGarmin:
    return FakeGarmin([
        activity(3, "2026-11-30 07:00:00"),
        activity(2, "2026-11-28 18:30:00"),
        activity(1, "2026-11-25 06:45:00", distance=None, averageHR=None, activityType={"typeKey": "strength_training"}),
    ])


def app_for(engine, fake: FakeGarmin):
    app = app_with(engine, trainings.router)

    async def fake_http() -> AsyncIterator[httpx.AsyncClient]:
        async with garmin.http_client(httpx.MockTransport(fake.handle)) as http:
            yield http

    app.dependency_overrides[trainings.garmin_http] = fake_http
    return app


async def store_key(engine, username: str = "alice") -> None:
    async with AsyncSession(engine) as session:
        user_id = await session.scalar(select(User.id).where(User.username == username))
        session.add(ApiKey(user_id=user_id, provider="garmin", api_key=API_KEY))
        await session.commit()


@pytest.fixture
async def client(engine, fake) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_for(engine, fake)) as client:
        await store_key(engine)
        yield client


async def test_first_sync_imports_all_pages(client, fake):
    response = await client.post(f"{URL}/sync")
    assert response.status_code == 200, response.text
    assert response.json() == {"imported": 3, "existing": 0}
    assert fake.activity_params() == [{"start": "0", "limit": "2"}, {"start": "2", "limit": "2"}]

    listed = (await client.get(URL)).json()
    assert [training["started_at"] for training in listed] == [
        "2026-11-30T07:00:00",
        "2026-11-28T18:30:00",
        "2026-11-25T06:45:00",
    ]
    assert listed[0] == {
        "id": listed[0]["id"],
        "started_at": "2026-11-30T07:00:00",
        "activity_type": "running",
        "name": "Run 3",
        "duration_seconds": 1800.5,
        "moving_duration_seconds": 1750.0,
        "distance_m": 5000.0,
        "average_hr": 142,
        "max_hr": 168,
        "average_speed": 2.78,
        "elevation_gain": 35.0,
        "calories": 410,
        "hr_zone_seconds": [60.0, 600.0, 900.0, 240.0, 0.0],
    }
    assert listed[2]["activity_type"] == "strength_training"
    assert listed[2]["distance_m"] is None
    assert listed[2]["average_hr"] is None


async def test_private_fields_are_not_stored(client, engine):
    assert (await client.post(f"{URL}/sync")).status_code == 200
    async with AsyncSession(engine) as session:
        raws = list(await session.scalars(select(Training.raw)))
    assert raws
    for raw in raws:
        assert not {"startLatitude", "startLongitude", "endLatitude", "endLongitude", "locationName"} & set(raw)
        assert not [name for name in raw if name.startswith("owner")]
        assert raw["activityId"]


async def test_next_sync_asks_only_recent_and_skips_known(client, fake, monkeypatch):
    assert (await client.post(f"{URL}/sync")).status_code == 200
    fake.activities.insert(0, activity(4, "2026-12-01 06:00:00"))
    fake.requests.clear()
    monkeypatch.setattr(trainings, "date", type("FixedDate", (date,), {"today": staticmethod(lambda: TODAY)}))

    response = await client.post(f"{URL}/sync")

    assert response.json() == {"imported": 1, "existing": 1}
    assert fake.activity_params()[0] == {
        "start": "0",
        "limit": "2",
        "startDate": "2026-11-29",
        "endDate": "2026-12-01",
    }
    assert len((await client.get(URL)).json()) == 4


async def test_sync_without_key_is_409(engine, fake):
    async with logged_in_client(app_for(engine, fake)) as client:
        response = await client.post(f"{URL}/sync")
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "api_key_missing", "params": {"provider": "garmin"}}


@pytest.mark.parametrize(
    ("status", "expected", "code"),
    [(401, 422, "api_key_invalid"), (500, 503, "provider_unreachable")],
)
async def test_garmin_errors_are_reported(client, fake, status, expected, code):
    fake.status = status
    response = await client.post(f"{URL}/sync")
    assert response.status_code == expected
    assert response.json()["detail"]["code"] == code
    assert (await client.get(URL)).json() == []


async def test_unexpected_activity_is_reported_and_nothing_stored(client, fake):
    fake.activities[1] = {"activityId": 2, "startTimeLocal": "2026-11-28 18:30:00"}
    response = await client.post(f"{URL}/sync")
    assert response.status_code == 502
    assert response.json()["detail"] == {"code": "garmin_unexpected_response", "params": {}}
    assert (await client.get(URL)).json() == []


async def test_repeated_page_is_unexpected(client, fake):
    original = fake.handle

    def same_page(request: httpx.Request) -> httpx.Response:
        if request.url.path == garmin.ACTIVITIES_PATH:
            return httpx.Response(200, json=fake.activities[:2])
        return original(request)

    fake.handle = same_page
    response = await client.post(f"{URL}/sync")
    assert response.status_code == 502


async def test_trainings_are_per_user(client, engine, fake):
    assert (await client.post(f"{URL}/sync")).status_code == 200
    await add_user(engine, "bob")
    async with logged_in_client(app_for(engine, fake), "bob") as bob:
        assert (await bob.get(URL)).json() == []
