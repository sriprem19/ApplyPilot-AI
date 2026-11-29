"""Health check and integration status models."""

from datetime import datetime
from typing import Literal
from pydantic import Field

from app.models.common import AppBaseModel


class HealthCheckResponse(AppBaseModel):
    """API health check payload."""

    status: Literal["ok", "degraded"]
    app_name: str
    environment: str
    database: Literal["connected", "disconnected"]
    timestamp: datetime


class IntegrationItemStatus(AppBaseModel):
    """Safe status of an external integration (never exposes secrets)."""

    key: str
    name: str
    configured: bool
    connected: bool
    phase: str
    details: str = Field(default="")


class IntegrationsStatusResponse(AppBaseModel):
    """Aggregated safe integration statuses."""

    items: list[IntegrationItemStatus]
