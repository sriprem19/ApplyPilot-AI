"""Tests for Phase 6 Gmail reply monitoring, history sync, MIME parsing, matching, and Recruiter Inbox."""

import base64
from datetime import UTC, datetime, timedelta
import httpx
from httpx import AsyncClient
import pytest

from app.core.constants import ApplicationStatus, EmailDeliveryStatus
from app.core.security import encrypt_secret
from app.db import collections
from app.services import inbox_service as inbox_module
from app.services.gmail_service import GmailService
from app.services.inbox_service import sanitize_html_to_text


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


async def _seed_user_and_sent_app(client: AsyncClient, fake_db, *, with_readonly: bool = True):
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

    scope = (
        "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly openid email"
        if with_readonly
        else "https://www.googleapis.com/auth/gmail.send openid email"
    )
    await fake_db[collections.SETTINGS].insert_one(
        {
            "key": f"gmail_connection_{user_id}",
            "owner_id": user_id,
            "connected": True,
            "email": "punnasriprem1411@gmail.com",
            "scope": scope,
            "encrypted_access_token": encrypt_secret("ya29.valid_token"),
            "encrypted_refresh_token": encrypt_secret("1//0g_valid_refresh"),
            "access_token_expires_at": datetime.now(UTC) + timedelta(hours=1),
            "connected_at": datetime.now(UTC),
        }
    )

    comp_res = await fake_db[collections.COMPANIES].insert_one(
        {"name": "HydTech", "normalized_name": "hydtech", "location": "Hyderabad"}
    )
    company_id = str(comp_res.inserted_id)
    cont_res = await fake_db[collections.CONTACTS].insert_one(
        {"company_id": company_id, "email": "hr@hydtech.in"}
    )
    contact_id = str(cont_res.inserted_id)

    sent_time = datetime.now(UTC) - timedelta(hours=5)
    await fake_db[collections.APPLICATIONS].insert_one(
        {
            "company_id": company_id,
            "contact_id": contact_id,
            "status": ApplicationStatus.SENT.value,
            "sent_at": sent_time,
            "created_at": sent_time,
            "updated_at": sent_time,
        }
    )
    await fake_db[collections.EMAIL_LOGS].insert_one(
        {
            "campaign_id": "camp_1",
            "company_id": company_id,
            "contact_id": contact_id,
            "recipient_email": "hr@hydtech.in",
            "delivery_status": EmailDeliveryStatus.SENT.value,
            "gmail_message_id": "sent_msg_001",
            "gmail_thread_id": "thr_hydtech_001",
            "sent_at": sent_time,
            "created_at": sent_time,
        }
    )
    return headers, user_id, company_id, contact_id


def test_html_sanitization_strips_scripts() -> None:
    raw = "<div>Hello<script>alert('xss')</script><p>Interview tomorrow</p></div>"
    cleaned = sanitize_html_to_text(raw)
    assert "alert" not in cleaned
    assert "Hello" in cleaned
    assert "Interview tomorrow" in cleaned


async def test_inbox_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/inbox")).status_code == 401
    assert (await client.post("/api/v1/inbox/sync")).status_code == 401
    assert (await client.post("/api/v1/inbox/123/read")).status_code == 401


async def test_reauth_required_when_readonly_scope_missing(client: AsyncClient, fake_db) -> None:
    headers, *_ = await _seed_user_and_sent_app(client, fake_db, with_readonly=False)
    status_resp = (await client.get("/api/v1/integrations/gmail/status", headers=headers)).json()
    assert status_resp["reauth_required"] is True

    sync_resp = await client.post("/api/v1/inbox/sync", headers=headers)
    assert sync_resp.status_code == 403


async def test_initial_incremental_expired_cursor_matching_and_inbox_ui_apis(
    client: AsyncClient,
    fake_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, user_id, company_id, contact_id = await _seed_user_and_sent_app(client, fake_db)

    # Second company already in Interview stage (must NOT be overwritten to Replied)
    comp2 = await fake_db[collections.COMPANIES].insert_one(
        {"name": "InterviewCo", "normalized_name": "interviewco", "location": "Hyderabad"}
    )
    cont2 = await fake_db[collections.CONTACTS].insert_one(
        {"company_id": str(comp2.inserted_id), "email": "talent@interviewco.in"}
    )
    await fake_db[collections.APPLICATIONS].insert_one(
        {
            "company_id": str(comp2.inserted_id),
            "contact_id": str(cont2.inserted_id),
            "status": ApplicationStatus.INTERVIEW.value,
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
        }
    )
    await fake_db[collections.EMAIL_LOGS].insert_one(
        {
            "campaign_id": "camp_1",
            "company_id": str(comp2.inserted_id),
            "contact_id": str(cont2.inserted_id),
            "recipient_email": "talent@interviewco.in",
            "delivery_status": EmailDeliveryStatus.SENT.value,
            "gmail_message_id": "sent_msg_002",
            "gmail_thread_id": "thr_other_002",
            "sent_at": datetime.now(UTC) - timedelta(days=1),
            "created_at": datetime.now(UTC) - timedelta(days=1),
        }
    )

    messages_db = {
        # Matched by gmail_thread_id
        "in_msg_1": {
            "id": "in_msg_1",
            "threadId": "thr_hydtech_001",
            "labelIds": ["INBOX", "UNREAD"],
            "snippet": "We would like to schedule an internship call.",
            "payload": {
                "headers": [
                    {"name": "From", "value": "HydTech HR <hr@hydtech.in>"},
                    {"name": "To", "value": "punnasriprem1411@gmail.com"},
                    {"name": "Subject", "value": "Re: Application for Unpaid IT Internship"},
                    {"name": "Date", "value": "Sun, 29 Nov 2026 15:00:00 +0000"},
                ],
                "mimeType": "multipart/alternative",
                "parts": [
                    {"mimeType": "text/plain", "body": {"data": _b64("Hi Prem, let's schedule a call.")}},
                    {"mimeType": "text/html", "body": {"data": _b64("<p>Hi Prem<script>bad()</script></p>")}},
                ],
            },
        },
        # Matched by In-Reply-To header on a different thread; app status is Interview (must stay Interview)
        "in_msg_2": {
            "id": "in_msg_2",
            "threadId": "thr_new_999",
            "labelIds": ["INBOX"],
            "snippet": "Confirming interview slot",
            "payload": {
                "headers": [
                    {"name": "From", "value": "talent@interviewco.in"},
                    {"name": "In-Reply-To", "value": "<sent_msg_002>"},
                    {"name": "Subject", "value": "Interview Confirmation"},
                    {"name": "Date", "value": "Sun, 29 Nov 2026 16:00:00 +0000"},
                ],
                "mimeType": "text/html",
                "body": {"data": _b64("<div>Confirming<script>xss()</script> slot</div>")},
            },
        },
        # Unmatched newsletter/unknown sender
        "in_msg_3": {
            "id": "in_msg_3",
            "threadId": "thr_unknown_333",
            "labelIds": ["INBOX"],
            "snippet": "Welcome to Newsletter",
            "payload": {
                "headers": [
                    {"name": "From", "value": "news@random.org"},
                    {"name": "Subject", "value": "Weekly Digest"},
                    {"name": "Date", "value": "Sun, 29 Nov 2026 17:00:00 +0000"},
                ],
                "mimeType": "text/plain",
                "body": {"data": _b64("Hello reader")},
            },
        },
    }

    sync_phase = {"mode": "initial"}

    def _mock_gmail(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(inbox_module.GMAIL_PROFILE_URL):
            return httpx.Response(200, json={"emailAddress": "punnasriprem1411@gmail.com", "historyId": "1000"})
        if url.startswith(inbox_module.GMAIL_MESSAGES_URL + "?"):
            if sync_phase["mode"] == "initial":
                return httpx.Response(200, json={"messages": [{"id": "in_msg_1"}, {"id": "in_msg_3"}]})
            return httpx.Response(200, json={"messages": [{"id": "in_msg_1"}, {"id": "in_msg_2"}, {"id": "in_msg_3"}]})
        if url.startswith(inbox_module.GMAIL_HISTORY_URL):
            if sync_phase["mode"] == "incremental":
                return httpx.Response(
                    200,
                    json={
                        "historyId": "1005",
                        "history": [{"messagesAdded": [{"message": {"id": "in_msg_2"}}]}],
                    },
                )
            if sync_phase["mode"] == "expired":
                return httpx.Response(404, json={"error": {"message": "HistoryId too old"}})
        for mid, payload in messages_db.items():
            if f"/messages/{mid}" in url:
                return httpx.Response(200, json=payload)
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(_mock_gmail))
    monkeypatch.setattr(GmailService, "_get_client", lambda self: (mock_http, False))

    # 1. Initial sync ingests in_msg_1 (matched) and in_msg_3 (unmatched)
    s1 = (await client.post("/api/v1/inbox/sync", headers=headers)).json()
    assert s1["mode"] == "initial"
    assert s1["new_messages_ingested"] == 2
    assert s1["matched_replies"] == 1
    assert s1["unmatched_messages"] == 1
    assert s1["history_id"] == "1000"

    # HydTech application moved from Sent -> Replied
    hyd_app = await fake_db[collections.APPLICATIONS].find_one(
        {"company_id": company_id, "contact_id": contact_id}
    )
    assert hyd_app["status"] == ApplicationStatus.REPLIED.value
    assert hyd_app["received_at"] is not None

    # 2. Incremental sync ingests in_msg_2 via In-Reply-To without overwriting Interview status
    sync_phase["mode"] = "incremental"
    s2 = (await client.post("/api/v1/inbox/sync", headers=headers)).json()
    assert s2["mode"] == "incremental"
    assert s2["new_messages_ingested"] == 1
    assert s2["matched_replies"] == 1
    assert s2["history_id"] == "1005"

    int_app = await fake_db[collections.APPLICATIONS].find_one(
        {"company_id": str(comp2.inserted_id), "contact_id": str(cont2.inserted_id)}
    )
    assert int_app["status"] == ApplicationStatus.INTERVIEW.value

    # 3. Expired history cursor (404) falls back to controlled resync with zero duplicates
    sync_phase["mode"] = "expired"
    s3 = (await client.post("/api/v1/inbox/sync", headers=headers)).json()
    assert s3["mode"] == "resync_expired_cursor"
    assert s3["new_messages_ingested"] == 0

    # 4. Inbox search, filter, and mark-as-read
    matched_list = (await client.get("/api/v1/inbox?filter=matched", headers=headers)).json()
    assert matched_list["matched_count"] == 2
    assert matched_list["unmatched_count"] == 1
    assert matched_list["unread_count"] == 3

    search_res = (await client.get("/api/v1/inbox?q=HydTech", headers=headers)).json()
    assert len(search_res["items"]) == 1
    msg1_id = search_res["items"][0]["id"]

    read_resp = await client.post(f"/api/v1/inbox/{msg1_id}/read", headers=headers)
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True

    # 5. Dashboard reflects real metrics
    dash = (await client.get("/api/v1/dashboard/summary", headers=headers)).json()
    assert dash["replies_received"] == 2
    assert dash["unread_replies"] == 1
    assert dash["matched_conversations"] == 2
    assert dash["unmatched_messages"] == 1
    await mock_http.aclose()
