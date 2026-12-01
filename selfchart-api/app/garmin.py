from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
ACTIVITIES_PATH = "/activitylist-service/activities/search/activities"
TIMEOUT_SECONDS = 30
TOKEN_LIFETIME = timedelta(hours=23)
REJECTED_STATUSES = {401, 403}


class GarminKeyRejected(Exception):
    pass


class GarminUnreachable(Exception):
    pass


class GarminUnexpectedResponse(Exception):
    pass


@dataclass(frozen=True)
class CachedToken:
    value: str
    expires_at: datetime


TOKENS: dict[str, CachedToken] = {}


def now() -> datetime:
    return datetime.now(timezone.utc)


def http_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=BASE_URL, timeout=TIMEOUT_SECONDS, transport=transport)


async def send(http: httpx.AsyncClient, request: httpx.Request) -> httpx.Response:
    try:
        response = await http.send(request)
    except httpx.TransportError as error:
        raise GarminUnreachable() from error
    if response.status_code in REJECTED_STATUSES:
        raise GarminKeyRejected()
    if response.is_error:
        raise GarminUnreachable()
    return response


async def fetch_token(http: httpx.AsyncClient, api_key: str) -> str:
    request = http.build_request("POST", TOKEN_PATH, headers={"Authorization": f"ApiKey {api_key}", "Accept": "*/*"})
    token = (await send(http, request)).text.strip()
    if not token:
        raise GarminUnexpectedResponse()
    return token


async def access_token(http: httpx.AsyncClient, api_key: str) -> str:
    cached = TOKENS.get(api_key)
    if cached and cached.expires_at > now():
        return cached.value
    token = await fetch_token(http, api_key)
    TOKENS[api_key] = CachedToken(token, now() + TOKEN_LIFETIME)
    return token


async def activities(
    http: httpx.AsyncClient,
    api_key: str,
    start: int = 0,
    limit: int = 20,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str | int] = {"start": start, "limit": limit}
    if start_date:
        params["startDate"] = start_date.isoformat()
    if end_date:
        params["endDate"] = end_date.isoformat()
    token = await access_token(http, api_key)
    request = http.build_request(
        "GET",
        ACTIVITIES_PATH,
        params=params,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        response = await send(http, request)
    except GarminKeyRejected:
        TOKENS.pop(api_key, None)
        raise
    try:
        body = response.json()
    except ValueError as error:
        raise GarminUnexpectedResponse() from error
    if not isinstance(body, list) or not all(isinstance(item, dict) for item in body):
        raise GarminUnexpectedResponse()
    return body


def field_types(value: dict[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []
    for name in sorted(value):
        path = f"{prefix}{name}"
        item = value[name]
        if isinstance(item, dict):
            fields.append((path, "object"))
            fields.extend(field_types(item, f"{path}."))
        elif isinstance(item, list):
            element = type(item[0]).__name__ if item else "empty"
            fields.append((path, f"list[{element}]"))
            if item and isinstance(item[0], dict):
                fields.extend(field_types(item[0], f"{path}[]."))
        else:
            fields.append((path, "null" if item is None else type(item).__name__))
    return fields
