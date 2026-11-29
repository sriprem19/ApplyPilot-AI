"""Tests for Gmail OAuth 2.0, token encryption, refresh, MIME construction, and mocked sending."""

import base64
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy as email_policy
from urllib.parse import parse_qs, urlparse

import httpx
from httpx import AsyncClient
import pytest

from app.core.config import get_settings
from app.core.constants import IMMUTABLE_EMAIL_BODY, IMMUTABLE_EMAIL_SUBJECT
from app.core.security import decrypt_secret, encrypt_secret
from app.db import collections
from app.services import gmail_service as gmail_module
from app.services.gmail_service import GmailService, build_mime_message


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _configure_google_env(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(
        settings, "GOOGLE_REDIRECT_URI", "http://localhost:8000/api/v1/integrations/gmail/callback"
    )


def test_token_encryption_roundtrip() -> None:
    raw = "1//0g_secret_refresh_token"
    encrypted = encrypt_secret(raw)
    assert encrypted != raw
    assert raw not in encrypted
    assert decrypt_secret(encrypted) == raw


def test_mime_construction_preserves_immutable_template_and_pdf() -> None:
    raw_bytes = build_mime_message(
        sender_email="punnasriprem1411@gmail.com",
        recipient_email="hr@hydtech.in",
        resume_filename="Prem_Resume.pdf",
        resume_bytes=SAMPLE_PDF,
    )
    parsed = message_from_bytes(raw_bytes, policy=email_policy.default)
    assert parsed["Subject"] == IMMUTABLE_EMAIL_SUBJECT
    assert parsed["From"] == "punnasriprem1411@gmail.com"
    assert parsed["To"] == "hr@hydtech.in"

    parts = parsed.get_payload()
    assert isinstance(parts, list) and len(parts) == 2
    body_text = parts[0].get_payload(decode=True).decode("utf-8").replace("\r\n", "\n")
    assert body_text.rstrip("\n") == IMMUTABLE_EMAIL_BODY

    attachment = parts[1]
    assert attachment.get_content_type() == "application/pdf"
    assert attachment.get_filename() == "Prem_Resume.pdf"
    assert attachment.get_payload(decode=True) == SAMPLE_PDF


async def test_gmail_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/integrations/gmail/status")).status_code == 401
    assert (await client.get("/api/v1/integrations/gmail/auth-url")).status_code == 401
    assert (await client.post("/api/v1/integrations/gmail/disconnect")).status_code == 401
    assert (
        await client.post(
            "/api/v1/integrations/gmail/test-email",
            json={"recipient_email": "x@example.com", "approved": True},
        )
    ).status_code == 401


async def test_oauth_flow_state_validation_encryption_and_status(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_google_env(monkeypatch)
    headers = await _auth_headers(client)

    # 1. Get authorization URL
    auth_url_resp = await client.get("/api/v1/integrations/gmail/auth-url", headers=headers)
    assert auth_url_resp.status_code == 200
    auth_url = auth_url_resp.json()["authorization_url"]
    query = parse_qs(urlparse(auth_url).query)
    assert query["scope"][0] == (
        "https://www.googleapis.com/auth/gmail.send "
        "https://www.googleapis.com/auth/gmail.readonly openid email"
    )
    state = query["state"][0]

    # 2. Tampered state must redirect with error
    bad_cb = await client.get(
        "/api/v1/integrations/gmail/callback",
        params={"code": "abc", "state": "tampered.state.value"},
        follow_redirects=False,
    )
    assert bad_cb.status_code == 302
    assert "gmail=error" in bad_cb.headers["location"]

    # 3. Mock Google token & userinfo endpoints for valid callback
    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == gmail_module.GOOGLE_TOKEN_URL:
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.mock_access_token",
                    "refresh_token": "1//0g_mock_refresh_token",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/gmail.send openid email",
                },
            )
        if str(request.url) == gmail_module.GOOGLE_USERINFO_URL:
            return httpx.Response(200, json={"email": "punnasriprem1411@gmail.com"})
        if str(request.url).startswith(gmail_module.GOOGLE_REVOKE_URL):
            return httpx.Response(200, json={})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))

    cb_resp = await client.get(
        "/api/v1/integrations/gmail/callback",
        params={"code": "valid_auth_code", "state": state},
        follow_redirects=False,
    )
    assert cb_resp.status_code == 302
    assert cb_resp.headers["location"].endswith("/settings?gmail=connected")

    # 4. Verify refresh token is encrypted in DB and not exposed by /status
    stored = fake_db[collections.SETTINGS].docs
    conn_doc = next(d for d in stored if d["key"].startswith("gmail_connection_"))
    assert conn_doc["encrypted_refresh_token"] != "1//0g_mock_refresh_token"
    assert decrypt_secret(conn_doc["encrypted_refresh_token"]) == "1//0g_mock_refresh_token"

    status_resp = await client.get("/api/v1/integrations/gmail/status", headers=headers)
    assert status_resp.status_code == 200
    status_json = status_resp.json()
    assert status_json["connected"] is True
    assert status_json["email"] == "punnasriprem1411@gmail.com"
    assert "encrypted_refresh_token" not in status_json
    assert "access_token" not in status_json

    # 5. Disconnect removes connection
    disc_resp = await client.post("/api/v1/integrations/gmail/disconnect", headers=headers)
    assert disc_resp.status_code == 204
    status_after = (await client.get("/api/v1/integrations/gmail/status", headers=headers)).json()
    assert status_after["connected"] is False
    await mock_http.aclose()


async def test_token_refresh_test_email_and_duplicate_send_prevention(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_google_env(monkeypatch)
    headers = await _auth_headers(client)
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    user_id = me["id"]

    # Seed expired access token in DB to test automatic refresh
    await fake_db[collections.SETTINGS].insert_one(
        {
            "key": f"gmail_connection_{user_id}",
            "owner_id": user_id,
            "connected": True,
            "email": "punnasriprem1411@gmail.com",
            "scope": "https://www.googleapis.com/auth/gmail.send",
            "encrypted_access_token": encrypt_secret("expired_token"),
            "encrypted_refresh_token": encrypt_secret("valid_refresh_token"),
            "access_token_expires_at": datetime.now(UTC) - timedelta(minutes=5),
            "connected_at": datetime.now(UTC),
        }
    )

    # Upload a resume
    up_res = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume.pdf", SAMPLE_PDF, "application/pdf")},
    )
    resume_id = up_res.json()["id"]

    # Import a contact and prepare + approve a campaign
    csv_bytes = b"Company Name,Public Recruitment Email\nHydTech,hr@hydtech.in\n"
    prev = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("hyd.csv", csv_bytes, "text/csv")},
    )
    await client.post(
        "/api/v1/companies/csv/confirm",
        headers=headers,
        json={"filename": "hyd.csv", "contacts": prev.json()["valid_contacts"]},
    )
    companies = (await client.get("/api/v1/companies", headers=headers)).json()["items"]
    contact_id = companies[0]["contacts"][0]["id"]
    camp = (
        await client.post(
            "/api/v1/campaigns",
            headers=headers,
            json={"name": "Batch 1", "contact_ids": [contact_id], "resume_id": resume_id},
        )
    ).json()
    await client.post(f"/api/v1/campaigns/{camp['id']}/approve", headers=headers)

    # Approval enforcement on test email
    unapproved = await client.post(
        "/api/v1/integrations/gmail/test-email",
        headers=headers,
        json={"recipient_email": "me@example.com", "resume_id": resume_id, "approved": False},
    )
    assert unapproved.status_code == 400

    # Mock refresh + Gmail send (first fails, then succeeds)
    call_state = {"fail_send": True, "refreshed": False}

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == gmail_module.GOOGLE_TOKEN_URL:
            call_state["refreshed"] = True
            return httpx.Response(
                200,
                json={"access_token": "ya29.fresh_token", "expires_in": 3600},
            )
        if str(request.url) == gmail_module.GMAIL_SEND_URL:
            if call_state["fail_send"]:
                return httpx.Response(500, text="Temporary Gmail error")
            body = request.read()
            import json
            raw_b64 = json.loads(body)["raw"]
            mime_bytes = base64.urlsafe_b64decode(raw_b64)
            parsed_msg = message_from_bytes(mime_bytes, policy=email_policy.default)
            assert parsed_msg["Subject"] == IMMUTABLE_EMAIL_SUBJECT
            return httpx.Response(200, json={"id": "msg_12345", "threadId": "thr_67890"})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_handler))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))

    # Failed send must not mark sent
    fail_resp = await client.post(
        f"/api/v1/campaigns/{camp['id']}/send-recipient",
        headers=headers,
        json={"contact_id": contact_id, "approved": True},
    )
    assert fail_resp.status_code == 502
    assert call_state["refreshed"] is True

    # Now succeed on retry
    call_state["fail_send"] = False
    ok_resp = await client.post(
        f"/api/v1/campaigns/{camp['id']}/send-recipient",
        headers=headers,
        json={"contact_id": contact_id, "approved": True},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["delivery_status"] == "sent"
    assert ok_resp.json()["gmail_message_id"] == "msg_12345"
    assert ok_resp.json()["gmail_thread_id"] == "thr_67890"

    # Duplicate send to same recipient in same campaign must be prevented (409)
    dup_resp = await client.post(
        f"/api/v1/campaigns/{camp['id']}/send-recipient",
        headers=headers,
        json={"contact_id": contact_id, "approved": True},
    )
    assert dup_resp.status_code == 409

    # Test email succeeds and updates status
    test_resp = await client.post(
        "/api/v1/integrations/gmail/test-email",
        headers=headers,
        json={"recipient_email": "test@example.com", "resume_id": resume_id, "approved": True},
    )
    assert test_resp.status_code == 200
    assert test_resp.json()["gmail_message_id"] == "msg_12345"
    await mock_http.aclose()
