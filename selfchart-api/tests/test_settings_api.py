from collections.abc import AsyncIterator

import anthropic
import httpx2
import pytest
from fastapi import APIRouter
from httpx import AsyncClient

from app import api_keys, settings
from app.api_keys import AnthropicClient
from app.instructions import DEFAULT_INSTRUCTIONS
from tests.support import TEST_PASSWORD, add_user, app_with, client_for, logged_in_client

ANTHROPIC_KEY = "sk-ant-test-c3d4"
GARMIN_KEY = "garmin-key-a1b2"

client_probe = APIRouter()


@client_probe.get("/probe/anthropic-key")
async def probe(client: AnthropicClient) -> dict[str, str]:
    return {"api_key": client.api_key}


@pytest.fixture
async def alice(engine) -> AsyncIterator[AsyncClient]:
    async with logged_in_client(app_with(engine, settings.router, client_probe)) as client:
        yield client


@pytest.fixture
async def bob(engine) -> AsyncIterator[AsyncClient]:
    await add_user(engine, "bob")
    async with logged_in_client(app_with(engine, settings.router, client_probe), "bob") as client:
        yield client


@pytest.fixture
def checked(monkeypatch) -> list[tuple[str, str]]:
    calls = []

    async def fake_check(provider: str, api_key: str) -> None:
        calls.append((provider, api_key))

    monkeypatch.setattr(api_keys, "check_key", fake_check)
    return calls


async def put(client: AsyncClient, provider: str = "garmin", api_key: str = GARMIN_KEY, password: str | None = TEST_PASSWORD):
    return await client.put(f"/api/settings/api-keys/{provider}", json={"api_key": api_key, "password": password})


async def statuses(client: AsyncClient) -> dict[str, dict]:
    response = await client.get("/api/settings/api-keys")
    assert response.status_code == 200
    return {item["provider"]: item for item in response.json()}


async def audit(client: AsyncClient) -> list[dict]:
    response = await client.get("/api/settings/audit")
    assert response.status_code == 200
    return response.json()


def raise_on_check(monkeypatch, error: Exception) -> None:
    async def fake_check(provider: str, api_key: str) -> None:
        raise error

    monkeypatch.setattr(api_keys, "check_key", fake_check)


async def test_new_user_has_no_keys(alice):
    result = await statuses(alice)
    assert set(result) == {"anthropic", "garmin"}
    assert all(not s["configured"] and s["last4"] is None for s in result.values())


async def test_saving_key_shows_only_last4_and_writes_audit(alice):
    response = await put(alice)
    assert response.status_code == 200
    assert (response.json()["configured"], response.json()["last4"]) == (True, "a1b2")
    assert GARMIN_KEY not in response.text
    assert GARMIN_KEY not in (await alice.get("/api/settings/api-keys")).text
    [entry] = await audit(alice)
    assert entry["event"] == "api_key_changed"
    assert entry["details"] == {"provider": "garmin", "old_last4": None, "new_last4": "a1b2"}
    assert GARMIN_KEY not in str(entry)


async def test_updating_key_records_old_and_new_last4(alice):
    assert (await put(alice)).status_code == 200
    assert (await put(alice, api_key="garmin-key-zz99")).status_code == 200
    assert (await statuses(alice))["garmin"]["last4"] == "zz99"
    assert (await audit(alice))[0]["details"] == {"provider": "garmin", "old_last4": "a1b2", "new_last4": "zz99"}


async def test_unchanged_key_writes_no_audit(alice):
    assert (await put(alice)).status_code == 200
    assert (await put(alice)).status_code == 200
    assert len(await audit(alice)) == 1


async def test_providers_are_stored_separately(alice):
    assert (await put(alice, "anthropic", ANTHROPIC_KEY)).status_code == 200
    result = await statuses(alice)
    assert result["anthropic"]["last4"] == "c3d4"
    assert result["garmin"]["configured"] is False


@pytest.mark.parametrize(
    "password, code",
    [(None, "password_required_api_key"), ("", "password_required_api_key"), ("vale-parool!", "wrong_password")],
)
async def test_saving_key_without_valid_password_is_rejected(alice, password, code):
    response = await put(alice, password=password)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == code
    assert (await statuses(alice))["garmin"]["configured"] is False
    assert await audit(alice) == []


@pytest.mark.parametrize("api_key", ["", "has space", "x" * 501])
async def test_invalid_key_value_is_rejected(alice, api_key):
    assert (await put(alice, api_key=api_key)).status_code == 422
    assert (await statuses(alice))["garmin"]["configured"] is False


async def test_unknown_provider_is_rejected(alice):
    assert (await put(alice, provider="openai")).status_code == 422
    assert (await alice.post("/api/settings/api-keys/openai/check")).status_code == 422


async def test_garmin_key_can_be_checked(alice, checked):
    assert (await put(alice, "garmin", GARMIN_KEY)).status_code == 200
    assert (await alice.post("/api/settings/api-keys/garmin/check")).status_code == 204
    assert checked == [("garmin", GARMIN_KEY)]


async def test_keys_and_audit_are_per_user(alice, bob):
    assert (await put(alice)).status_code == 200
    assert (await statuses(bob))["garmin"]["configured"] is False
    assert await audit(bob) == []


async def test_requires_login(engine):
    async with client_for(app_with(engine, settings.router)) as client:
        assert (await client.get("/api/settings/api-keys")).status_code == 401
        assert (await put(client)).status_code == 401
        assert (await client.get("/api/settings/audit")).status_code == 401


async def test_check_uses_stored_key(alice, checked):
    assert (await put(alice, "anthropic", ANTHROPIC_KEY)).status_code == 200
    assert (await alice.post("/api/settings/api-keys/anthropic/check")).status_code == 204
    assert checked == [("anthropic", ANTHROPIC_KEY)]


async def test_check_without_key_is_404(alice, checked):
    response = await alice.post("/api/settings/api-keys/anthropic/check")
    assert response.status_code == 404
    assert response.json()["detail"] == {"code": "api_key_missing", "params": {"provider": "anthropic"}}
    assert checked == []


@pytest.mark.parametrize(
    "error, status, code",
    [(api_keys.ApiKeyRejected(), 422, "api_key_invalid"), (api_keys.ProviderUnreachable(), 503, "provider_unreachable")],
)
async def test_check_failures_are_reported(alice, monkeypatch, error, status, code):
    assert (await put(alice, "anthropic", ANTHROPIC_KEY)).status_code == 200
    raise_on_check(monkeypatch, error)
    response = await alice.post("/api/settings/api-keys/anthropic/check")
    assert response.status_code == status
    assert response.json()["detail"] == {"code": code, "params": {"provider": "anthropic"}}


async def test_claude_client_uses_stored_key(alice):
    assert (await put(alice, "anthropic", ANTHROPIC_KEY)).status_code == 200
    assert (await alice.get("/probe/anthropic-key")).json() == {"api_key": ANTHROPIC_KEY}


async def test_claude_client_without_key_is_conflict(alice):
    response = await alice.get("/probe/anthropic-key")
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": "api_key_missing", "params": {"provider": "anthropic"}}


def anthropic_status_error(cls: type[anthropic.APIStatusError], status_code: int) -> anthropic.APIStatusError:
    request = httpx2.Request("GET", "https://api.anthropic.com/v1/models")
    return cls("x", response=httpx2.Response(status_code, request=request), body=None)


def fake_anthropic(error: Exception | None) -> type:
    class FakeAnthropic:
        def __init__(self, **kwargs) -> None:
            self.models = self

        async def list(self, **kwargs) -> list:
            if error:
                raise error
            return []

        async def close(self) -> None:
            pass

    return FakeAnthropic


@pytest.mark.parametrize(
    "error, expected",
    [
        (None, None),
        (anthropic_status_error(anthropic.AuthenticationError, 401), api_keys.ApiKeyRejected),
        (anthropic_status_error(anthropic.PermissionDeniedError, 403), api_keys.ApiKeyRejected),
        (anthropic_status_error(anthropic.InternalServerError, 500), api_keys.ProviderUnreachable),
        (anthropic.APIConnectionError(request=httpx2.Request("GET", "https://api.anthropic.com")), api_keys.ProviderUnreachable),
    ],
)
async def test_anthropic_check_maps_errors(monkeypatch, error, expected):
    monkeypatch.setattr(api_keys, "AsyncAnthropic", fake_anthropic(error))
    if expected is None:
        await api_keys.check_anthropic(ANTHROPIC_KEY)
    else:
        with pytest.raises(expected):
            await api_keys.check_anthropic(ANTHROPIC_KEY)


INSTRUCTIONS_PATH = "/api/settings/assistant-instructions"


async def instructions(client: AsyncClient) -> dict:
    response = await client.get(INSTRUCTIONS_PATH)
    assert response.status_code == 200
    return response.json()


async def test_instructions_default_to_user_language(alice):
    result = await instructions(alice)
    assert result["is_default"] is True
    assert result["instructions"] == result["default"] == DEFAULT_INSTRUCTIONS["et"]
    assert (await alice.put("/api/auth/me/language", json={"language": "en"})).status_code == 200
    assert (await instructions(alice))["instructions"] == DEFAULT_INSTRUCTIONS["en"]


async def test_custom_instructions_are_saved_and_audited_without_content(alice):
    response = await alice.put(INSTRUCTIONS_PATH, json={"instructions": "  Vasta lühidalt.  "})
    assert response.status_code == 200
    assert response.json() == {"instructions": "Vasta lühidalt.", "is_default": False, "default": DEFAULT_INSTRUCTIONS["et"]}
    assert await instructions(alice) == response.json()
    [entry] = await audit(alice)
    assert entry["event"] == "assistant_instructions_changed"
    assert entry["details"] == {"is_default": False}


async def test_custom_instructions_survive_language_change(alice):
    assert (await alice.put(INSTRUCTIONS_PATH, json={"instructions": "Vasta lühidalt."})).status_code == 200
    assert (await alice.put("/api/auth/me/language", json={"language": "en"})).status_code == 200
    result = await instructions(alice)
    assert (result["instructions"], result["default"]) == ("Vasta lühidalt.", DEFAULT_INSTRUCTIONS["en"])


async def test_reset_restores_default(alice):
    assert (await alice.put(INSTRUCTIONS_PATH, json={"instructions": "Vasta lühidalt."})).status_code == 200
    response = await alice.delete(INSTRUCTIONS_PATH)
    assert response.status_code == 200
    assert response.json()["is_default"] is True
    assert (await instructions(alice))["instructions"] == DEFAULT_INSTRUCTIONS["et"]
    assert [e["details"] for e in await audit(alice)] == [{"is_default": True}, {"is_default": False}]


async def test_saving_default_text_keeps_default_state(alice):
    response = await alice.put(INSTRUCTIONS_PATH, json={"instructions": DEFAULT_INSTRUCTIONS["et"]})
    assert response.json()["is_default"] is True
    assert (await alice.delete(INSTRUCTIONS_PATH)).status_code == 200
    assert await audit(alice) == []


@pytest.mark.parametrize("text", ["", "   ", "x" * 5001])
async def test_invalid_instructions_are_rejected(alice, text):
    assert (await alice.put(INSTRUCTIONS_PATH, json={"instructions": text})).status_code == 422
    assert (await instructions(alice))["is_default"] is True


async def test_instructions_are_per_user(alice, bob):
    assert (await alice.put(INSTRUCTIONS_PATH, json={"instructions": "Vasta lühidalt."})).status_code == 200
    assert (await instructions(bob))["is_default"] is True
