"""Pydantic schemas for browser PDF resume upload and management."""

from datetime import datetime
from app.models.common import AppBaseModel


class ResumeOut(AppBaseModel):
    """Safe resume metadata exposed to the frontend (never exposes storage_key or local paths)."""

    id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    is_default: bool
    storage_backend: str
    created_at: datetime
    updated_at: datetime


class ResumeListResponse(AppBaseModel):
    items: list[ResumeOut]
    default_resume_id: str | None = None
