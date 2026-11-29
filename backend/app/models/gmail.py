"""Pydantic schemas for Gmail OAuth 2.0 connection and email sending."""

from datetime import datetime
from pydantic import EmailStr

from app.models.common import AppBaseModel


class GmailAuthUrlResponse(AppBaseModel):
    authorization_url: str


class GmailConnectionStatusResponse(AppBaseModel):
    """Safe Gmail integration status (never exposes access or refresh tokens)."""

    configured: bool
    connected: bool
    reauth_required: bool = False
    email: EmailStr | None = None
    scope: str | None = None
    connected_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_test_email_at: datetime | None = None
    last_test_email_status: str | None = None
    last_test_email_error: str | None = None


class TestEmailRequest(AppBaseModel):
    recipient_email: EmailStr
    resume_id: str | None = None
    approved: bool = False


class TestEmailResponse(AppBaseModel):
    status: str
    recipient_email: EmailStr
    subject: str
    resume_filename: str
    gmail_message_id: str
    gmail_thread_id: str
    sent_at: datetime


class SingleRecipientSendRequest(AppBaseModel):
    contact_id: str
    approved: bool = False


class SingleRecipientSendResponse(AppBaseModel):
    campaign_id: str
    contact_id: str
    recipient_email: EmailStr
    delivery_status: str
    gmail_message_id: str | None = None
    gmail_thread_id: str | None = None
    error_message: str | None = None
    sent_at: datetime | None = None
