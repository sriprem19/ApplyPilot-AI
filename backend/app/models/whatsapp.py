"""Pydantic schemas for Meta WhatsApp Cloud API configuration and notifications."""

from datetime import datetime
from pydantic import Field

from app.models.common import AppBaseModel


class WhatsAppStatusResponse(AppBaseModel):
    configured: bool
    enabled: bool
    business_phone_number_id: str | None = None
    recipient_number: str | None = None
    notify_unmatched: bool = False
    template_name: str
    template_language: str
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_failure_error: str | None = None


class WhatsAppConfigUpdateRequest(AppBaseModel):
    recipient_number: str = Field(min_length=8, max_length=20)
    enabled: bool = True
    notify_unmatched: bool = False


class WhatsAppNotificationOut(AppBaseModel):
    id: str
    company_name: str | None = None
    recruiter_email: str | None = None
    preview_text: str
    recipient_number: str
    status: str
    failure_kind: str | None = None
    error_message: str | None = None
    whatsapp_message_id: str | None = None
    retry_count: int = 0
    is_test: bool = False
    created_at: datetime
    sent_at: datetime | None = None
    delivered_at: datetime | None = None


class WhatsAppRetryRequest(AppBaseModel):
    confirmed: bool = False
