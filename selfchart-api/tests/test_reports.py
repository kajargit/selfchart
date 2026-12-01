from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient

from app import reports
from tests.support import add_user, app_with, logged_in_client


@pytest.fixture
async def client(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, reports.router)) as client:
        yield client


@pytest.fixture
async def other_client(engine) -> AsyncIterator[AsyncClient]:
    await add_user(engine, "bob")
    async with logged_in_client(app_with(engine, reports.router), "bob") as client:
        yield client


async def create(client: AsyncClient, title: str = "Vererõhk", content: str = "# Sisu") -> dict:
    response = await client.post("/api/reports", json={"title": title, "content": content})
    assert response.status_code == 201
    return response.json()


async def test_created_report_can_be_read(client):
    created = await create(client, title="  Vererõhk  ")
    assert created["title"] == "Vererõhk"
    assert created["created_at"]

    response = await client.get(f"/api/reports/{created['id']}")
    assert response.status_code == 200
    assert response.json() == {**created, "content": "# Sisu"}


async def test_reports_are_listed_newest_first(client):
    first = await create(client, title="Esimene")
    second = await create(client, title="Teine")
    listed = (await client.get("/api/reports")).json()
    assert [report["id"] for report in listed] == [second["id"], first["id"]]
    assert "content" not in listed[0]


@pytest.mark.parametrize(
    "body",
    [{"title": "", "content": "c"}, {"title": "   ", "content": "c"}, {"title": "t", "content": ""}, {"title": "x" * 201, "content": "c"}],
)
async def test_invalid_report_is_rejected(client, body):
    assert (await client.post("/api/reports", json=body)).status_code == 422
    assert (await client.get("/api/reports")).json() == []


async def test_deleted_report_is_gone(client):
    created = await create(client)
    assert (await client.delete(f"/api/reports/{created['id']}")).status_code == 204
    response = await client.get(f"/api/reports/{created['id']}")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "report_not_found", "params": {}}


async def test_unknown_report_is_not_found(client):
    assert (await client.get("/api/reports/999")).status_code == 404
    assert (await client.delete("/api/reports/999")).status_code == 404


async def test_other_users_reports_are_invisible(client, other_client):
    created = await create(client)
    assert (await other_client.get("/api/reports")).json() == []
    assert (await other_client.get(f"/api/reports/{created['id']}")).status_code == 404
    assert (await other_client.delete(f"/api/reports/{created['id']}")).status_code == 404
    assert (await client.get(f"/api/reports/{created['id']}")).status_code == 200
