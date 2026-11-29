"""Tests for single-user authentication, protected routes, and rate limiting."""

from httpx import AsyncClient


async def test_setup_login_and_me_flow(client: AsyncClient) -> None:
    # Setup should be required initially
    status_resp = await client.get("/api/v1/auth/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["setup_required"] is True

    # Setup creates the single user and returns a JWT
    setup_resp = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    assert setup_resp.status_code == 201
    token = setup_resp.json()["access_token"]
    assert setup_resp.json()["user"]["email"] == "punnasriprem1411@gmail.com"

    # Second setup attempt must fail with 409
    second_setup = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "other@example.com",
            "password": "StrongPassword123!",
            "full_name": "Other User",
        },
    )
    assert second_setup.status_code == 409

    # /me requires valid token
    unauth_me = await client.get("/api/v1/auth/me")
    assert unauth_me.status_code == 401

    auth_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert auth_me.status_code == 200
    assert auth_me.json()["full_name"] == "Punna Sri Prem"

    # Login with valid password works
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
        },
    )
    assert login_resp.status_code == 200
    assert "access_token" in login_resp.json()


async def test_login_rate_limiting(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )

    for _ in range(5):
        resp = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "punnasriprem1411@gmail.com",
                "password": "WrongPassword",
            },
        )
        assert resp.status_code == 401

    blocked = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "WrongPassword",
        },
    )
    assert blocked.status_code == 429
