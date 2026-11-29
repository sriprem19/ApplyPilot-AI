"""Core domain models representing all MongoDB collections."""

from datetime import datetime
from pydantic import EmailStr, Field

from app.core.constants import ApplicationStatus, CampaignStatus, EmailDeliveryStatus
from app.models.common import AppBaseModel, TimestampMixin


class CompanyDocument(TimestampMixin):
    id: str
    name: str
    normalized_name: str
    website: str | None = None
    location: str = "Hyderabad, India"
    industry: str | None = None
    notes: str | None = None


class ContactDocument(TimestampMixin):
    id: str
    company_id: str
    name: str | None = None
    role: str | None = None
    email: EmailStr
    phone: str | None = None
    source: str | None = None
    verification_status: str | None = None


class ResumeDocument(TimestampMixin):
    id: str
    filename: str
    storage_backend: str
    storage_key: str
    content_type: str = "application/pdf"
    size_bytes: int
    sha256: str
    is_default: bool = False


class EmailTemplateDocument(AppBaseModel):
    key: str
    version: str
    subject: str
    body: str
    sha256: str
    immutable: bool = True


class CampaignDocument(TimestampMixin):
    id: str
    name: str
    template_key: str
    template_version: str
    resume_id: str
    status: CampaignStatus = CampaignStatus.DRAFT
    total_recipients: int = 0
    sent_count: int = 0
    failed_count: int = 0


class EmailLogDocument(TimestampMixin):
    id: str
    campaign_id: str
    company_id: str
    contact_id: str
    recipient_email: EmailStr
    delivery_status: EmailDeliveryStatus = EmailDeliveryStatus.PENDING_APPROVAL
    gmail_message_id: str | None = None
    gmail_thread_id: str | None = None
    error_message: str | None = None
    approved_at: datetime | None = None
    sent_at: datetime | None = None


class EmailThreadDocument(TimestampMixin):
    id: str
    gmail_thread_id: str
    company_id: str
    contact_id: str
    application_id: str | None = None
    subject: str
    snippet: str | None = None
    is_read: bool = False
    last_message_at: datetime | None = None


class ApplicationDocument(TimestampMixin):
    id: str
    company_id: str
    contact_id: str
    status: ApplicationStatus = ApplicationStatus.NOT_APPLIED
    notes: str | None = None
    last_status_change_at: datetime | None = None


class NotificationDocument(TimestampMixin):
    id: str
    channel: str = "whatsapp"
    event_type: str
    recipient: str
    status: str = "pending"
    error_message: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
