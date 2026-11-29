"""Tests for Phase 5 controlled campaign-wide sending queue, pause/resume, cancel, retry, and recovery."""

from datetime import UTC, datetime, timedelta
from bson import ObjectId
import httpx
from httpx import AsyncClient
import pytest

from app.core.constants import CampaignStatus, EmailDeliveryStatus
from app.core.security import encrypt_secret
from app.db import collections
from app.services import gmail_service as gmail_module
from app.services.campaigns_service import CampaignsService, recover_interrupted_campaigns
from app.services.gmail_service import GmailService


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


async def _setup_user_and_gmail(client: AsyncClient, fake_db) -> tuple[dict[str, str], str, list[str], str]:
    reg = await client.post(
        "/api/v1/auth/setup",
        json={
            "email": "punnasriprem1411@gmail.com",
            "password": "StrongPassword123!",
            "full_name": "Punna Sri Prem",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    user_id = reg.json()["user"]["id"]

    await fake_db[collections.SETTINGS].insert_one(
        {
            "key": f"gmail_connection_{user_id}",
            "owner_id": user_id,
            "connected": True,
            "email": "punnasriprem1411@gmail.com",
            "scope": "https://www.googleapis.com/auth/gmail.send",
            "encrypted_access_token": encrypt_secret("ya29.valid_token"),
            "encrypted_refresh_token": encrypt_secret("1//0g_valid_refresh"),
            "access_token_expires_at": datetime.now(UTC) + timedelta(hours=1),
            "connected_at": datetime.now(UTC),
        }
    )

    up_res = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume.pdf", SAMPLE_PDF, "application/pdf")},
    )
    resume_id = up_res.json()["id"]

    csv_bytes = (
        b"Company Name,Public Recruitment Email\n"
        b"Alpha Corp,hr@alpha.in\n"
        b"Beta Corp,hr@beta.in\n"
        b"Gamma Corp,hr@gamma.in\n"
    )
    prev = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("companies.csv", csv_bytes, "text/csv")},
    )
    await client.post(
        "/api/v1/companies/csv/confirm",
        headers=headers,
        json={"filename": "companies.csv", "contacts": prev.json()["valid_contacts"]},
    )
    companies = (await client.get("/api/v1/companies", headers=headers)).json()["items"]
    contact_ids = [c["contacts"][0]["id"] for c in companies]
    return headers, user_id, contact_ids, resume_id


async def test_campaign_control_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/campaigns/123/start", json={"confirmed": True})).status_code == 401
    assert (await client.post("/api/v1/campaigns/123/pause")).status_code == 401
    assert (await client.post("/api/v1/campaigns/123/resume")).status_code == 401
    assert (await client.post("/api/v1/campaigns/123/cancel")).status_code == 401
    assert (await client.post("/api/v1/campaigns/123/retry", json={"confirmed": True})).status_code == 401


async def test_sequential_queue_duplicate_skip_failure_and_retry(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id, contact_ids, resume_id = await _setup_user_and_gmail(client, fake_db)

    # Mark hr@alpha.in as already sent in an earlier campaign to test duplicate prevention
    await fake_db[collections.EMAIL_LOGS].insert_one(
        {
            "campaign_id": "earlier_camp",
            "company_id": "comp_0",
            "contact_id": "cont_0",
            "recipient_email": "hr@alpha.in",
            "delivery_status": EmailDeliveryStatus.SENT.value,
            "gmail_message_id": "msg_old",
            "gmail_thread_id": "thr_old",
            "sent_at": datetime.now(UTC) - timedelta(days=2),
            "created_at": datetime.now(UTC) - timedelta(days=2),
        }
    )

    camp = (
        await client.post(
            "/api/v1/campaigns",
            headers=headers,
            json={"name": "Batch 1", "contact_ids": contact_ids, "resume_id": resume_id},
        )
    ).json()

    # Cannot start unapproved campaign
    unapproved_start = await client.post(
        f"/api/v1/campaigns/{camp['id']}/start",
        headers=headers,
        json={"confirmed": True},
    )
    assert unapproved_start.status_code == 400

    # Approve campaign
    await client.post(f"/api/v1/campaigns/{camp['id']}/approve", headers=headers)

    # Start requires confirmed=True
    unconfirmed = await client.post(
        f"/api/v1/campaigns/{camp['id']}/start",
        headers=headers,
        json={"confirmed": False},
    )
    assert unconfirmed.status_code == 400

    # Prevent background auto-spawn so we drive process_campaign_queue deterministically
    monkeypatch.setattr("app.services.campaigns_service.spawn_campaign_worker", lambda *a, **kw: None)

    started = (
        await client.post(
            f"/api/v1/campaigns/{camp['id']}/start",
            headers=headers,
            json={"confirmed": True},
        )
    ).json()
    assert started["status"] == "sending"
    assert started["progress"]["skipped"] == 1
    assert started["progress"]["pending"] == 2

    # Mock Gmail: Beta succeeds, Gamma fails transiently (503)
    send_calls: list[str] = []
    fail_gamma = {"flag": True}

    def _mock_gmail(request: httpx.Request) -> httpx.Response:
        if str(request.url) == gmail_module.GMAIL_SEND_URL:
            import base64, json
            raw = base64.urlsafe_b64decode(json.loads(request.read())["raw"]).decode("utf-8", errors="ignore")
            if "hr@gamma.in" in raw and fail_gamma["flag"]:
                send_calls.append("gamma_fail")
                return httpx.Response(503, text="Service unavailable")
            send_calls.append("ok")
            idx = len(send_calls)
            return httpx.Response(200, json={"id": f"msg_{idx}", "threadId": f"thr_{idx}"})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_gmail))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))

    await CampaignsService(fake_db).process_campaign_queue(
        campaign_id=camp["id"],
        owner_id=user_id,
        owner_email="punnasriprem1411@gmail.com",
        interval_seconds=0.0,
    )

    preview = (await client.get(f"/api/v1/campaigns/{camp['id']}/preview", headers=headers)).json()
    p = preview["campaign"]["progress"]
    assert preview["campaign"]["status"] == "completed"
    assert p["sent"] == 1
    assert p["failed"] == 1
    assert p["skipped"] == 1
    assert p["pending"] == 0
    assert p["progress_percentage"] == 100.0

    # Retry transient failure (Gamma)
    fail_gamma["flag"] = False
    retry_resp = await client.post(
        f"/api/v1/campaigns/{camp['id']}/retry",
        headers=headers,
        json={"confirmed": True, "include_permanent_or_ambiguous": False},
    )
    assert retry_resp.status_code == 200

    await CampaignsService(fake_db).process_campaign_queue(
        campaign_id=camp["id"],
        owner_id=user_id,
        owner_email="punnasriprem1411@gmail.com",
        interval_seconds=0.0,
    )

    preview2 = (await client.get(f"/api/v1/campaigns/{camp['id']}/preview", headers=headers)).json()
    assert preview2["campaign"]["progress"]["sent"] == 2
    assert preview2["campaign"]["progress"]["failed"] == 0
    assert preview2["campaign"]["progress"]["skipped"] == 1
    await mock_http.aclose()


async def test_pause_resume_cancel_and_restart_recovery(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id, contact_ids, resume_id = await _setup_user_and_gmail(client, fake_db)
    monkeypatch.setattr("app.services.campaigns_service.spawn_campaign_worker", lambda *a, **kw: None)

    camp = (
        await client.post(
            "/api/v1/campaigns",
            headers=headers,
            json={"name": "Batch 2", "contact_ids": contact_ids, "resume_id": resume_id},
        )
    ).json()
    await client.post(f"/api/v1/campaigns/{camp['id']}/approve", headers=headers)
    await client.post(f"/api/v1/campaigns/{camp['id']}/start", headers=headers, json={"confirmed": True})

    # Pause & Resume
    paused = (await client.post(f"/api/v1/campaigns/{camp['id']}/pause", headers=headers)).json()
    assert paused["status"] == "paused"
    resumed = (await client.post(f"/api/v1/campaigns/{camp['id']}/resume", headers=headers)).json()
    assert resumed["status"] == "sending"

    # Simulate backend crash while one item was in 'processing'
    first_log = fake_db[collections.EMAIL_LOGS].docs[0]
    first_log["delivery_status"] = EmailDeliveryStatus.PROCESSING.value
    await recover_interrupted_campaigns(fake_db)

    # Ambiguous item must NOT auto-retry without explicit permanent/ambiguous confirmation
    assert first_log["delivery_status"] == EmailDeliveryStatus.FAILED.value
    assert first_log["failure_kind"] == "ambiguous"

    blocked_retry = await client.post(
        f"/api/v1/campaigns/{camp['id']}/retry",
        headers=headers,
        json={"confirmed": True, "include_permanent_or_ambiguous": False},
    )
    assert blocked_retry.status_code == 400

    # Cancel remaining pending recipients
    cancelled = (await client.post(f"/api/v1/campaigns/{camp['id']}/cancel", headers=headers)).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["progress"]["cancelled"] == 2
