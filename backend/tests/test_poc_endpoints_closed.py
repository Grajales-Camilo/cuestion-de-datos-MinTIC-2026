"""Las rutas de demostracion de T-300 no piden token: deben estar cerradas."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app import main
from app.config import Settings

POC_ROUTES = [
    ("POST", "/v2/_poc/agent/query"),
    ("GET", f"/v2/_poc/agent/stream/{uuid4()}"),
    ("DELETE", f"/v2/_poc/agent/runs/{uuid4()}"),
]


@pytest.fixture
def poc_backend_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    async def _missing_run(*_args, **_kwargs):
        calls.append("get_run")
        return None

    async def _unexpected(*_args, **_kwargs):
        calls.append("write")
        raise AssertionError("una ruta cerrada no debe tocar la base")

    monkeypatch.setattr(main, "_get_run_with_platform_loop", _missing_run)
    monkeypatch.setattr(main, "_create_run_with_platform_loop", _unexpected)
    monkeypatch.setattr(main, "_delete_run_with_platform_loop", _unexpected)
    return calls


async def _request(method: str, path: str):
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        return await client.request(method, path, json={} if method == "POST" else None)


@pytest.mark.parametrize(("method", "path"), POC_ROUTES)
async def test_poc_routes_are_closed_by_default(
    monkeypatch: pytest.MonkeyPatch, poc_backend_calls: list[str], method: str, path: str
) -> None:
    monkeypatch.delenv("POC_ENDPOINTS_ENABLED", raising=False)
    settings = Settings(_env_file=None, DATABASE_URL="postgresql://u:c@localhost:5432/base")
    monkeypatch.setattr(main.app.state, "settings", settings, raising=False)

    response = await _request(method, path)

    assert response.status_code == 404
    assert poc_backend_calls == []


async def test_poc_routes_open_only_when_enabled(
    monkeypatch: pytest.MonkeyPatch, poc_backend_calls: list[str]
) -> None:
    settings = SimpleNamespace(poc_endpoints_enabled=True, sqlalchemy_database_url="unused")
    monkeypatch.setattr(main.app.state, "settings", settings, raising=False)

    response = await _request("GET", f"/v2/_poc/agent/stream/{uuid4()}")

    assert response.status_code == 404
    assert poc_backend_calls == ["get_run"]


def test_poc_routes_are_not_in_public_schema() -> None:
    assert not [path for path in main.app.openapi()["paths"] if "_poc" in path]
