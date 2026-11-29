"""End-to-end 16-step integration test covering the complete ApplyPilot AI user journey (mocked external APIs)."""

import base64
from email import message_from_bytes, policy as email_policy
import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

import httpx
from httpx import AsyncClient
import pytest

from app.core.config import get_settings
from app.core.constants import IMMUTABLE_EMAIL_BODY, IMMUTABLE_EMAIL_SUBJECT
from app.services import gmail_service as gmail_module
from app.services import inbox_service as inbox_module
from app.services.campaigns_service import CampaignsService
from app.services.gmail_service import GmailService
from app.services.whatsapp_service import WhatsAppService


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


async def test_complete_16_step_user_journey(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-cid.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-csec")
    monkeypatch.setattr(
        settings, "GOOGLE_REDIRECT_URI", "http://localhost:8000/api/v1/integrations/gmail/callback"
    )
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "EAAG_test")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "109876543210")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "wa_secret_e2e")
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "wa_verify_e2e")
    monkeypatch.setattr(settings, "WHATSAPP_RECIPIENT_NUMBER", "+917093760819")
    monkeypatch.setattr("app.services.campaigns_service.spawn_campaign_worker", lambda *a, **kw: None)

    # 1. Register & login
    setup = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    assert setup.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "punnasriprem1411@gmail.com", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    user_id = login.json()["user"]["id"]

    # 2 & 3. Upload CSV, preview, and confirm import
    csv_bytes = (
        b"Company Name,Industry / Focus,Hyderabad Location / Role Evidence,Public Recruitment Email\n"
        b"HydTech,AI & Cloud,Hyderabad,hr@hydtech.in\n"
        b"DeccanSoft,SaaS,Hyderabad,careers@deccansoft.in\n"
    )
    prev = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("hyd.csv", csv_bytes, "text/csv")},
    )
    assert prev.status_code == 200
    assert prev.json()["valid_count"] == 2
    conf = await client.post(
        "/api/v1/companies/csv/confirm",
        headers=headers,
        json={"filename": "hyd.csv", "contacts": prev.json()["valid_contacts"]},
    )
    assert conf.json()["contacts_created"] == 2
    companies = (await client.get("/api/v1/companies", headers=headers)).json()["items"]
    contact_ids = [c["contacts"][0]["id"] for c in companies]

    # 4 & 5. Upload PDF resume & verify default
    up_res = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume.pdf", SAMPLE_PDF, "application/pdf")},
    )
    assert up_res.status_code == 201
    resume_id = up_res.json()["id"]
    assert up_res.json()["is_default"] is True

    # 6 & 7. Create campaign & verify immutable subject/body in preview
    camp = (
        await client.post(
            "/api/v1/campaigns",
            headers=headers,
            json={"name": "E2E Batch", "contact_ids": contact_ids, "resume_id": resume_id},
        )
    ).json()
    camp_preview = (await client.get(f"/api/v1/campaigns/{camp['id']}/preview", headers=headers)).json()
    assert camp_preview["subject"] == IMMUTABLE_EMAIL_SUBJECT
    assert camp_preview["body"] == IMMUTABLE_EMAIL_BODY

    # Mock Google OAuth, Gmail send, Gmail inbox sync, and Meta Graph API
    sent_mime_records: list[bytes] = []

    def _mock_external(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == gmail_module.GOOGLE_TOKEN_URL:
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.e2e_access",
                    "refresh_token": "1//0g_e2e_refresh",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly openid email",
                },
            )
        if url == gmail_module.GOOGLE_USERINFO_URL:
            return httpx.Response(200, json={"email": "punnasriprem1411@gmail.com"})
        if url == gmail_module.GMAIL_SEND_URL:
            raw_b64 = json.loads(request.read())["raw"]
            mime_bytes = base64.urlsafe_b64decode(raw_b64)
            sent_mime_records.append(mime_bytes)
            idx = len(sent_mime_records)
            return httpx.Response(200, json={"id": f"gmail_msg_{idx}", "threadId": f"gmail_thr_{idx}"})
        if url.startswith(inbox_module.GMAIL_PROFILE_URL):
            return httpx.Response(200, json={"historyId": "900"})
        if url.startswith(inbox_module.GMAIL_MESSAGES_URL + "?"):
            return httpx.Response(200, json={"messages": [{"id": "reply_e2e_1"}]})
        if "/messages/reply_e2e_1" in url:
            return httpx.Response(
                200,
                json={
                    "id": "reply_e2e_1",
                    "threadId": "gmail_thr_3",
                    "labelIds": ["INBOX"],
                    "snippet": "Please share your availability for an interview.",
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "hr@hydtech.in"},
                            {"name": "Subject", "value": f"Re: {IMMUTABLE_EMAIL_SUBJECT}"},
                        ],
                        "mimeType": "text/plain",
                        "body": {"data": _b64("Please share your availability for an interview.")},
                    },
                },
            )
        if "graph.facebook.com" in url:
            return httpx.Response(200, json={"messages": [{"id": "wamid.e2e_1"}]})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_external))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))
    monkeypatch.setattr(WhatsAppService, "_get_client", lambda self: (mock_http, False))

    # 8. Connect Gmail OAuth
    auth_url = (await client.get("/api/v1/integrations/gmail/auth-url", headers=headers)).json()["authorization_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    cb = await client.get(
        "/api/v1/integrations/gmail/callback",
        params={"code": "e2e_code", "state": state},
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert (await client.get("/api/v1/integrations/gmail/status", headers=headers)).json()["connected"] is True

    # 9 & 10. Send test email & verify PDF attachment + immutable subject/body
    test_send = await client.post(
        "/api/v1/integrations/gmail/test-email",
        headers=headers,
        json={"recipient_email": "testbox@example.com", "resume_id": resume_id, "approved": True},
    )
    assert test_send.status_code == 200
    parsed_mime = message_from_bytes(sent_mime_records[0], policy=email_policy.default)
    assert parsed_mime["Subject"] == IMMUTABLE_EMAIL_SUBJECT
    assert parsed_mime.get_payload()[1].get_payload(decode=True) == SAMPLE_PDF

    # 11 & 12. Approve, start, pause, resume, process queue
    await client.post(f"/api/v1/campaigns/{camp['id']}/approve", headers=headers)
    await client.post(f"/api/v1/campaigns/{camp['id']}/start", headers=headers, json={"confirmed": True})
    await client.post(f"/api/v1/campaigns/{camp['id']}/pause", headers=headers)
    await client.post(f"/api/v1/campaigns/{camp['id']}/resume", headers=headers)
    await CampaignsService(fake_db).process_campaign_queue(
        campaign_id=camp["id"],
        owner_id=user_id,
        owner_email="punnasriprem1411@gmail.com",
        interval_seconds=0.0,
    )
    camp_after = (await client.get(f"/api/v1/campaigns/{camp['id']}/preview", headers=headers)).json()
    assert camp_after["campaign"]["status"] == "completed"
    assert camp_after["campaign"]["progress"]["sent"] == 2

    # 15. Configure WhatsApp & send test notification
    await client.put(
        "/api/v1/integrations/whatsapp/config",
        headers=headers,
        json={"recipient_number": "+917093760819", "enabled": True},
    )
    wa_test = await client.post("/api/v1/integrations/whatsapp/test", headers=headers)
    assert wa_test.status_code == 200

    # 13 & 14. Sync Gmail replies -> Recruiter Inbox & Application Tracker
    sync_resp = await client.post("/api/v1/inbox/sync", headers=headers)
    assert sync_resp.status_code == 200
    assert sync_resp.json()["matched_replies"] == 1

    inbox = (await client.get("/api/v1/inbox?filter=matched", headers=headers)).json()
    assert len(inbox["items"]) == 1
    assert inbox["items"][0]["company_name"] == "HydTech"

    apps = (await client.get("/api/v1/applications", headers=headers)).json()
    assert len(apps) == 2
    assert any(a["company_name"] == "HydTech" and a["status"] == "Replied" for a in apps)

    # 16. Webhook verification & status update
    wh_get = await client.get(
        "/api/v1/integrations/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "wa_verify_e2e", "hub.challenge": "777"},
    )
    assert wh_get.status_code == 200 and wh_get.text == "777"

    wh_payload = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [
                                    {"id": "wamid.e2e_1", "status": "delivered", "timestamp": "1732880001"}
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(b"wa_secret_e2e", wh_payload, hashlib.sha256).hexdigest()
    wh_post = await client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=wh_payload,
        headers={"X-Hub-Signature-256": sig},
    )
    assert wh_post.status_code == 200
    assert wh_post.json()["updated"] >= 1
    await mock_http.aclose()
