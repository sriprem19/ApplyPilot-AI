"""Pydantic schemas for campaign preparation, preview, and explicit approval."""

from datetime import datetime
from pydantic import Field

from app.core.constants import CampaignStatus, EmailDeliveryStatus
from app.models.common import AppBaseModel
from app.models.resumes import ResumeOut


class CampaignCreateRequest(AppBaseModel):
    name: str = Field(min_length=1, max_length=200)
    contact_ids: list[str] = Field(min_length=1, max_length=500)
    resume_id: str | None = None


class CampaignRecipientPreview(AppBaseModel):
    contact_id: str
    company_id: str
    company_name: str
    contact_name: str | None = None
    recipient_email: str
    delivery_status: EmailDeliveryStatus
    failure_kind: str | None = None
    error_message: str | None = None
    gmail_message_id: str | None = None
    gmail_thread_id: str | None = None
    sent_at: datetime | None = None


class CampaignProgressCounts(AppBaseModel):
    total_recipients: int = 0
    pending: int = 0
    processing: int = 0
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    cancelled: int = 0
    progress_percentage: float = 0.0


class CampaignStartRequest(AppBaseModel):
    confirmed: bool = False


class CampaignRetryRequest(AppBaseModel):
    contact_ids: list[str] | None = None
    include_permanent_or_ambiguous: bool = False
    confirmed: bool = False


class CampaignOut(AppBaseModel):
    id: str
    name: str
    template_key: str
    template_version: str
    resume_id: str
    resume_filename: str
    status: CampaignStatus
    total_recipients: int
    approved_at: datetime | None = None
    started_at: datetime | None = None
    paused_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    progress: CampaignProgressCounts | None = None


class CampaignPreviewResponse(AppBaseModel):
    campaign: CampaignOut
    subject: str
    body: str
    template_immutable: bool = True
    resume: ResumeOut
    recipients: list[CampaignRecipientPreview]
