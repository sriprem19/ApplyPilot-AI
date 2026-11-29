"""Authenticated Campaign preparation, preview, approval, and queue control APIs."""

from fastapi import APIRouter, Depends, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.campaigns import (
    CampaignCreateRequest,
    CampaignOut,
    CampaignPreviewResponse,
    CampaignRetryRequest,
    CampaignStartRequest,
)
from app.models.gmail import SingleRecipientSendRequest, SingleRecipientSendResponse
from app.services.campaigns_service import CampaignsService


router = APIRouter(prefix="/campaigns", tags=["Campaigns"])


@router.get("", response_model=list[CampaignOut])
async def list_campaigns(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> list[CampaignOut]:
    """List prepared, active, paused, completed, or cancelled campaigns with progress."""
    return await CampaignsService(db).list_campaigns(owner_id=current_user.id)


@router.post("", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    payload: CampaignCreateRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Prepare a campaign draft using imported contacts and a selected/default resume."""
    return await CampaignsService(db).create_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        payload=payload,
    )


@router.get("/{campaign_id}/preview", response_model=CampaignPreviewResponse)
async def preview_campaign(
    campaign_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignPreviewResponse:
    """Preview exact recipients, immutable subject/body, attached resume, and per-recipient status."""
    return await CampaignsService(db).preview_campaign(
        owner_id=current_user.id,
        campaign_id=campaign_id,
    )


@router.post("/{campaign_id}/approve", response_model=CampaignOut)
async def approve_campaign(
    campaign_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Explicitly approve a prepared campaign."""
    return await CampaignsService(db).approve_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
    )


@router.post("/{campaign_id}/start", response_model=CampaignOut)
async def start_campaign(
    campaign_id: str,
    payload: CampaignStartRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Start controlled sequential campaign sending (requires explicit confirmation & Gmail)."""
    return await CampaignsService(db).start_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
        confirmed=payload.confirmed,
    )


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
async def pause_campaign(
    campaign_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Pause an actively sending campaign."""
    return await CampaignsService(db).pause_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
    )


@router.post("/{campaign_id}/resume", response_model=CampaignOut)
async def resume_campaign(
    campaign_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Resume a paused campaign."""
    return await CampaignsService(db).resume_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
    )


@router.post("/{campaign_id}/cancel", response_model=CampaignOut)
async def cancel_campaign(
    campaign_id: str,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Cancel all remaining unsent recipients in a campaign."""
    return await CampaignsService(db).cancel_campaign(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
    )


@router.post("/{campaign_id}/retry", response_model=CampaignOut)
async def retry_campaign_failures(
    campaign_id: str,
    payload: CampaignRetryRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> CampaignOut:
    """Retry failed recipients (permanent/ambiguous failures require explicit confirmation)."""
    return await CampaignsService(db).retry_failed_recipients(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
        payload=payload,
    )


@router.post("/{campaign_id}/send-recipient", response_model=SingleRecipientSendResponse)
async def send_single_campaign_recipient(
    campaign_id: str,
    payload: SingleRecipientSendRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> SingleRecipientSendResponse:
    """Send one approved recipient email from an approved campaign via Gmail API."""
    return await CampaignsService(db).send_single_recipient(
        owner_id=current_user.id,
        owner_email=current_user.email,
        campaign_id=campaign_id,
        contact_id=payload.contact_id,
        approved=payload.approved,
    )
