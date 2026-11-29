"""Authentication request and response models."""

from datetime import datetime
from pydantic import EmailStr, Field

from app.models.common import AppBaseModel


class SetupAccountRequest(AppBaseModel):
    """First-time single-user setup payload."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="Punna Sri Prem", min_length=2, max_length=120)


class LoginRequest(AppBaseModel):
    """Login credentials."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserPublic(AppBaseModel):
    """Safe user representation without password hash."""

    id: str
    email: EmailStr
    full_name: str
    is_active: bool
    created_at: datetime


class TokenResponse(AppBaseModel):
    """JWT token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class AuthStatusResponse(AppBaseModel):
    """Indicates whether initial single-user setup is required."""

    setup_required: bool
