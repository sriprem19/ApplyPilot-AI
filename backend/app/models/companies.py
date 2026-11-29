"""Pydantic schemas for companies, contacts, and browser CSV import."""

from datetime import datetime
from pydantic import EmailStr, Field

from app.models.common import AppBaseModel


class ContactOut(AppBaseModel):
    id: str
    company_id: str
    name: str | None = None
    role: str | None = None
    email: EmailStr
    phone: str | None = None
    source: str | None = None
    contact_type: str | None = None
    contact_category: str | None = None
    verification_evidence: str | None = None
    careers_url: str | None = None
    created_at: datetime
    updated_at: datetime


class CompanyWithContactsOut(AppBaseModel):
    id: str
    name: str
    industry: str | None = None
    location: str = "Hyderabad, India"
    website: str | None = None
    careers_url: str | None = None
    notes: str | None = None
    contacts: list[ContactOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CompanyListResponse(AppBaseModel):
    items: list[CompanyWithContactsOut]
    total_companies: int
    total_contacts: int


class CompanyCreateRequest(AppBaseModel):
    name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=300)
    location: str = Field(default="Hyderabad, India", max_length=300)
    website: str | None = Field(default=None, max_length=500)
    careers_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)
    initial_contact_email: EmailStr | None = None
    initial_contact_name: str | None = Field(default=None, max_length=120)
    initial_contact_role: str | None = Field(default=None, max_length=120)


class CompanyUpdateRequest(AppBaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=300)
    website: str | None = Field(default=None, max_length=500)
    careers_url: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)


class ContactCreateRequest(AppBaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    source: str | None = Field(default="manual", max_length=200)
    contact_type: str | None = Field(default=None, max_length=200)
    contact_category: str | None = Field(default=None, max_length=200)
    verification_evidence: str | None = Field(default=None, max_length=500)
    careers_url: str | None = Field(default=None, max_length=500)


class ContactUpdateRequest(AppBaseModel):
    email: EmailStr | None = None
    name: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    contact_type: str | None = Field(default=None, max_length=200)
    contact_category: str | None = Field(default=None, max_length=200)
    verification_evidence: str | None = Field(default=None, max_length=500)


class CsvValidContactItem(AppBaseModel):
    row_number: int
    company_name: str
    industry: str | None = None
    location: str = "Hyderabad, India"
    email: EmailStr
    contact_name: str | None = None
    contact_role: str | None = None
    contact_type: str | None = None
    website: str | None = None
    careers_url: str | None = None
    verification_evidence: str | None = None
    contact_category: str | None = None
    company_exists: bool = False


class CsvIssueItem(AppBaseModel):
    row_number: int
    company_name: str = ""
    raw_email: str = ""
    reason: str


class CsvPreviewResponse(AppBaseModel):
    filename: str
    detected_encoding: str
    total_rows: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    companies_to_create: int
    valid_contacts: list[CsvValidContactItem]
    invalid_records: list[CsvIssueItem]
    duplicate_records: list[CsvIssueItem]


class CsvConfirmRequest(AppBaseModel):
    filename: str = "uploaded.csv"
    contacts: list[CsvValidContactItem]


class CsvConfirmResponse(AppBaseModel):
    companies_created: int
    companies_matched: int
    contacts_created: int
    duplicates_skipped: int
    invalid_skipped: int
    applications_initialized: int
