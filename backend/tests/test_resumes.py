"""Tests for browser-based PDF resume upload, validation, private storage isolation, and deletion."""

from pathlib import Path
from httpx import AsyncClient
import pytest

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.services.storage import LocalPrivateResumeStorage


SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
SAMPLE_PDF_2 = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Version 2 >>\nendobj\n%%EOF\n"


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


async def test_resume_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/resumes")).status_code == 401
    assert (
        await client.post(
            "/api/v1/resumes",
            files={"file": ("resume.pdf", SAMPLE_PDF, "application/pdf")},
        )
    ).status_code == 401
    assert (await client.get("/api/v1/resumes/abc/download")).status_code == 401
    assert (await client.delete("/api/v1/resumes/abc")).status_code == 401


async def test_pdf_upload_validation_download_default_and_delete(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Reject non-PDF magic bytes disguised as .pdf
    fake_pdf = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("fake.pdf", b"NOT A REAL PDF", "application/pdf")},
    )
    assert fake_pdf.status_code == 400

    # Upload valid PDF 1 (auto-becomes default)
    up1 = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume_v1.pdf", SAMPLE_PDF, "application/pdf")},
        data={"set_as_default": "false"},
    )
    assert up1.status_code == 201
    r1 = up1.json()
    assert r1["filename"] == "Prem_Resume_v1.pdf"
    assert r1["is_default"] is True
    assert "storage_key" not in r1  # Never expose private storage keys

    # Verify stored privately in isolated temp dir
    settings = get_settings()
    stored_files = list(Path(settings.RESUME_LOCAL_DIR).glob("*.pdf"))
    assert len(stored_files) == 1

    # Upload valid PDF 2 and switch default
    up2 = await client.post(
        "/api/v1/resumes",
        headers=headers,
        files={"file": ("Prem_Resume_v2.pdf", SAMPLE_PDF_2, "application/pdf")},
        data={"set_as_default": "false"},
    )
    assert up2.status_code == 201
    r2 = up2.json()
    assert r2["is_default"] is False

    set_def = await client.post(f"/api/v1/resumes/{r2['id']}/default", headers=headers)
    assert set_def.status_code == 200
    assert set_def.json()["is_default"] is True

    # Secure download returns exact PDF bytes
    dl = await client.get(f"/api/v1/resumes/{r2['id']}/download?disposition=attachment", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.content == SAMPLE_PDF_2

    # Delete r2 -> r1 should be promoted or r2 removed from disk
    del_resp = await client.delete(f"/api/v1/resumes/{r2['id']}", headers=headers)
    assert del_resp.status_code == 204
    assert len(list(Path(settings.RESUME_LOCAL_DIR).glob("*.pdf"))) == 1


async def test_storage_adapter_blocks_path_traversal(tmp_path: Path) -> None:
    storage = LocalPrivateResumeStorage(str(tmp_path))
    with pytest.raises(AppError):
        await storage.read("../../etc/passwd")
    with pytest.raises(AppError):
        await storage.save("../escape.pdf", SAMPLE_PDF)
