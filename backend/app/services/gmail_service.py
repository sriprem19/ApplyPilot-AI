"""Google OAuth 2.0 and Gmail API service (gmail.send scope only in Phase 4)."""

import base64
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
import logging
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from pymongo.asynchronous.database import AsyncDatabase
from fastapi import status

from app.core.config import get_settings
from app.core.constants import IMMUTABLE_EMAIL_BODY, IMMUTABLE_EMAIL_SUBJECT
from app.core.exceptions import AppError
from app.core.security import (
    create_oauth_state,
    decrypt_secret,
    encrypt_secret,
    verify_oauth_state,
)
from app.db import collections
from app.db.repositories.base import utc_now
from app.models.gmail import (
    GmailAuthUrlResponse,
    GmailConnectionStatusResponse,
    TestEmailRequest,
    TestEmailResponse,
)
from app.services.resumes_service import ResumesService


logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

# Phase 4 + Phase 6 minimum permissions: gmail.send + gmail.readonly + identity verification
GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
PHASE4_SCOPES = (
    "https://www.googleapis.com/auth/gmail.send",
    GMAIL_READONLY_SCOPE,
    "openid",
    "email",
)


def build_mime_message(
    *,
    sender_email: str,
    recipient_email: str,
    resume_filename: str,
    resume_bytes: bytes,
) -> bytes:
    """Build a valid MIME email using the exact immutable subject, body, and PDF attachment."""
    msg = EmailMessage()
    msg["To"] = recipient_email
    msg["From"] = sender_email
    msg["Subject"] = IMMUTABLE_EMAIL_SUBJECT
    msg.set_content(IMMUTABLE_EMAIL_BODY, subtype="plain", charset="utf-8")
    msg.add_attachment(
        resume_bytes,
        maintype="application",
        subtype="pdf",
        filename=resume_filename,
    )
    return msg.as_bytes()


class GmailService:
    """Manages Google OAuth 2.0 connection, token refresh, and Gmail messages.send."""

    def __init__(
        self,
        db: AsyncDatabase,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.db = db
        self.settings_col = db[collections.SETTINGS]
        self.resumes_col = db[collections.RESUMES]
        self.audit_logs = db[collections.AUDIT_LOGS]
        self._external_client = http_client

    @staticmethod
    def _state_key(user_id: str) -> str:
        return f"gmail_oauth_state_{user_id}"

    @staticmethod
    def _conn_key(user_id: str) -> str:
        return f"gmail_connection_{user_id}"

    def _require_oauth_configured(self) -> None:
        settings = get_settings()
        if not settings.is_gmail_configured:
            raise AppError(
                "Google OAuth is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and GOOGLE_REDIRECT_URI.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="gmail_not_configured",
            )

    def _get_client(self) -> tuple[httpx.AsyncClient, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.AsyncClient(timeout=20.0), True

    async def create_authorization_url(self, *, user_id: str) -> GmailAuthUrlResponse:
        self._require_oauth_configured()
        settings = get_settings()
        nonce = secrets.token_urlsafe(24)
        state = create_oauth_state(user_id=user_id, nonce=nonce)

        now = utc_now()
        await self.settings_col.update_one(
            {"key": self._state_key(user_id)},
            {"$set": {"key": self._state_key(user_id), "nonce": nonce, "created_at": now}},
            upsert=True,
        )

        params = {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(PHASE4_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
        return GmailAuthUrlResponse(authorization_url=f"{GOOGLE_AUTH_URL}?{urlencode(params)}")

    async def handle_callback(self, *, code: str, state: str) -> str:
        """Validate state, exchange code for tokens, verify Gmail identity, and store encrypted."""
        self._require_oauth_configured()
        settings = get_settings()

        try:
            payload = verify_oauth_state(state)
        except jwt.PyJWTError as exc:
            raise AppError(
                "Invalid or expired OAuth state parameter.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_oauth_state",
            ) from exc

        user_id = str(payload["sub"])
        nonce = str(payload["nonce"])
        stored_state = await self.settings_col.find_one({"key": self._state_key(user_id)})
        if not stored_state or stored_state.get("nonce") != nonce:
            raise AppError(
                "OAuth state verification failed or state was already used.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="oauth_state_mismatch",
            )
        # One-time use
        await self.settings_col.delete_one({"key": self._state_key(user_id)})

        client, should_close = self._get_client()
        try:
            token_resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code != 200:
                logger.warning("Google OAuth token exchange failed with status %s", token_resp.status_code)
                raise AppError(
                    "Failed to exchange Google authorization code for tokens.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="oauth_token_exchange_failed",
                )

            token_data = token_resp.json()
            access_token = token_data.get("access_token")
            refresh_token = token_data.get("refresh_token")
            expires_in = int(token_data.get("expires_in", 3600))
            scope = token_data.get("scope", " ".join(PHASE4_SCOPES))

            if not access_token:
                raise AppError(
                    "Google OAuth did not return an access token.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="missing_access_token",
                )

            userinfo_resp = await client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if userinfo_resp.status_code != 200:
                raise AppError(
                    "Failed to verify connected Gmail account identity.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="userinfo_failed",
                )
            gmail_email = str(userinfo_resp.json().get("email", "")).strip().lower()
            if not gmail_email:
                raise AppError(
                    "Google account did not return a verified email address.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="missing_gmail_email",
                )
        finally:
            if should_close:
                await client.aclose()

        now = utc_now()
        existing = await self.settings_col.find_one({"key": self._conn_key(user_id)})
        encrypted_refresh = (
            encrypt_secret(refresh_token)
            if refresh_token
            else (existing or {}).get("encrypted_refresh_token", "")
        )
        if not encrypted_refresh:
            raise AppError(
                "Google did not issue a refresh token. Please revoke app access in Google Account and reconnect.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="missing_refresh_token",
            )

        await self.settings_col.update_one(
            {"key": self._conn_key(user_id)},
            {
                "$set": {
                    "key": self._conn_key(user_id),
                    "owner_id": user_id,
                    "connected": True,
                    "email": gmail_email,
                    "scope": scope,
                    "encrypted_access_token": encrypt_secret(access_token),
                    "encrypted_refresh_token": encrypted_refresh,
                    "access_token_expires_at": now + timedelta(seconds=expires_in),
                    "reauth_required": False,
                    "connected_at": now,
                    "updated_at": now,
                }
            },
            upsert=True,
        )

        await self.audit_logs.insert_one(
            {
                "action": "gmail_connected",
                "actor": gmail_email,
                "title": f"Connected Gmail account ({gmail_email})",
                "description": "Authorized Gmail OAuth 2.0 with gmail.send permission.",
                "created_at": now,
            }
        )
        return gmail_email

    async def get_status(self, *, user_id: str) -> GmailConnectionStatusResponse:
        settings = get_settings()
        doc = await self.settings_col.find_one({"key": self._conn_key(user_id)})
        if not doc or not doc.get("connected"):
            return GmailConnectionStatusResponse(
                configured=settings.is_gmail_configured,
                connected=False,
            )
        scope_str = str(doc.get("scope") or "")
        reauth_required = bool(
            doc.get("reauth_required", False)
            or (GMAIL_READONLY_SCOPE not in scope_str.split())
        )
        return GmailConnectionStatusResponse(
            configured=settings.is_gmail_configured,
            connected=True,
            reauth_required=reauth_required,
            email=doc.get("email"),
            scope=doc.get("scope"),
            connected_at=doc.get("connected_at"),
            last_sync_at=doc.get("last_sync_at"),
            last_test_email_at=doc.get("last_test_email_at"),
            last_test_email_status=doc.get("last_test_email_status"),
            last_test_email_error=doc.get("last_test_email_error"),
        )

    async def disconnect(self, *, user_id: str, actor_email: str) -> None:
        doc = await self.settings_col.find_one({"key": self._conn_key(user_id)})
        if not doc:
            return

        token_to_revoke: str | None = None
        if doc.get("encrypted_refresh_token"):
            try:
                token_to_revoke = decrypt_secret(doc["encrypted_refresh_token"])
            except Exception:
                token_to_revoke = None

        if token_to_revoke:
            client, should_close = self._get_client()
            try:
                await client.post(GOOGLE_REVOKE_URL, params={"token": token_to_revoke})
            except Exception:
                logger.warning("Best-effort Google token revocation failed; continuing local disconnect.")
            finally:
                if should_close:
                    await client.aclose()

        await self.settings_col.delete_one({"key": self._conn_key(user_id)})
        await self.audit_logs.insert_one(
            {
                "action": "gmail_disconnected",
                "actor": actor_email,
                "title": "Disconnected Gmail account",
                "description": f"Removed OAuth credentials for {doc.get('email', 'unknown')}.",
                "created_at": utc_now(),
            }
        )

    async def _get_valid_access_token(self, *, user_id: str) -> tuple[str, str]:
        """Return (access_token, sender_gmail_email), refreshing if expired."""
        doc = await self.settings_col.find_one({"key": self._conn_key(user_id)})
        if not doc or not doc.get("connected"):
            raise AppError(
                "Gmail is not connected. Connect your Gmail account in Settings first.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="gmail_not_connected",
            )

        sender_email = str(doc["email"])
        expires_at: datetime | None = doc.get("access_token_expires_at")
        if expires_at and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)

        now = utc_now()
        if (
            doc.get("encrypted_access_token")
            and expires_at is not None
            and expires_at > now + timedelta(seconds=60)
        ):
            return decrypt_secret(doc["encrypted_access_token"]), sender_email

        # Refresh access token
        self._require_oauth_configured()
        settings = get_settings()
        refresh_token = decrypt_secret(doc["encrypted_refresh_token"])

        client, should_close = self._get_client()
        try:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code != 200:
                logger.warning("Google access token refresh failed with status %s", resp.status_code)
                raise AppError(
                    "Gmail access token expired and refresh failed. Please reconnect Gmail in Settings.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    code="gmail_refresh_failed",
                )
            data = resp.json()
            new_access_token = data["access_token"]
            expires_in = int(data.get("expires_in", 3600))
        finally:
            if should_close:
                await client.aclose()

        await self.settings_col.update_one(
            {"key": self._conn_key(user_id)},
            {
                "$set": {
                    "encrypted_access_token": encrypt_secret(new_access_token),
                    "access_token_expires_at": now + timedelta(seconds=expires_in),
                    "updated_at": now,
                }
            },
        )
        return new_access_token, sender_email

    async def send_application_email(
        self,
        *,
        user_id: str,
        recipient_email: str,
        resume_id: str,
    ) -> dict[str, Any]:
        """Send an email using the immutable template and private PDF resume via Gmail API."""
        access_token, sender_email = await self._get_valid_access_token(user_id=user_id)
        resume_meta, resume_bytes = await ResumesService(self.db).get_resume_bytes(
            owner_id=user_id,
            resume_id=resume_id,
        )

        raw_mime = build_mime_message(
            sender_email=sender_email,
            recipient_email=recipient_email,
            resume_filename=resume_meta.filename,
            resume_bytes=resume_bytes,
        )
        encoded_raw = base64.urlsafe_b64encode(raw_mime).decode("ascii")

        client, should_close = self._get_client()
        try:
            try:
                resp = await client.post(
                    GMAIL_SEND_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                    json={"raw": encoded_raw},
                )
            except httpx.TimeoutException as exc:
                raise AppError(
                    "Gmail API request timed out; delivery outcome is uncertain. Verify in Gmail Sent before retrying.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    code="gmail_send_timeout",
                    failure_kind="ambiguous",
                ) from exc
            except httpx.RequestError as exc:
                raise AppError(
                    f"Network error contacting Gmail API: {type(exc).__name__}",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="gmail_network_error",
                    failure_kind="transient",
                ) from exc

            if resp.status_code not in (200, 201):
                err_detail = resp.text[:300]
                logger.warning("Gmail messages.send failed (%s)", resp.status_code)
                is_transient = resp.status_code in (429, 500, 502, 503, 504)
                raise AppError(
                    f"Gmail API rejected send request ({resp.status_code}): {err_detail}",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="gmail_send_failed",
                    failure_kind="transient" if is_transient else "permanent",
                )
            payload = resp.json()
            return {
                "gmail_message_id": payload["id"],
                "gmail_thread_id": payload["threadId"],
                "sender_email": sender_email,
                "resume_filename": resume_meta.filename,
            }
        finally:
            if should_close:
                await client.aclose()

    async def send_test_email(
        self,
        *,
        user_id: str,
        actor_email: str,
        payload: TestEmailRequest,
    ) -> TestEmailResponse:
        if not payload.approved:
            raise AppError(
                "Explicit user approval is required before sending a test email.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="approval_required",
            )

        resume_id = payload.resume_id
        if not resume_id:
            default_resume = await self.resumes_col.find_one({"owner_id": user_id, "is_default": True})
            if not default_resume:
                raise AppError(
                    "Please upload and select a default resume PDF before sending a test email.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="resume_required",
                )
            resume_id = str(default_resume["_id"])

        now = utc_now()
        try:
            result = await self.send_application_email(
                user_id=user_id,
                recipient_email=str(payload.recipient_email),
                resume_id=resume_id,
            )
        except AppError as exc:
            await self.settings_col.update_one(
                {"key": self._conn_key(user_id)},
                {
                    "$set": {
                        "last_test_email_at": now,
                        "last_test_email_status": "failed",
                        "last_test_email_error": exc.message,
                        "updated_at": now,
                    }
                },
            )
            raise

        await self.settings_col.update_one(
            {"key": self._conn_key(user_id)},
            {
                "$set": {
                    "last_test_email_at": now,
                    "last_test_email_status": "sent",
                    "last_test_email_error": None,
                    "updated_at": now,
                }
            },
        )
        await self.audit_logs.insert_one(
            {
                "action": "test_email_sent",
                "actor": actor_email,
                "title": f"Sent test email to {payload.recipient_email}",
                "description": (
                    f"Resume: {result['resume_filename']} | "
                    f"Message ID: {result['gmail_message_id']}"
                ),
                "created_at": now,
            }
        )
        return TestEmailResponse(
            status="sent",
            recipient_email=payload.recipient_email,
            subject=IMMUTABLE_EMAIL_SUBJECT,
            resume_filename=result["resume_filename"],
            gmail_message_id=result["gmail_message_id"],
            gmail_thread_id=result["gmail_thread_id"],
            sent_at=now,
        )
