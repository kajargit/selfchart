from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient

from app import blood_pressure
from tests.support import add_user, app_with, logged_in_client

URL = "/api/blood-pressure"
READING = {"measured_at": "2026-11-29T08:15:00+02:00", "systolic": 128, "diastolic": 84, "pulse": 66}


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, blood_pressure.router)) as client:
        yield client


@pytest.fixture
async def other_client(engine) -> AsyncIterator[AsyncClient]:
    await add_user(engine, "bob")
    async with logged_in_client(app_with(engine, blood_pressure.router), "bob") as client:
        yield client


async def create(client: AsyncClient, **changes) -> dict:
    response = await client.post(URL, json={**READING, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def error_code(response) -> str:
    return response.json()["detail"]["code"]


async def test_created_reading_keeps_local_wall_time(client):
    created = await create(client, note="  pärast trenni  ")
    assert created == {
        "id": created["id"],
        "measured_at": "2026-11-29T08:15:00",
        "systolic": 128,
        "diastolic": 84,
        "pulse": 66,
        "note": "pärast trenni",
    }
    assert (await client.get(URL)).json() == [created]


async def test_blank_note_is_stored_as_none(client):
    assert (await create(client, note="   "))["note"] is None


async def test_readings_are_listed_newest_measurement_first(client):
    older = await create(client, measured_at="2026-11-28T21:00:00+02:00")
    newer = await create(client, measured_at="2026-11-29T07:00:00+02:00")
    oldest = await create(client, measured_at="2026-11-01T07:00:00+02:00")
    listed = (await client.get(URL)).json()
    assert [reading["id"] for reading in listed] == [newer["id"], older["id"], oldest["id"]]


@pytest.mark.parametrize(
    "changes",
    [
        {"systolic": 49},
        {"systolic": 301},
        {"diastolic": 29},
        {"diastolic": 201},
        {"pulse": 19},
        {"pulse": 251},
        {"pulse": 60.5},
        {"note": "x" * 501},
        {"measured_at": "2026-11-29T08:15:00"},
        {"measured_at": None},
    ],
)
async def test_invalid_reading_is_rejected(client, changes):
    assert (await client.post(URL, json={**READING, **changes})).status_code == 422
    assert (await client.get(URL)).json() == []


@pytest.mark.parametrize("systolic, diastolic", [(80, 80), (80, 90)])
async def test_systolic_must_be_above_diastolic(client, systolic, diastolic):
    response = await client.post(URL, json={**READING, "systolic": systolic, "diastolic": diastolic})
    assert response.status_code == 422
    assert error_code(response) == "blood_pressure_systolic_not_above_diastolic"


async def test_future_measurement_is_rejected(client):
    response = await client.post(URL, json={**READING, "measured_at": "2099-01-01T08:00:00+02:00"})
    assert response.status_code == 422
    assert error_code(response) == "blood_pressure_measured_in_future"


async def test_update_changes_only_given_fields(client):
    created = await create(client, note="hommikul")
    response = await client.patch(f"{URL}/{created['id']}", json={"pulse": 72})
    assert response.status_code == 200
    assert response.json() == {**created, "pulse": 72}


async def test_update_can_clear_note_and_move_time(client):
    created = await create(client, note="hommikul")
    response = await client.patch(
        f"{URL}/{created['id']}", json={"note": None, "measured_at": "2026-11-28T22:30:00+02:00"}
    )
    assert response.json() == {**created, "note": None, "measured_at": "2026-11-28T22:30:00"}


async def test_update_checks_pressures_against_stored_values(client):
    created = await create(client)
    response = await client.patch(f"{URL}/{created['id']}", json={"diastolic": 130})
    assert response.status_code == 422
    assert error_code(response) == "blood_pressure_systolic_not_above_diastolic"
    assert (await client.get(URL)).json() == [created]


@pytest.mark.parametrize("field", ["measured_at", "systolic", "diastolic", "pulse"])
async def test_update_cannot_clear_required_value(client, field):
    created = await create(client)
    response = await client.patch(f"{URL}/{created['id']}", json={field: None})
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "blood_pressure_value_required", "params": {"field": field}}


async def test_update_rejects_future_time(client):
    created = await create(client)
    response = await client.patch(f"{URL}/{created['id']}", json={"measured_at": "2099-01-01T08:00:00+02:00"})
    assert error_code(response) == "blood_pressure_measured_in_future"


async def test_deleted_reading_is_gone(client):
    created = await create(client)
    assert (await client.delete(f"{URL}/{created['id']}")).status_code == 204
    assert (await client.get(URL)).json() == []
    response = await client.delete(f"{URL}/{created['id']}")
    assert response.status_code == 404
    assert error_code(response) == "blood_pressure_reading_not_found"


async def test_other_users_readings_are_invisible(client, other_client):
    created = await create(client)
    assert (await other_client.get(URL)).json() == []
    assert (await other_client.patch(f"{URL}/{created['id']}", json={"pulse": 70})).status_code == 404
    assert (await other_client.delete(f"{URL}/{created['id']}")).status_code == 404
    assert (await client.get(URL)).json() == [created]
