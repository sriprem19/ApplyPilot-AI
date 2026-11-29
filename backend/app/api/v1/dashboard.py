"""Dashboard analytics endpoints backed by real MongoDB collection counts."""

from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.core.constants import ApplicationStatus, EmailDeliveryStatus
from app.db import collections
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.dashboard import DashboardSummaryResponse, RecentActivityItem, StatusCount


router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> DashboardSummaryResponse:
    """Compute live dashboard metrics directly from MongoDB collections."""
    total_companies = await db[collections.COMPANIES].count_documents({})
    total_contacts = await db[collections.CONTACTS].count_documents({})
    uploaded_resumes = await db[collections.RESUMES].count_documents({"owner_id": current_user.id})
    total_campaigns = await db[collections.CAMPAIGNS].count_documents({"owner_id": current_user.id})
    emails_sent = await db[collections.EMAIL_LOGS].count_documents(
        {"delivery_status": EmailDeliveryStatus.SENT}
    )
    failed_emails = await db[collections.EMAIL_LOGS].count_documents(
        {"delivery_status": EmailDeliveryStatus.FAILED}
    )
    replies_received = await db[collections.INCOMING_MESSAGES].count_documents(
        {"owner_id": current_user.id, "matched": True}
    )
    unread_replies = await db[collections.INCOMING_MESSAGES].count_documents(
        {"owner_id": current_user.id, "matched": True, "is_read": False}
    )
    matched_conversations = await db[collections.EMAIL_THREADS].count_documents({})
    unmatched_messages = await db[collections.INCOMING_MESSAGES].count_documents(
        {"owner_id": current_user.id, "matched": False}
    )
    interviews = await db[collections.APPLICATIONS].count_documents(
        {"status": ApplicationStatus.INTERVIEW}
    )

    response_rate = round((replies_received / emails_sent) * 100, 1) if emails_sent > 0 else 0.0

    # Aggregate application status counts
    status_breakdown: list[StatusCount] = []
    for app_status in ApplicationStatus:
        count = await db[collections.APPLICATIONS].count_documents({"status": app_status.value})
        status_breakdown.append(StatusCount(status=app_status.value, count=count))

    # Recent activity from audit_logs
    cursor = db[collections.AUDIT_LOGS].find({}).sort("created_at", -1).limit(10)
    recent_docs = await cursor.to_list(length=10)
    recent_activity = [
        RecentActivityItem(
            id=str(doc["_id"]),
            type=doc.get("action", "event"),
            title=doc.get("title", "Activity"),
            description=doc.get("description", ""),
            timestamp=doc["created_at"],
        )
        for doc in recent_docs
    ]

    return DashboardSummaryResponse(
        total_companies=total_companies,
        total_contacts=total_contacts,
        uploaded_resumes=uploaded_resumes,
        total_campaigns=total_campaigns,
        emails_sent=emails_sent,
        failed_emails=failed_emails,
        replies_received=replies_received,
        unread_replies=unread_replies,
        matched_conversations=matched_conversations,
        unmatched_messages=unmatched_messages,
        interviews=interviews,
        response_rate=response_rate,
        status_breakdown=status_breakdown,
        recent_activity=recent_activity,
    )
