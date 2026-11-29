"""AI provider configuration and status endpoints (never exposes API keys)."""

from fastapi import APIRouter, Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.db.client import get_database
from app.models.ai import AIConfigUpdateRequest, AIStatusResponse
from app.models.auth import UserPublic
from app.services.ai_service import AIService


router = APIRouter(prefix="/integrations/ai", tags=["AI Intelligence"])


@router.get("/status", response_model=AIStatusResponse)
async def get_ai_status(
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> AIStatusResponse:
    """Return active AI provider and configuration status without exposing API keys."""
    return await AIService(db).get_status(user_id=current_user.id)


@router.put("/config", response_model=AIStatusResponse)
async def update_ai_config(
    payload: AIConfigUpdateRequest,
    current_user: UserPublic = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> AIStatusResponse:
    """Switch active AI provider (none, groq, gemini, openai_compatible)."""
    return await AIService(db).update_config(user_id=current_user.id, payload=payload)
