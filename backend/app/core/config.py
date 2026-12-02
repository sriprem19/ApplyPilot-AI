"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Strongly-typed runtime configuration for ApplyPilot AI."""

    model_config = SettingsConfigDict(
        env_file=_BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=True,
        str_strip_whitespace=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "ApplyPilot AI"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Security & Auth
    JWT_SECRET: str = Field(
        default="dev-insecure-secret-change-before-production-32chars",
        min_length=32,
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=720, ge=5, le=10080)
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=100)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=300, ge=10, le=3600)

    # Optional single-user bootstrap
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    ADMIN_FULL_NAME: str = "Punna Sri Prem"

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # MongoDB
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "applypilot"

    # Phase 2 & 3: Upload Limits & Resume Storage
    MAX_CSV_UPLOAD_BYTES: int = Field(default=5 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    MAX_RESUME_UPLOAD_BYTES: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    RESUME_STORAGE_BACKEND: Literal["local", "s3", "r2"] = "local"
    RESUME_LOCAL_DIR: str = "./storage/resumes"
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET_NAME: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""

    # Phase 5: Controlled Campaign Sending Queue
    CAMPAIGN_SEND_INTERVAL_SECONDS: float = Field(default=3.0, ge=0.0, le=300.0)
    CAMPAIGN_MAX_SENDS_PER_HOUR: int = Field(default=50, ge=1, le=500)

    # Phase 6: Gmail Reply Monitoring
    GMAIL_POLL_ENABLED: bool = False
    GMAIL_POLL_INTERVAL_SECONDS: int = Field(default=60, ge=10, le=3600)

    # Phase 4 & 6: Gmail OAuth 2.0 & Token Encryption
    FRONTEND_APP_URL: str = "http://localhost:5173"
    TOKEN_ENCRYPTION_KEY: str = ""
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = ""

    # Phase 7: Meta WhatsApp Cloud API
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_API_VERSION: str = "v21.0"
    WHATSAPP_NOTIFICATION_TEMPLATE: str = "recruiter_reply_alert"
    WHATSAPP_NOTIFICATION_LANGUAGE: str = "en_US"
    WHATSAPP_RECIPIENT_NUMBER: str = ""

    # Phase 8: Provider-independent AI
    AI_PROVIDER: Literal["none", "groq", "gemini", "openai_compatible"] = "none"
    AI_API_KEY: str = ""
    AI_MODEL: str = ""
    AI_BASE_URL: str = ""

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _strip_cors(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_production_security(self) -> "Settings":
        if self.APP_ENV == "production":
            if self.JWT_SECRET.startswith("dev-insecure-secret") or self.JWT_SECRET.startswith("CHANGE_ME"):
                raise ValueError("JWT_SECRET must be set to a strong random secret in production.")
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list without trailing slashes."""
        return [
            origin.strip().rstrip("/")
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]

    @property
    def is_gmail_configured(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET and self.GOOGLE_REDIRECT_URI)

    @property
    def is_whatsapp_configured(self) -> bool:
        return bool(
            self.WHATSAPP_ACCESS_TOKEN
            and self.WHATSAPP_PHONE_NUMBER_ID
            and self.WHATSAPP_RECIPIENT_NUMBER
        )

    @property
    def is_ai_configured(self) -> bool:
        return self.AI_PROVIDER != "none" and bool(self.AI_API_KEY)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
