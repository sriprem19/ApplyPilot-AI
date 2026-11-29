"""Authenticated Companies, Contacts, and Browser CSV Upload API routes."""

from pathlib import Path
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.companies import (
    CompanyCreateRequest,
    CompanyListResponse,
    CompanyUpdateRequest,
    CompanyWithContactsOut,
    ContactCreateRequest,
    ContactOut,
    ContactUpdateRequest,
    CsvConfirmRequest,
    CsvConfirmResponse,
    CsvPreviewResponse,
)
from app.services.companies_service import CompaniesService


router = APIRouter(prefix="/companies", tags=["Companies & Contacts"])


@router.post("/csv/preview", response_model=CsvPreviewResponse)
async def preview_csv_upload(
    file: UploadFile = File(...),
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CsvPreviewResponse:
    """Upload a CSV from the browser and preview valid, invalid, and duplicate contacts."""
    settings = get_settings()
    filename = Path(file.filename or "upload.csv").name
    if not filename.lower().endswith(".csv"):
        raise AppError(
            "Only .csv files are accepted.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_file_extension",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > settings.MAX_CSV_UPLOAD_BYTES:
        raise AppError(
            f"CSV file exceeds maximum allowed size of {settings.MAX_CSV_UPLOAD_BYTES // (1024 * 1024)} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            code="file_too_large",
        )

    return await CompaniesService(db).preview_csv(filename=filename, raw_bytes=raw_bytes)


@router.post("/csv/confirm", response_model=CsvConfirmResponse)
async def confirm_csv_import(
    payload: CsvConfirmRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CsvConfirmResponse:
    """Persist reviewed valid companies and contacts to MongoDB."""
    return await CompaniesService(db).confirm_csv_import(
        payload=payload,
        user_email=current_user.email,
    )


@router.get("", response_model=CompanyListResponse)
async def list_companies(
    q: str = Query(default="", max_length=200),
    industry: str = Query(default="", max_length=200),
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CompanyListResponse:
    """List companies with their associated contacts, supporting search and industry filtering."""
    return await CompaniesService(db).list_companies(search=q, industry=industry)


@router.post("", response_model=CompanyWithContactsOut, status_code=status.HTTP_201_CREATED)
async def create_company(
    payload: CompanyCreateRequest,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CompanyWithContactsOut:
    """Create a company manually (with optional initial contact)."""
    return await CompaniesService(db).create_company(payload)


@router.patch("/{company_id}", response_model=CompanyWithContactsOut)
async def update_company(
    company_id: str,
    payload: CompanyUpdateRequest,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CompanyWithContactsOut:
    """Update company details."""
    return await CompaniesService(db).update_company(company_id, payload)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company(
    company_id: str,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> None:
    """Delete a company and its associated contacts."""
    await CompaniesService(db).delete_company(company_id)


@router.post("/{company_id}/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
async def add_contact(
    company_id: str,
    payload: ContactCreateRequest,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ContactOut:
    """Add a new contact to an existing company."""
    return await CompaniesService(db).add_contact(company_id, payload)


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
async def update_contact(
    contact_id: str,
    payload: ContactUpdateRequest,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ContactOut:
    """Edit an existing contact."""
    return await CompaniesService(db).update_contact(contact_id, payload)


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contact(
    contact_id: str,
    _: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> None:
    """Delete a contact."""
    await CompaniesService(db).delete_contact(contact_id)
