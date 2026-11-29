"""Single-user authentication service with rate limiting and bootstrap."""

import logging
from fastapi import status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import (
    SlidingWindowRateLimiter,
    create_access_token,
    hash_password,
    verify_password,
)
from app.db.repositories.users import UserRepository
from app.models.auth import TokenResponse, UserPublic


logger = logging.getLogger(__name__)

_settings = get_settings()
login_rate_limiter = SlidingWindowRateLimiter(
    max_attempts=_settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
    window_seconds=_settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
)


def _to_user_public(doc: dict) -> UserPublic:
    return UserPublic(
        id=doc["id"],
        email=doc["email"],
        full_name=doc["full_name"],
        is_active=doc.get("is_active", True),
        created_at=doc["created_at"],
    )


class AuthService:
    """Handles single-user setup, credential verification, and token issuance."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.users = UserRepository(db)

    async def is_setup_required(self) -> bool:
        return not await self.users.any_user_exists()

    async def bootstrap_from_env_if_configured(self) -> None:
        """Create initial user from ADMIN_EMAIL/ADMIN_PASSWORD if DB has no users."""
        settings = get_settings()
        if not settings.ADMIN_EMAIL or not settings.ADMIN_PASSWORD:
            return
        if await self.users.any_user_exists():
            return
        if len(settings.ADMIN_PASSWORD) < 8:
            logger.warning("ADMIN_PASSWORD is shorter than 8 characters; skipping auto-bootstrap.")
            return
        await self.users.create_user(
            email=settings.ADMIN_EMAIL,
            full_name=settings.ADMIN_FULL_NAME,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
        )
        logger.info("Bootstrapped initial single-user account from environment configuration.")

    async def setup_initial_account(
        self, *, email: str, password: str, full_name: str
    ) -> TokenResponse:
        """Register the single user account when none exists yet."""
        if await self.users.any_user_exists():
            raise AppError(
                "Account setup has already been completed. Please sign in.",
                status_code=status.HTTP_409_CONFLICT,
                code="setup_already_completed",
            )
        user_doc = await self.users.create_user(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
        )
        token, expires_in = create_access_token(
            subject=user_doc["id"],
            extra_claims={"email": user_doc["email"]},
        )
        return TokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=_to_user_public(user_doc),
        )

    async def authenticate(self, *, email: str, password: str, client_ip: str) -> TokenResponse:
        """Verify credentials with sliding-window rate limiting."""
        rate_key = f"{client_ip}:{email.strip().lower()}"
        allowed, retry_after = login_rate_limiter.is_allowed(rate_key)
        if not allowed:
            raise AppError(
                f"Too many failed login attempts. Try again in {retry_after} seconds.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="rate_limited",
            )

        user_doc = await self.users.get_by_email(email)
        if not user_doc or not verify_password(password, user_doc["password_hash"]):
            login_rate_limiter.record_failure(rate_key)
            raise AppError(
                "Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="invalid_credentials",
            )

        if not user_doc.get("is_active", True):
            raise AppError(
                "Account is disabled.",
                status_code=status.HTTP_403_FORBIDDEN,
                code="account_disabled",
            )

        login_rate_limiter.reset(rate_key)
        token, expires_in = create_access_token(
            subject=user_doc["id"],
            extra_claims={"email": user_doc["email"]},
        )
        return TokenResponse(
            access_token=token,
            expires_in=expires_in,
            user=_to_user_public(user_doc),
        )
