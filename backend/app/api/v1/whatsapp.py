"""Meta WhatsApp Cloud API settings, notification history, and webhook routes."""

import hmac
import json
from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.whatsapp import (
    WhatsAppConfigUpdateRequest,
    WhatsAppNotificationOut,
    WhatsAppRetryRequest,
    WhatsAppStatusResponse,
)
from app.services.whatsapp_service import WhatsAppService, verify_meta_signature


router = APIRouter(prefix="/integrations/whatsapp", tags=["WhatsApp Integration"])


@router.get("/status", response_model=WhatsAppStatusResponse)
async def get_whatsapp_status(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> WhatsAppStatusResponse:
    """Return safe WhatsApp configuration and delivery status without exposing tokens."""
    return await WhatsAppService(db).get_status(user_id=current_user.id)


@router.put("/config", response_model=WhatsAppStatusResponse)
async def update_whatsapp_config(
    payload: WhatsAppConfigUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> WhatsAppStatusResponse:
    """Configure owner's WhatsApp recipient number and opt-in settings."""
    return await WhatsAppService(db).update_config(
        user_id=current_user.id,
        actor_email=current_user.email,
        payload=payload,
    )


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_whatsapp(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> None:
    """Disable WhatsApp reply notifications."""
    await WhatsAppService(db).disconnect(
        user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.post("/test", response_model=WhatsAppNotificationOut)
async def send_test_whatsapp_notification(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> WhatsAppNotificationOut:
    """Send one test WhatsApp notification to the owner's configured number."""
    return await WhatsAppService(db).send_test_notification(
        user_id=current_user.id,
        actor_email=current_user.email,
    )


@router.get("/notifications", response_model=list[WhatsAppNotificationOut])
async def list_whatsapp_notifications(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> list[WhatsAppNotificationOut]:
    """List WhatsApp notification history and delivery statuses."""
    return await WhatsAppService(db).list_notifications(user_id=current_user.id)


@router.post("/notifications/{notification_id}/retry", response_model=WhatsAppNotificationOut)
async def retry_whatsapp_notification(
    notification_id: str,
    payload: WhatsAppRetryRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> WhatsAppNotificationOut:
    """Manually retry an eligible failed WhatsApp notification."""
    return await WhatsAppService(db).retry_notification(
        user_id=current_user.id,
        notification_id=notification_id,
        confirmed=payload.confirmed,
    )


@router.get("/webhook")
async def verify_whatsapp_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> Response:
    """Verify Meta WhatsApp webhook subscription challenge."""
    settings = get_settings()
    expected_token = settings.WHATSAPP_VERIFY_TOKEN.strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token is not None
        and hmac.compare_digest(hub_verify_token, expected_token)
        and hub_challenge is not None
        and hub_challenge != ""
    ):
        return Response(content=hub_challenge, media_type="text/plain", status_code=200)
    raise AppError(
        "Webhook verification failed.",
        status_code=status.HTTP_403_FORBIDDEN,
        code="webhook_verification_failed",
    )


@router.post("/webhook")
async def receive_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: AsyncDatabase = Depends(get_database),
) -> dict[str, int | str]:
    """Validate Meta X-Hub-Signature-256 and process delivery status updates idempotently."""
    settings = get_settings()
    raw_body = await request.body()
    if not verify_meta_signature(
        raw_body=raw_body,
        signature_header=x_hub_signature_256,
        app_secret=settings.WHATSAPP_APP_SECRET,
    ):
        raise AppError(
            "Invalid or missing X-Hub-Signature-256.",
            status_code=status.HTTP_403_FORBIDDEN,
            code="invalid_webhook_signature",
        )

    payload = json.loads(raw_body.decode("utf-8"))
    updated = await WhatsAppService(db).process_webhook_payload(payload)
    return {"status": "ok", "updated": updated}
