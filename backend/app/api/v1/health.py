"""Health check endpoint."""

from datetime import UTC, datetime
from fastapi import APIRouter

from app.core.config import get_settings
from app.db.client import mongo_manager
from app.models.health import HealthCheckResponse


router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthCheckResponse)
async def health_check() -> HealthCheckResponse:
    """Return service and MongoDB connectivity status."""
    settings = get_settings()
    db_ok = await mongo_manager.ping()
    return HealthCheckResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.APP_NAME,
        environment=settings.APP_ENV,
        database="connected" if db_ok else "disconnected",
        timestamp=datetime.now(UTC),
    )
