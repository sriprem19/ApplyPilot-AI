"""Authenticated Recruiter Inbox and Gmail synchronization API routes."""

from fastapi import APIRouter, Depends, Query
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.db.client import get_database
from app.models.ai import ApplyStatusRequest
from app.models.auth import UserPublic
from app.models.inbox import InboxListResponse, IncomingMessageOut, SyncInboxResponse
from app.services.inbox_service import InboxService


router = APIRouter(prefix="/inbox", tags=["Recruiter Inbox"])


@router.get("", response_model=InboxListResponse)
async def list_inbox_messages(
    q: str = Query(default="", max_length=200),
    filter: str = Query(default="all", pattern="^(all|matched|unmatched|unread)$"),
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> InboxListResponse:
    """List synchronized incoming messages with search and matched/unmatched/unread filters."""
    return await InboxService(db).list_inbox(
        owner_id=current_user.id,
        search=q,
        filter_mode=filter,
    )


@router.post("/sync", response_model=SyncInboxResponse)
async def sync_gmail_inbox(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> SyncInboxResponse:
    """Trigger immediate Gmail incremental/initial synchronization."""
    return await InboxService(db).sync_gmail(user_id=current_user.id)


@router.post("/{message_id}/read", response_model=IncomingMessageOut)
async def mark_message_read(
    message_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> IncomingMessageOut:
    """Mark an incoming message and its thread as read."""
    return await InboxService(db).mark_as_read(
        owner_id=current_user.id,
        message_id=message_id,
    )


@router.post("/{message_id}/analyze", response_model=IncomingMessageOut)
async def analyze_inbox_message(
    message_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> IncomingMessageOut:
    """Generate or regenerate AI analysis for an incoming message."""
    return await InboxService(db).analyze_message(
        owner_id=current_user.id,
        message_id=message_id,
    )


@router.post("/{message_id}/apply-status", response_model=IncomingMessageOut)
async def apply_suggested_application_status(
    message_id: str,
    payload: ApplyStatusRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> IncomingMessageOut:
    """Explicitly confirm and apply a suggested application status update."""
    return await InboxService(db).apply_suggested_status(
        owner_id=current_user.id,
        actor_email=current_user.email,
        message_id=message_id,
        new_status=payload.status,
        confirmed=payload.confirmed,
    )
