"""Tests for Phase 7 Meta WhatsApp Cloud API integration, queue, webhooks, and Gmail reply alerts."""

import base64
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json

import httpx
from httpx import AsyncClient
import pytest

from app.core.config import get_settings
from app.core.constants import EmailDeliveryStatus
from app.core.security import encrypt_secret
from app.db import collections
from app.services import inbox_service as inbox_module
from app.services.gmail_service import GmailService
from app.services.whatsapp_service import (
    WhatsAppService,
    build_whatsapp_template_payload,
    recover_interrupted_notifications,
)


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _configure_whatsapp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "EAAG_mock_token")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "109876543210")
    monkeypatch.setattr(settings, "WHATSAPP_BUSINESS_ACCOUNT_ID", "9988776655")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "mock_app_secret_123")
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "mock_verify_token_abc")
    monkeypatch.setattr(settings, "WHATSAPP_NOTIFICATION_TEMPLATE", "recruiter_reply_alert")
    monkeypatch.setattr(settings, "WHATSAPP_NOTIFICATION_LANGUAGE", "en_US")
    monkeypatch.setattr(settings, "WHATSAPP_RECIPIENT_NUMBER", "+917093760819")


async def _auth_headers(client: AsyncClient) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}, reg.json()["user"]["id"]


def test_template_payload_construction() -> None:
    payload = build_whatsapp_template_payload(
        recipient_number="+917093760819",
        template_name="recruiter_reply_alert",
        language_code="en_US",
        company_name="HydTech",
        recruiter_email="hr@hydtech.in",
        subject="Interview Invite",
        preview_text="Line 1\nLine 2",
    )
    assert payload["to"] == "917093760819"
    assert payload["template"]["name"] == "recruiter_reply_alert"
    assert payload["template"]["language"]["code"] == "en_US"
    params = payload["template"]["components"][0]["parameters"]
    assert [p["text"] for p in params] == [
        "HydTech",
        "hr@hydtech.in",
        "Interview Invite",
        "Line 1 Line 2",
    ]


async def test_whatsapp_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/integrations/whatsapp/status")).status_code == 401
    assert (
        await client.put(
            "/api/v1/integrations/whatsapp/config",
            json={"recipient_number": "+917093760819", "enabled": True},
        )
    ).status_code == 401
    assert (await client.post("/api/v1/integrations/whatsapp/test")).status_code == 401
    assert (await client.get("/api/v1/integrations/whatsapp/notifications")).status_code == 401


async def test_config_validation_test_send_transient_retry_and_webhook(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_whatsapp_env(monkeypatch)
    headers, user_id = await _auth_headers(client)

    # Invalid phone number rejected
    bad_cfg = await client.put(
        "/api/v1/integrations/whatsapp/config",
        headers=headers,
        json={"recipient_number": "not-a-phone", "enabled": True},
    )
    assert bad_cfg.status_code == 400

    # Valid owner number saved
    good_cfg = await client.put(
        "/api/v1/integrations/whatsapp/config",
        headers=headers,
        json={"recipient_number": "+917093760819", "enabled": True, "notify_unmatched": False},
    )
    assert good_cfg.status_code == 200
    assert good_cfg.json()["enabled"] is True

    # Mock Meta Graph API: first test fails (400), second succeeds
    wa_mode = {"fail": True}

    def _mock_meta(request: httpx.Request) -> httpx.Response:
        if "graph.facebook.com" in str(request.url):
            sent_body = json.loads(request.read())
            assert sent_body["to"] == "917093760819"
            if wa_mode["fail"]:
                return httpx.Response(400, json={"error": {"message": "Template not approved"}})
            return httpx.Response(200, json={"messages": [{"id": "wamid.HBgMOTE3MDkzNzYwODE5"}]})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_meta))
    monkeypatch.setattr(WhatsAppService, "_get_client", lambda self: (mock_http, False))

    fail_test = await client.post("/api/v1/integrations/whatsapp/test", headers=headers)
    assert fail_test.status_code == 502

    # Permanent failure cannot be retried without confirmed=True
    history = (await client.get("/api/v1/integrations/whatsapp/notifications", headers=headers)).json()
    assert len(history) == 1
    failed_id = history[0]["id"]
    unconfirmed_retry = await client.post(
        f"/api/v1/integrations/whatsapp/notifications/{failed_id}/retry",
        headers=headers,
        json={"confirmed": False},
    )
    assert unconfirmed_retry.status_code == 400

    # Confirmed retry succeeds
    wa_mode["fail"] = False
    ok_retry = await client.post(
        f"/api/v1/integrations/whatsapp/notifications/{failed_id}/retry",
        headers=headers,
        json={"confirmed": True},
    )
    assert ok_retry.status_code == 200
    assert ok_retry.json()["status"] == "sent"
    wamid = ok_retry.json()["whatsapp_message_id"]

    # Webhook GET challenge verification (incorrect token, incorrect mode, missing params, valid)
    bad_challenge = await client.get(
        "/api/v1/integrations/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "999"},
    )
    assert bad_challenge.status_code == 403

    bad_mode = await client.get(
        "/api/v1/integrations/whatsapp/webhook",
        params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": "mock_verify_token_abc",
            "hub.challenge": "999",
        },
    )
    assert bad_mode.status_code == 403

    missing_params = await client.get("/api/v1/integrations/whatsapp/webhook")
    assert missing_params.status_code == 403

    missing_challenge = await client.get(
        "/api/v1/integrations/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "mock_verify_token_abc"},
    )
    assert missing_challenge.status_code == 403

    good_challenge = await client.get(
        "/api/v1/integrations/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "mock_verify_token_abc",
            "hub.challenge": "123456",
        },
    )
    assert good_challenge.status_code == 200
    assert good_challenge.text == "123456"
    assert good_challenge.headers["content-type"].startswith("text/plain")

    # Webhook POST signature verification + status update + deduplication
    webhook_body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [
                                    {
                                        "id": wamid,
                                        "status": "delivered",
                                        "timestamp": "1732880000",
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(b"mock_app_secret_123", webhook_body, hashlib.sha256).hexdigest()

    bad_sig_resp = await client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=webhook_body,
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert bad_sig_resp.status_code == 403

    good_wh = await client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=webhook_body,
        headers={"X-Hub-Signature-256": sig},
    )
    assert good_wh.status_code == 200
    assert good_wh.json()["updated"] == 1

    # Duplicate webhook event is ignored
    dup_wh = await client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=webhook_body,
        headers={"X-Hub-Signature-256": sig},
    )
    assert dup_wh.status_code == 200
    assert dup_wh.json()["updated"] == 0

    # Notification status is now 'delivered'
    history2 = (await client.get("/api/v1/integrations/whatsapp/notifications", headers=headers)).json()
    assert history2[0]["status"] == "delivered"

    # Restart recovery marks processing notifications as ambiguous
    await fake_db[collections.NOTIFICATIONS].insert_one(
        {
            "owner_id": user_id,
            "idempotency_key": "midflight_1",
            "status": "processing",
            "recipient_number": "+917093760819",
            "preview_text": "test",
            "created_at": datetime.now(UTC),
        }
    )
    await recover_interrupted_notifications(fake_db)
    recovered = await fake_db[collections.NOTIFICATIONS].find_one({"idempotency_key": "midflight_1"})
    assert recovered["status"] == "failed"
    assert recovered["failure_kind"] == "ambiguous"
    await mock_http.aclose()


async def test_gmail_reply_triggers_owner_whatsapp_and_deduplicates(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_whatsapp_env(monkeypatch)
    headers, user_id = await _auth_headers(client)

    await client.put(
        "/api/v1/integrations/whatsapp/config",
        headers=headers,
        json={"recipient_number": "+917093760819", "enabled": True, "notify_unmatched": False},
    )

    await fake_db[collections.SETTINGS].insert_one(
        {
            "key": f"gmail_connection_{user_id}",
            "owner_id": user_id,
            "connected": True,
            "email": "punnasriprem1411@gmail.com",
            "scope": "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly openid email",
            "encrypted_access_token": encrypt_secret("ya29.valid"),
            "encrypted_refresh_token": encrypt_secret("1//0g_valid"),
            "access_token_expires_at": datetime.now(UTC) + timedelta(hours=1),
            "connected_at": datetime.now(UTC),
        }
    )
    comp = await fake_db[collections.COMPANIES].insert_one(
        {"name": "HydTech", "normalized_name": "hydtech", "location": "Hyderabad"}
    )
    cont = await fake_db[collections.CONTACTS].insert_one(
        {"company_id": str(comp.inserted_id), "email": "hr@hydtech.in"}
    )
    await fake_db[collections.EMAIL_LOGS].insert_one(
        {
            "campaign_id": "camp_1",
            "company_id": str(comp.inserted_id),
            "contact_id": str(cont.inserted_id),
            "recipient_email": "hr@hydtech.in",
            "delivery_status": EmailDeliveryStatus.SENT.value,
            "gmail_message_id": "sent_1",
            "gmail_thread_id": "thr_1",
            "sent_at": datetime.now(UTC) - timedelta(hours=1),
        }
    )

    wa_calls: list[str] = []

    def _mock_combined(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(inbox_module.GMAIL_PROFILE_URL):
            return httpx.Response(200, json={"historyId": "500"})
        if url.startswith(inbox_module.GMAIL_MESSAGES_URL + "?"):
            return httpx.Response(200, json={"messages": [{"id": "reply_1"}]})
        if "/messages/reply_1" in url:
            return httpx.Response(
                200,
                json={
                    "id": "reply_1",
                    "threadId": "thr_1",
                    "labelIds": ["INBOX"],
                    "snippet": "Let's schedule an interview",
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "hr@hydtech.in"},
                            {"name": "Subject", "value": "Re: Internship"},
                        ],
                        "mimeType": "text/plain",
                        "body": {"data": _b64("Let's schedule an interview")},
                    },
                },
            )
        if "graph.facebook.com" in url:
            body = json.loads(request.read())
            # Must ONLY send to owner number, NEVER to hr@hydtech.in
            assert body["to"] == "917093760819"
            wa_calls.append(body["to"])
            return httpx.Response(200, json={"messages": [{"id": "wamid.reply1"}]})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_combined))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))
    monkeypatch.setattr(WhatsAppService, "_get_client", lambda self: (mock_http, False))

    sync1 = await client.post("/api/v1/inbox/sync", headers=headers)
    assert sync1.status_code == 200
    assert len(wa_calls) == 1

    # Duplicate enqueue for same Gmail message must not send again
    dup_res = await WhatsAppService(fake_db).enqueue_reply_notification(
        user_id=user_id,
        gmail_message_id="reply_1",
        matched=True,
        company_name="HydTech",
        recruiter_email="hr@hydtech.in",
        subject="Re: Internship",
        preview_text="Let's schedule an interview",
    )
    assert dup_res is None
    assert len(wa_calls) == 1
    await mock_http.aclose()
