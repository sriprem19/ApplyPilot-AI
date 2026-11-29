"""Meta WhatsApp Cloud API service, persistent notification queue, and webhook handler."""

import asyncio
import hashlib
import hmac
import logging
import re
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import status
import httpx
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import encrypt_secret
from app.db import collections
from app.db.repositories.base import serialize_id, utc_now
from app.models.whatsapp import (
    WhatsAppConfigUpdateRequest,
    WhatsAppNotificationOut,
    WhatsAppStatusResponse,
)


logger = logging.getLogger(__name__)

_E164_RE = re.compile(r"^\+?[1-9]\d{7,14}$")


def normalize_phone_number(raw: str) -> str:
    """Validate and normalize an owner WhatsApp phone number (E.164)."""
    cleaned = re.sub(r"[\s\-()]+", "", raw.strip())
    if not _E164_RE.match(cleaned):
        raise AppError(
            "Invalid phone number. Use international E.164 format (e.g., +917093760819).",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_phone_number",
        )
    return cleaned if cleaned.startswith("+") else f"+{cleaned}"


def build_whatsapp_template_payload(
    *,
    recipient_number: str,
    template_name: str,
    language_code: str,
    company_name: str,
    recruiter_email: str,
    subject: str,
    preview_text: str,
) -> dict[str, Any]:
    """Construct Meta WhatsApp Cloud API template message payload."""
    digits_only = recipient_number.lstrip("+")
    short_preview = (preview_text or "")[:120].replace("\n", " ").strip() or "New reply received."
    return {
        "messaging_product": "whatsapp",
        "to": digits_only,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language_code},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": (company_name or "Unmatched Sender")[:60]},
                        {"type": "text", "text": (recruiter_email or "Unknown")[:80]},
                        {"type": "text", "text": (subject or "(No Subject)")[:80]},
                        {"type": "text", "text": short_preview},
                    ],
                }
            ],
        },
    }


def verify_meta_signature(*, raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Validate X-Hub-Signature-256 header using HMAC-SHA256."""
    if not app_secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


async def recover_interrupted_notifications(db: AsyncDatabase) -> None:
    """Mark any mid-flight 'processing' notifications as ambiguous failures on restart."""
    await db[collections.NOTIFICATIONS].update_many(
        {"status": "processing"},
        {
            "$set": {
                "status": "failed",
                "failure_kind": "ambiguous",
                "error_message": "Backend restarted while WhatsApp send was in progress; verify before retrying.",
                "updated_at": utc_now(),
            }
        },
    )


class WhatsAppService:
    """Manages owner-only WhatsApp configuration, persistent queue, and Meta Graph API."""

    def __init__(
        self,
        db: AsyncDatabase,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.db = db
        self.settings_col = db[collections.SETTINGS]
        self.notifications = db[collections.NOTIFICATIONS]
        self.webhook_events = db[collections.WEBHOOK_EVENTS]
        self.audit_logs = db[collections.AUDIT_LOGS]
        self._external_client = http_client

    @staticmethod
    def _cfg_key(user_id: str) -> str:
        return f"whatsapp_config_{user_id}"

    def _get_client(self) -> tuple[httpx.AsyncClient, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.AsyncClient(timeout=15.0), True

    @staticmethod
    def _is_meta_configured() -> bool:
        settings = get_settings()
        return bool(settings.WHATSAPP_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)

    async def get_status(self, *, user_id: str) -> WhatsAppStatusResponse:
        settings = get_settings()
        doc = await self.settings_col.find_one({"key": self._cfg_key(user_id)})
        recipient = (doc or {}).get("recipient_number") or settings.WHATSAPP_RECIPIENT_NUMBER or None
        enabled = bool((doc or {}).get("enabled", bool(recipient and self._is_meta_configured())))
        return WhatsAppStatusResponse(
            configured=self._is_meta_configured() and bool(recipient),
            enabled=enabled and self._is_meta_configured() and bool(recipient),
            business_phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID or None,
            recipient_number=recipient,
            notify_unmatched=bool((doc or {}).get("notify_unmatched", False)),
            template_name=settings.WHATSAPP_NOTIFICATION_TEMPLATE,
            template_language=settings.WHATSAPP_NOTIFICATION_LANGUAGE,
            last_success_at=(doc or {}).get("last_success_at"),
            last_failure_at=(doc or {}).get("last_failure_at"),
            last_failure_error=(doc or {}).get("last_failure_error"),
        )

    async def update_config(
        self,
        *,
        user_id: str,
        actor_email: str,
        payload: WhatsAppConfigUpdateRequest,
    ) -> WhatsAppStatusResponse:
        normalized = normalize_phone_number(payload.recipient_number)
        now = utc_now()
        await self.settings_col.update_one(
            {"key": self._cfg_key(user_id)},
            {
                "$set": {
                    "key": self._cfg_key(user_id),
                    "owner_id": user_id,
                    "recipient_number": normalized,
                    "encrypted_recipient_number": encrypt_secret(normalized),
                    "enabled": payload.enabled,
                    "notify_unmatched": payload.notify_unmatched,
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        await self.audit_logs.insert_one(
            {
                "action": "whatsapp_config_updated",
                "actor": actor_email,
                "title": "Updated WhatsApp notification settings",
                "description": f"Enabled: {payload.enabled} | Notify unmatched: {payload.notify_unmatched}",
                "created_at": now,
            }
        )
        return await self.get_status(user_id=user_id)

    async def disconnect(self, *, user_id: str, actor_email: str) -> None:
        now = utc_now()
        await self.settings_col.update_one(
            {"key": self._cfg_key(user_id)},
            {"$set": {"enabled": False, "updated_at": now}},
        )
        await self.audit_logs.insert_one(
            {
                "action": "whatsapp_disabled",
                "actor": actor_email,
                "title": "Disabled WhatsApp notifications",
                "description": "Owner disabled WhatsApp reply notifications.",
                "created_at": now,
            }
        )

    async def _send_to_meta_api(self, payload: dict[str, Any]) -> str:
        """Send template payload to Meta Graph API and return wamid."""
        settings = get_settings()
        url = (
            f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
            f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
        )
        client, should_close = self._get_client()
        try:
            try:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"},
                    json=payload,
                )
            except httpx.TimeoutException as exc:
                raise AppError(
                    "WhatsApp API request timed out; delivery outcome is uncertain.",
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    code="whatsapp_timeout",
                    failure_kind="ambiguous",
                ) from exc
            except httpx.RequestError as exc:
                raise AppError(
                    f"Network error contacting WhatsApp API: {type(exc).__name__}",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="whatsapp_network_error",
                    failure_kind="transient",
                ) from exc

            if resp.status_code not in (200, 201):
                is_transient = resp.status_code in (429, 500, 502, 503, 504)
                raise AppError(
                    f"WhatsApp API error ({resp.status_code}): {resp.text[:250]}",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="whatsapp_api_error",
                    failure_kind="transient" if is_transient else "permanent",
                )

            data = resp.json()
            messages = data.get("messages") or []
            if not messages or not messages[0].get("id"):
                raise AppError(
                    "WhatsApp API did not return a message ID.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    code="whatsapp_missing_id",
                    failure_kind="ambiguous",
                )
            return str(messages[0]["id"])
        finally:
            if should_close:
                await client.aclose()

    async def _deliver_notification_job(
        self,
        *,
        user_id: str,
        notification_id: ObjectId,
        max_retries: int = 2,
        base_backoff_seconds: float = 0.0,
    ) -> WhatsAppNotificationOut:
        """Process a notification job with exponential backoff for confirmed transient failures."""
        doc = await self.notifications.find_one({"_id": notification_id})
        if not doc:
            raise AppError("Notification job not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        settings = get_settings()
        payload = build_whatsapp_template_payload(
            recipient_number=doc["recipient_number"],
            template_name=settings.WHATSAPP_NOTIFICATION_TEMPLATE,
            language_code=settings.WHATSAPP_NOTIFICATION_LANGUAGE,
            company_name=doc.get("company_name") or "Unmatched Sender",
            recruiter_email=doc.get("recruiter_email") or "Unknown",
            subject=doc.get("subject") or "(No Subject)",
            preview_text=doc.get("preview_text") or "",
        )

        attempt = 0
        while True:
            now = utc_now()
            await self.notifications.update_one(
                {"_id": notification_id},
                {"$set": {"status": "processing", "updated_at": now}},
            )
            try:
                wamid = await self._send_to_meta_api(payload)
                sent_at = utc_now()
                await self.notifications.update_one(
                    {"_id": notification_id},
                    {
                        "$set": {
                            "status": "sent",
                            "whatsapp_message_id": wamid,
                            "failure_kind": None,
                            "error_message": None,
                            "sent_at": sent_at,
                            "updated_at": sent_at,
                        }
                    },
                )
                await self.settings_col.update_one(
                    {"key": self._cfg_key(user_id)},
                    {"$set": {"last_success_at": sent_at, "updated_at": sent_at}},
                )
                break
            except AppError as exc:
                attempt += 1
                is_transient = exc.failure_kind == "transient"
                if is_transient and attempt <= max_retries:
                    await self.notifications.update_one(
                        {"_id": notification_id},
                        {
                            "$set": {
                                "retry_count": doc.get("retry_count", 0) + attempt,
                                "error_message": exc.message,
                                "updated_at": utc_now(),
                            }
                        },
                    )
                    if base_backoff_seconds > 0:
                        await asyncio.sleep(base_backoff_seconds * (2 ** (attempt - 1)))
                    continue

                fail_at = utc_now()
                await self.notifications.update_one(
                    {"_id": notification_id},
                    {
                        "$set": {
                            "status": "failed",
                            "failure_kind": exc.failure_kind or "permanent",
                            "error_message": exc.message,
                            "retry_count": doc.get("retry_count", 0) + max(0, attempt - 1),
                            "updated_at": fail_at,
                        }
                    },
                )
                await self.settings_col.update_one(
                    {"key": self._cfg_key(user_id)},
                    {
                        "$set": {
                            "last_failure_at": fail_at,
                            "last_failure_error": exc.message,
                            "updated_at": fail_at,
                        }
                    },
                )
                if doc.get("is_test"):
                    raise
                break

        updated = await self.notifications.find_one({"_id": notification_id})
        serialized = serialize_id(updated)
        assert serialized is not None
        return WhatsAppNotificationOut(**serialized)

    async def enqueue_reply_notification(
        self,
        *,
        user_id: str,
        gmail_message_id: str,
        matched: bool,
        company_name: str | None,
        recruiter_email: str,
        subject: str,
        preview_text: str,
        backoff_seconds: float = 0.0,
    ) -> WhatsAppNotificationOut | None:
        """Create and dispatch an owner-only WhatsApp notification for a new incoming reply."""
        status_obj = await self.get_status(user_id=user_id)
        if not status_obj.enabled or not status_obj.recipient_number:
            return None
        if not matched and not status_obj.notify_unmatched:
            return None

        idempotency_key = f"gmail_reply:{user_id}:{gmail_message_id}"
        if await self.notifications.find_one({"idempotency_key": idempotency_key}):
            return None

        now = utc_now()
        doc = {
            "owner_id": user_id,
            "channel": "whatsapp",
            "idempotency_key": idempotency_key,
            "gmail_message_id": gmail_message_id,
            "company_name": company_name or "Unmatched Sender",
            "recruiter_email": recruiter_email,
            "subject": subject,
            "preview_text": (preview_text or "")[:120],
            "recipient_number": status_obj.recipient_number,
            "status": "pending",
            "failure_kind": None,
            "error_message": None,
            "whatsapp_message_id": None,
            "retry_count": 0,
            "is_test": False,
            "created_at": now,
            "updated_at": now,
            "sent_at": None,
            "delivered_at": None,
        }
        res = await self.notifications.insert_one(doc)
        return await self._deliver_notification_job(
            user_id=user_id,
            notification_id=res.inserted_id,
            base_backoff_seconds=backoff_seconds,
        )

    async def send_test_notification(
        self, *, user_id: str, actor_email: str
    ) -> WhatsAppNotificationOut:
        """Send one test WhatsApp notification to the owner's configured number."""
        status_obj = await self.get_status(user_id=user_id)
        if not status_obj.configured or not status_obj.recipient_number:
            raise AppError(
                "WhatsApp is not configured. Set Meta credentials and your recipient number first.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="whatsapp_not_configured",
            )
        if not status_obj.enabled:
            raise AppError(
                "WhatsApp notifications are disabled. Enable notifications in Settings first.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="whatsapp_disabled",
            )

        now = utc_now()
        doc = {
            "owner_id": user_id,
            "channel": "whatsapp",
            "idempotency_key": f"test:{user_id}:{uuid4().hex}",
            "gmail_message_id": None,
            "company_name": "ApplyPilot AI Test",
            "recruiter_email": actor_email,
            "subject": "WhatsApp Integration Verification",
            "preview_text": "Test notification from ApplyPilot AI. Your reply alerts are active.",
            "recipient_number": status_obj.recipient_number,
            "status": "pending",
            "failure_kind": None,
            "error_message": None,
            "whatsapp_message_id": None,
            "retry_count": 0,
            "is_test": True,
            "created_at": now,
            "updated_at": now,
            "sent_at": None,
            "delivered_at": None,
        }
        res = await self.notifications.insert_one(doc)
        return await self._deliver_notification_job(
            user_id=user_id,
            notification_id=res.inserted_id,
            max_retries=0,
        )

    async def list_notifications(self, *, user_id: str) -> list[WhatsAppNotificationOut]:
        docs = (
            await self.notifications.find({"owner_id": user_id})
            .sort("created_at", -1)
            .limit(100)
            .to_list(length=100)
        )
        results: list[WhatsAppNotificationOut] = []
        for doc in docs:
            serialized = serialize_id(doc)
            assert serialized is not None
            results.append(WhatsAppNotificationOut(**serialized))
        return results

    async def retry_notification(
        self, *, user_id: str, notification_id: str, confirmed: bool
    ) -> WhatsAppNotificationOut:
        if not ObjectId.is_valid(notification_id):
            raise AppError("Invalid notification ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.notifications.find_one({"_id": ObjectId(notification_id), "owner_id": user_id})
        if not doc:
            raise AppError("Notification not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        if doc["status"] != "failed":
            raise AppError("Only failed notifications can be retried.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_state")
        if doc.get("failure_kind") in ("permanent", "ambiguous") and not confirmed:
            raise AppError(
                "Explicit confirmation is required to retry permanent or ambiguous failures.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="confirmation_required",
            )
        if doc.get("whatsapp_message_id"):
            raise AppError(
                "Notification already has a WhatsApp message ID and cannot be resent.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_notification_prevented",
            )
        return await self._deliver_notification_job(
            user_id=user_id,
            notification_id=doc["_id"],
            max_retries=1,
        )

    async def process_webhook_payload(self, payload: dict[str, Any]) -> int:
        """Process Meta WhatsApp webhook status updates idempotently. Returns updated count."""
        updated_count = 0
        now = utc_now()
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for st in value.get("statuses") or []:
                    wamid = str(st.get("id") or "")
                    wa_status = str(st.get("status") or "").lower()
                    ts = str(st.get("timestamp") or "")
                    if not wamid or wa_status not in ("sent", "delivered", "read", "failed"):
                        continue

                    event_key = f"wa_status:{wamid}:{wa_status}:{ts}"
                    if await self.webhook_events.find_one({"event_key": event_key}):
                        continue
                    await self.webhook_events.insert_one({"event_key": event_key, "created_at": now})

                    updates: dict[str, Any] = {"status": wa_status, "updated_at": now}
                    if wa_status == "delivered":
                        updates["delivered_at"] = now
                    elif wa_status == "failed":
                        errors = st.get("errors") or []
                        err_msg = errors[0].get("title") if errors else "Delivery failed by Meta"
                        updates["error_message"] = str(err_msg)
                        updates["failure_kind"] = "permanent"

                    res = await self.notifications.update_one(
                        {"whatsapp_message_id": wamid},
                        {"$set": updates},
                    )
                    if res.modified_count > 0:
                        updated_count += 1
        return updated_count
