"""Pydantic schemas for Recruiter Inbox and Gmail synchronization."""

from datetime import datetime
from pydantic import Field

from app.models.ai import ReplyAnalysisOut
from app.models.common import AppBaseModel


class OriginalApplicationContext(AppBaseModel):
    application_id: str | None = None
    application_status: str | None = None
    sent_at: datetime | None = None
    received_at: datetime | None = None
    campaign_id: str | None = None
    gmail_message_id: str | None = None


class IncomingMessageOut(AppBaseModel):
    id: str
    gmail_message_id: str
    gmail_thread_id: str
    sender_name: str | None = None
    sender_email: str
    recipient_email: str | None = None
    subject: str
    snippet: str
    body_text: str
    received_at: datetime
    is_read: bool
    matched: bool
    match_reason: str | None = None
    company_id: str | None = None
    company_name: str | None = None
    contact_id: str | None = None
    gmail_url: str
    application_context: OriginalApplicationContext | None = None
    ai_analysis: ReplyAnalysisOut | None = None


class InboxListResponse(AppBaseModel):
    items: list[IncomingMessageOut] = Field(default_factory=list)
    total_count: int = 0
    unread_count: int = 0
    matched_count: int = 0
    unmatched_count: int = 0


class SyncInboxResponse(AppBaseModel):
    mode: str
    messages_scanned: int
    new_messages_ingested: int
    matched_replies: int
    unmatched_messages: int
    history_id: str | None = None
