import re

import pytest

from app.main import app
from tests.support import client_for, use_engine

PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/logout", "/api/auth/setup"}


def protected_routes() -> list[tuple[str, str]]:
    return [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path not in PUBLIC_PATHS
        for method in sorted(operations)
    ]


@pytest.fixture
async def client(engine):
    use_engine(app, engine)
    async with client_for(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_routes_are_discovered():
    paths = {path for _method, path in protected_routes()}
    assert {"/api/auth/me", "/api/analyses", "/api/conversations", "/api/reports", "/api/memories", "/api/settings/api-keys"} <= paths


@pytest.mark.parametrize("method, path", protected_routes())
async def test_every_non_public_endpoint_requires_login(client, method, path):
    concrete_path = re.sub(r"\{[^}]+\}", "1", path)
    response = await client.request(method, concrete_path)
    assert response.status_code == 401, f"{method} {path} -> {response.status_code}"


async def test_health_is_public(client):
    assert (await client.get("/api/health")).status_code == 200
