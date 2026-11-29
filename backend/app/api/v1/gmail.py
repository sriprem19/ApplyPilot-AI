"""Google OAuth 2.0 and Gmail sending integration routes."""

from urllib.parse import urlencode
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.db.client import get_database
from app.models.auth import UserPublic
from app.models.gmail import (
    GmailAuthUrlResponse,
    GmailConnectionStatusResponse,
    TestEmailRequest,
    TestEmailResponse,
)
from app.services.gmail_service import GmailService


router = APIRouter(prefix="/integrations/gmail", tags=["Gmail Integration"])


@router.get("/status", response_model=GmailConnectionStatusResponse)
async def get_gmail_status(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> GmailConnectionStatusResponse:
    """Return Gmail OAuth connection status without exposing tokens."""
    return await GmailService(db).get_status(user_id=current_user.id)


@router.get("/auth-url", response_model=GmailAuthUrlResponse)
async def get_gmail_auth_url(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> GmailAuthUrlResponse:
    """Generate a Google OAuth 2.0 consent URL with state CSRF protection."""
    return await GmailService(db).create_authorization_url(user_id=current_user.id)


@router.get("/callback")
async def gmail_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncDatabase = Depends(get_database),
) -> RedirectResponse:
    """Handle Google OAuth 2.0 redirect callback and store encrypted tokens."""
    settings = get_settings()
    frontend_settings_url = f"{settings.FRONTEND_APP_URL.rstrip('/')}/settings"

    if error:
        params = urlencode({"gmail": "error", "reason": error})
        return RedirectResponse(url=f"{frontend_settings_url}?{params}", status_code=status.HTTP_302_FOUND)

    if not code or not state:
        params = urlencode({"gmail": "error", "reason": "missing_code_or_state"})
        return RedirectResponse(url=f"{frontend_settings_url}?{params}", status_code=status.HTTP_302_FOUND)

    try:
        await GmailService(db).handle_callback(code=code, state=state)
    except AppError as exc:
        params = urlencode({"gmail": "error", "reason": exc.code})
        return RedirectResponse(url=f"{frontend_settings_url}?{params}", status_code=status.HTTP_302_FOUND)

    return RedirectResponse(url=f"{frontend_settings_url}?gmail=connected", status_code=status.HTTP_302_FOUND)


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_gmail(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> None:
    """Revoke Gmail OAuth token and remove stored credentials."""
    await GmailService(db).disconnect(user_id=current_user.id, actor_email=current_user.email)


@router.post("/test-email", response_model=TestEmailResponse)
async def send_test_email(
    payload: TestEmailRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> TestEmailResponse:
    """Send one real test email with the immutable template and PDF attachment."""
    return await GmailService(db).send_test_email(
        user_id=current_user.id,
        actor_email=current_user.email,
        payload=payload,
    )
