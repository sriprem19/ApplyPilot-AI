"""Tests for the health check endpoint."""

from httpx import AsyncClient
import pytest

from app.api.v1 import health as health_module


async def test_health_check_connected(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["app_name"] == "ApplyPilot AI"


async def test_health_check_degraded_when_db_down(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _down_ping() -> bool:
        return False

    monkeypatch.setattr(health_module.mongo_manager, "ping", _down_ping)
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["database"] == "disconnected"
