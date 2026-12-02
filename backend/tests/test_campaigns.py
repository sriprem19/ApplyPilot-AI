"""Tests for campaign preparation, immutable template preview, and explicit approval (no sending)."""

from httpx import AsyncClient

from app.core.constants import IMMUTABLE_EMAIL_SUBJECT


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


async def test_campaign_prepare_preview_and_approve(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # 1. Import a company via CSV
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

    # 2. Upload resume PDF
    await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume.pdf", SAMPLE_PDF, "application/pdf")},
    )

    # 3. Create campaign draft
    camp_resp = await client.post(
        "/api/v1/campaigns",
        headers=headers,
        json={"name": "Batch 1", "contact_ids": [contact_id]},
    )
    assert camp_resp.status_code == 201
    camp = camp_resp.json()
    assert camp["status"] == "pending_approval"

    # 4. Preview campaign verifies immutable subject/body & attached resume
    preview_resp = await client.get(f"/api/v1/campaigns/{camp['id']}/preview", headers=headers)
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["subject"] == IMMUTABLE_EMAIL_SUBJECT
    assert "Dear Hiring Team," in preview["body"]
    assert preview["resume"]["filename"] == "Prem_Resume.pdf"
    assert preview["recipients"][0]["delivery_status"] == "pending_approval"

    # 5. Approve campaign (still does not send any email)
    approve_resp = await client.post(f"/api/v1/campaigns/{camp['id']}/approve", headers=headers)
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"
    assert approve_resp.json()["approved_at"] is not None

    # 6. Dashboard reflects real counts and zero fake sent emails
    dash = (await client.get("/api/v1/dashboard/summary", headers=headers)).json()
    assert dash["total_companies"] == 1
    assert dash["total_contacts"] == 1
    assert dash["uploaded_resumes"] == 1
    assert dash["total_campaigns"] == 1
    assert dash["emails_sent"] == 0
    assert dash["replies_received"] == 0
