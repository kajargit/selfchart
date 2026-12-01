from datetime import date, timedelta

import httpx
import pytest

from app import api_keys, garmin

API_KEY = "garmin-key-a1b2"
TOKEN = "jwt-token-1"
ACTIVITY = {
    "activityId": 1,
    "activityName": "Morning run",
    "distance": 5000.0,
    "averageHR": None,
    "activityType": {"typeKey": "running", "typeId": 1},
    "splits": [{"distance": 1000.0}],
    "tags": [],
}


@pytest.fixture(autouse=True)
def clear_tokens():
    garmin.TOKENS.clear()
    yield
    garmin.TOKENS.clear()


def recording_client(responses: dict[str, httpx.Response], requests: list[httpx.Request]) -> httpx.AsyncClient:
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return responses[request.url.path]

    return garmin.http_client(httpx.MockTransport(handle))


def ok_responses(activities: object = None) -> dict[str, httpx.Response]:
    return {
        garmin.TOKEN_PATH: httpx.Response(200, text=f"{TOKEN}\n"),
        garmin.ACTIVITIES_PATH: httpx.Response(200, json=[ACTIVITY] if activities is None else activities),
    }


async def test_activities_exchange_key_for_token():
    requests: list[httpx.Request] = []
    async with recording_client(ok_responses(), requests) as http:
        result = await garmin.activities(
            http, API_KEY, limit=1, start_date=date(2026, 11, 1), end_date=date(2026, 11, 30)
        )
    assert result == [ACTIVITY]
    token_request, activities_request = requests
    assert token_request.method == "POST"
    assert token_request.headers["Authorization"] == f"ApiKey {API_KEY}"
    assert activities_request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert dict(activities_request.url.params) == {
        "start": "0",
        "limit": "1",
        "startDate": "2026-11-01",
        "endDate": "2026-11-30",
    }


async def test_token_is_reused_until_it_expires(monkeypatch):
    requests: list[httpx.Request] = []
    async with recording_client(ok_responses(), requests) as http:
        await garmin.activities(http, API_KEY)
        await garmin.activities(http, API_KEY)
        assert [request.url.path for request in requests].count(garmin.TOKEN_PATH) == 1
        later = garmin.now() + garmin.TOKEN_LIFETIME + timedelta(minutes=1)
        monkeypatch.setattr(garmin, "now", lambda: later)
        await garmin.activities(http, API_KEY)
    assert [request.url.path for request in requests].count(garmin.TOKEN_PATH) == 2


@pytest.mark.parametrize("status", [401, 403])
async def test_rejected_key(status):
    responses = {garmin.TOKEN_PATH: httpx.Response(status)}
    async with recording_client(responses, []) as http:
        with pytest.raises(garmin.GarminKeyRejected):
            await garmin.activities(http, API_KEY)
    assert garmin.TOKENS == {}


async def test_rejected_token_is_forgotten():
    responses = ok_responses()
    responses[garmin.ACTIVITIES_PATH] = httpx.Response(401)
    async with recording_client(responses, []) as http:
        with pytest.raises(garmin.GarminKeyRejected):
            await garmin.activities(http, API_KEY)
    assert API_KEY not in garmin.TOKENS


async def test_server_error_is_unreachable():
    responses = ok_responses()
    responses[garmin.ACTIVITIES_PATH] = httpx.Response(500)
    async with recording_client(responses, []) as http:
        with pytest.raises(garmin.GarminUnreachable):
            await garmin.activities(http, API_KEY)


async def test_connection_error_is_unreachable():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    async with garmin.http_client(httpx.MockTransport(fail)) as http:
        with pytest.raises(garmin.GarminUnreachable):
            await garmin.activities(http, API_KEY)


@pytest.mark.parametrize("body", [{"activities": []}, [1, 2]])
async def test_unexpected_activities_body(body):
    async with recording_client(ok_responses(body), []) as http:
        with pytest.raises(garmin.GarminUnexpectedResponse):
            await garmin.activities(http, API_KEY)


async def test_empty_token_is_unexpected():
    responses = {garmin.TOKEN_PATH: httpx.Response(200, text="  ")}
    async with recording_client(responses, []) as http:
        with pytest.raises(garmin.GarminUnexpectedResponse):
            await garmin.activities(http, API_KEY)


def test_field_types_show_names_and_types_only():
    assert garmin.field_types(ACTIVITY) == [
        ("activityId", "int"),
        ("activityName", "str"),
        ("activityType", "object"),
        ("activityType.typeId", "int"),
        ("activityType.typeKey", "str"),
        ("averageHR", "null"),
        ("distance", "float"),
        ("splits", "list[dict]"),
        ("splits[].distance", "float"),
        ("tags", "list[empty]"),
    ]


@pytest.mark.parametrize(
    ("status", "error"),
    [(200, None), (401, api_keys.ApiKeyRejected), (500, api_keys.ProviderUnreachable)],
)
async def test_check_garmin(monkeypatch, status, error):
    transport = httpx.MockTransport(lambda request: httpx.Response(status, text=TOKEN))
    real_client = garmin.http_client
    monkeypatch.setattr(garmin, "http_client", lambda: real_client(transport))
    if error is None:
        await api_keys.check_garmin(API_KEY)
    else:
        with pytest.raises(error):
            await api_keys.check_garmin(API_KEY)
