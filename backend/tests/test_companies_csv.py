"""Tests for browser-based CSV upload, preview, validation, duplicates, and company/contact CRUD."""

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
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def test_csv_upload_requires_authentication(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/companies/csv/preview",
        files={"file": ("contacts.csv", b"Company Name,Public Recruitment Email\nAcme,hr@acme.com\n", "text/csv")},
    )
    assert resp.status_code == 401


async def test_csv_preview_and_confirm_with_multi_contacts_and_cp1252(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Includes Windows-1252 en-dash (\u2013 -> 0x96), multiple semicolon-separated emails, invalid email, and duplicate
    csv_text = (
        "Company Name,Industry / Focus,Hyderabad Location / Role Evidence,Public Recruitment Email,Contact Type,Official Website,Official Careers / Hiring Source,Verification Evidence,Contact Category\n"
        "Acme Tech,AI \u2013 Cloud,Hyderabad,hr@acmetech.com; careers@acmetech.com,Careers,https://acmetech.com,https://acmetech.com/careers,Careers page,Public inbox\n"
        "Acme Tech,AI,Hyderabad,hr@acmetech.com,Duplicate in CSV,https://acmetech.com,,,\n"
        "Bad Email Co,IT,Hyderabad,not-an-email,HR,,,,\n"
    )
    raw_bytes = csv_text.encode("cp1252")

    preview_resp = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("hyderabad.csv", raw_bytes, "text/csv")},
    )
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["detected_encoding"] == "cp1252"
    assert preview["valid_count"] == 2
    assert preview["duplicate_count"] == 1
    assert preview["invalid_count"] == 1
    assert preview["companies_to_create"] == 1

    confirm_resp = await client.post(
        "/api/v1/companies/csv/confirm",
        headers=headers,
        json={"filename": preview["filename"], "contacts": preview["valid_contacts"]},
    )
    assert confirm_resp.status_code == 200
    confirm = confirm_resp.json()
    assert confirm["companies_created"] == 1
    assert confirm["contacts_created"] == 2
    assert confirm["applications_initialized"] == 2

    # Re-uploading same CSV detects existing DB duplicates
    second_preview = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("hyderabad.csv", raw_bytes, "text/csv")},
    )
    assert second_preview.status_code == 200
    assert second_preview.json()["valid_count"] == 0
    assert second_preview.json()["duplicate_count"] == 3

    # List companies shows 1 company with 2 contacts
    list_resp = await client.get("/api/v1/companies", headers=headers)
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    assert len(items[0]["contacts"]) == 2


async def test_invalid_csv_rejected(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Wrong extension
    bad_ext = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # Missing required columns
    missing_cols = await client.post(
        "/api/v1/companies/csv/preview",
        headers=headers,
        files={"file": ("bad.csv", b"Foo,Bar\n1,2\n", "text/csv")},
    )
    assert missing_cols.status_code == 400
