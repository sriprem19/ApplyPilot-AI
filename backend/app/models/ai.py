"""Structured Pydantic schemas for optional AI recruiter reply analysis."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.core.constants import ApplicationStatus
from app.models.common import AppBaseModel


class ReplyClassification(StrEnum):
    INTERVIEW_INVITATION = "interview_invitation"
    APPLICATION_RECEIVED = "application_received"
    INFORMATION_REQUESTED = "information_requested"
    REJECTION = "rejection"
    INTERNSHIP_OPPORTUNITY = "internship_opportunity"
    FOLLOW_UP_REQUIRED = "follow_up_required"
    POSITIVE_RESPONSE = "positive_response"
    OTHER = "other"


class ReplyAnalysisOut(AppBaseModel):
    summary: str = Field(min_length=1, max_length=600)
    classification: ReplyClassification = ReplyClassification.OTHER
    sentiment: Literal["positive", "neutral", "negative", "mixed"] = "neutral"
    priority: Literal["high", "medium", "low"] = "medium"
    important_dates: list[str] = Field(default_factory=list)
    required_action: str = Field(default="Review email manually.")
    suggested_follow_up: str = Field(default="None")
    suggested_application_status: ApplicationStatus | None = None
    confidence_score: float = Field(default=0.5, ge=0.0, le=1.0)
    provider: str = "none"
    model: str = ""
    analyzed_at: datetime


class AIStatusResponse(AppBaseModel):
    provider: Literal["none", "groq", "gemini", "openai_compatible"]
    configured: bool
    enabled: bool
    model: str = ""


class AIConfigUpdateRequest(AppBaseModel):
    provider: Literal["none", "groq", "gemini", "openai_compatible"]
    model: str = Field(default="", max_length=120)


class ApplyStatusRequest(AppBaseModel):
    status: ApplicationStatus
    confirmed: bool = False
