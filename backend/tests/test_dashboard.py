"""Tests for protected dashboard and integration status endpoints."""

from httpx import AsyncClient


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def test_dashboard_summary_requires_auth(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 401


async def test_dashboard_summary_empty_state(client: AsyncClient) -> None:
    headers = await _auth_headers(client)
    resp = await client.get("/api/v1/dashboard/summary", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_companies"] == 0
    assert data["total_contacts"] == 0
    assert data["emails_sent"] == 0
    assert data["failed_emails"] == 0
    assert data["replies_received"] == 0
    assert data["interviews"] == 0
    assert data["response_rate"] == 0.0
    assert len(data["status_breakdown"]) == 9
    assert data["recent_activity"] == []


async def test_integrations_status_never_exposes_secrets(client: AsyncClient) -> None:
    headers = await _auth_headers(client)
    resp = await client.get("/api/v1/settings/integrations", headers=headers)
    assert resp.status_code == 200
    items = resp.json()["items"]
    keys = {item["key"] for item in items}
    assert keys == {"mongodb", "resume_storage", "gmail", "whatsapp", "ai_provider"}
