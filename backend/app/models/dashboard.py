"""Dashboard analytics and summary models."""

from datetime import datetime
from pydantic import Field

from app.models.common import AppBaseModel


class StatusCount(AppBaseModel):
    """Count of applications per status for chart rendering."""

    status: str
    count: int


class RecentActivityItem(AppBaseModel):
    """Recent activity item from audit/email/application events."""

    id: str
    type: str
    title: str
    description: str
    timestamp: datetime


class DashboardSummaryResponse(AppBaseModel):
    """Live dashboard metrics derived from MongoDB collections."""

    total_companies: int = 0
    total_contacts: int = 0
    uploaded_resumes: int = 0
    total_campaigns: int = 0
    emails_sent: int = 0
    failed_emails: int = 0
    replies_received: int = 0
    unread_replies: int = 0
    matched_conversations: int = 0
    unmatched_messages: int = 0
    interviews: int = 0
    response_rate: float = 0.0
    status_breakdown: list[StatusCount] = Field(default_factory=list)
    recent_activity: list[RecentActivityItem] = Field(default_factory=list)
