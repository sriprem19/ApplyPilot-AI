"""Safe integration status and immutable email template endpoints."""

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.constants import IMMUTABLE_EMAIL_TEMPLATE
from app.db.client import get_database, mongo_manager
from app.models.auth import UserPublic
from app.models.domain import EmailTemplateDocument
from app.models.health import IntegrationItemStatus, IntegrationsStatusResponse
from app.services.ai_service import AIService
from app.services.gmail_service import GmailService
from app.services.whatsapp_service import WhatsAppService
from pymongo.asynchronous.database import AsyncDatabase


router = APIRouter(prefix="/settings", tags=["Settings"])


@router.get("/integrations", response_model=IntegrationsStatusResponse)
async def get_integrations_status(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> IntegrationsStatusResponse:
    """Return connection and configuration status without exposing any secrets or tokens."""
    settings = get_settings()
    db_connected = await mongo_manager.ping()
    gmail_status = await GmailService(db).get_status(user_id=current_user.id)
    wa_status = await WhatsAppService(db).get_status(user_id=current_user.id)
    ai_status = await AIService(db).get_status(user_id=current_user.id)

    resume_configured = (
        settings.RESUME_STORAGE_BACKEND == "local"
        or bool(settings.S3_BUCKET_NAME and settings.S3_ACCESS_KEY_ID and settings.S3_SECRET_ACCESS_KEY)
    )

    items = [
        IntegrationItemStatus(
            key="mongodb",
            name="MongoDB Atlas / Database",
            configured=bool(settings.MONGODB_URI),
            connected=db_connected,
            phase="Phase 1",
            details=f"Database: {settings.MONGODB_DB_NAME}",
        ),
        IntegrationItemStatus(
            key="resume_storage",
            name="Resume PDF Storage",
            configured=resume_configured,
            connected=settings.RESUME_STORAGE_BACKEND == "local",
            phase="Phase 3",
            details=f"Private {settings.RESUME_STORAGE_BACKEND} storage active",
        ),
        IntegrationItemStatus(
            key="gmail",
            name="Gmail API (OAuth 2.0)",
            configured=settings.is_gmail_configured,
            connected=gmail_status.connected,
            phase="Phase 4",
            details=(
                f"Connected as {gmail_status.email}"
                if gmail_status.connected and gmail_status.email
                else "Configured — click Connect Gmail below"
                if settings.is_gmail_configured
                else "Not configured — set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and GOOGLE_REDIRECT_URI"
            ),
        ),
        IntegrationItemStatus(
            key="whatsapp",
            name="Meta WhatsApp Cloud API",
            configured=wa_status.configured,
            connected=wa_status.enabled,
            phase="Phase 7",
            details=(
                f"Active alerts to {wa_status.recipient_number}"
                if wa_status.enabled and wa_status.recipient_number
                else "Configured — enable notifications below"
                if wa_status.configured
                else "Not configured — set Meta WhatsApp credentials in backend/.env"
            ),
        ),
        IntegrationItemStatus(
            key="ai_provider",
            name="AI Provider (Optional)",
            configured=ai_status.configured,
            connected=ai_status.enabled,
            phase="Phase 8",
            details=(
                f"Active: {ai_status.provider} ({ai_status.model})"
                if ai_status.enabled
                else f"Provider: {ai_status.provider} (optional — app works fully without AI)"
            ),
        ),
    ]
    return IntegrationsStatusResponse(items=items)


@router.get("/email-template", response_model=EmailTemplateDocument)
async def get_immutable_email_template(
    _: UserPublic = Depends(get_current_user),
) -> EmailTemplateDocument:
    """Return the read-only, immutable internship application email template."""
    return EmailTemplateDocument(**IMMUTABLE_EMAIL_TEMPLATE)
