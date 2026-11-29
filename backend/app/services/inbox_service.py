"""Gmail reply synchronization, MIME parsing, conversation matching, and Pub/Sub abstraction."""

from abc import ABC, abstractmethod
import asyncio
import base64
from datetime import UTC, datetime
from email.utils import parseaddr, parsedate_to_datetime
import html
import logging
import re
from typing import Any

from bson import ObjectId
from fastapi import status
import httpx
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.constants import ApplicationStatus, EmailDeliveryStatus
from app.core.exceptions import AppError
from app.db import collections
from app.db.repositories.base import serialize_id, utc_now
from app.models.ai import ReplyAnalysisOut
from app.models.inbox import (
    InboxListResponse,
    IncomingMessageOut,
    OriginalApplicationContext,
    SyncInboxResponse,
)
from app.services.ai_service import AIService
from app.services.gmail_service import GMAIL_READONLY_SCOPE, GmailService
from app.services.whatsapp_service import WhatsAppService


logger = logging.getLogger(__name__)

GMAIL_PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
GMAIL_MESSAGES_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
GMAIL_HISTORY_URL = "https://gmail.googleapis.com/gmail/v1/users/me/history"

_ADVANCED_APP_STATUSES = {
    ApplicationStatus.INTERESTED.value,
    ApplicationStatus.INTERVIEW.value,
    ApplicationStatus.REJECTED.value,
    ApplicationStatus.CLOSED.value,
}

_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style|iframe|object|embed).*?>.*?</\1>")
_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


class GmailNotificationProvider(ABC):
    """Abstraction for production Gmail Push Notifications (e.g., Google Cloud Pub/Sub)."""

    @abstractmethod
    async def handle_push_event(self, payload: dict[str, Any]) -> SyncInboxResponse:
        """Process an incoming push notification and trigger incremental sync."""


class PubSubGmailNotificationProvider(GmailNotificationProvider):
    """Placeholder Pub/Sub push handler for Phase 9 cloud deployment."""

    def __init__(self, db: AsyncDatabase, user_id: str) -> None:
        self.db = db
        self.user_id = user_id

    async def handle_push_event(self, payload: dict[str, Any]) -> SyncInboxResponse:
        # In production, decode base64 Pub/Sub data {emailAddress, historyId} and trigger incremental sync
        return await InboxService(self.db).sync_gmail(user_id=self.user_id)


def sanitize_html_to_text(raw_html: str) -> str:
    """Strip unsafe tags/scripts and convert HTML email content to safe readable plain text."""
    cleaned = _SCRIPT_STYLE_RE.sub("", raw_html)
    cleaned = re.sub(r"(?i)<br\s*/?>", "\n", cleaned)
    cleaned = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", cleaned)
    cleaned = _TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [line.strip() for line in cleaned.splitlines()]
    return _MULTI_NEWLINE_RE.sub("\n\n", "\n".join(lines)).strip()


def _decode_b64url(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def extract_mime_bodies(payload: dict[str, Any]) -> tuple[str, str]:
    """Recursively extract (plain_text, html_text) from a Gmail message payload."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    def _walk(part: dict[str, Any]) -> None:
        mime_type = str(part.get("mimeType", "")).lower()
        body_data = (part.get("body") or {}).get("data")
        if body_data:
            decoded = _decode_b64url(body_data)
            if mime_type == "text/plain":
                plain_parts.append(decoded)
            elif mime_type == "text/html":
                html_parts.append(decoded)
        for child in part.get("parts") or []:
            _walk(child)

    _walk(payload)
    plain_text = "\n".join(plain_parts).strip()
    html_text = "\n".join(html_parts).strip()
    return plain_text, html_text


def parse_gmail_message(msg: dict[str, Any]) -> dict[str, Any]:
    """Parse Gmail API full message resource into normalized structured fields."""
    payload = msg.get("payload") or {}
    headers_list = payload.get("headers") or []
    headers: dict[str, str] = {}
    for h in headers_list:
        name = str(h.get("name", "")).strip().lower()
        if name and name not in headers:
            headers[name] = str(h.get("value", "")).strip()

    sender_name, sender_email = parseaddr(headers.get("from", ""))
    _, recipient_email = parseaddr(headers.get("to", ""))

    received_at = utc_now()
    if headers.get("date"):
        try:
            dt = parsedate_to_datetime(headers["date"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            received_at = dt.astimezone(UTC)
        except Exception:
            pass
    elif msg.get("internalDate"):
        try:
            received_at = datetime.fromtimestamp(int(msg["internalDate"]) / 1000, tz=UTC)
        except Exception:
            pass

    plain_text, html_text = extract_mime_bodies(payload)
    if plain_text:
        body_text = plain_text
    elif html_text:
        body_text = sanitize_html_to_text(html_text)
    else:
        body_text = html.unescape(str(msg.get("snippet", ""))).strip()

    return {
        "gmail_message_id": str(msg["id"]),
        "gmail_thread_id": str(msg["threadId"]),
        "rfc_message_id": headers.get("message-id", ""),
        "in_reply_to": headers.get("in-reply-to", ""),
        "references": headers.get("references", ""),
        "sender_name": sender_name or None,
        "sender_email": sender_email.strip().lower(),
        "recipient_email": recipient_email.strip().lower() or None,
        "subject": headers.get("subject", "(No Subject)"),
        "snippet": html.unescape(str(msg.get("snippet", ""))).strip() or body_text[:180],
        "body_text": body_text,
        "label_ids": msg.get("labelIds") or [],
        "received_at": received_at,
    }


class InboxService:
    """Synchronizes Gmail replies, matches them to applications, and powers Recruiter Inbox."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db
        self.settings_col = db[collections.SETTINGS]
        self.incoming = db[collections.INCOMING_MESSAGES]
        self.threads = db[collections.EMAIL_THREADS]
        self.email_logs = db[collections.EMAIL_LOGS]
        self.contacts = db[collections.CONTACTS]
        self.companies = db[collections.COMPANIES]
        self.applications = db[collections.APPLICATIONS]
        self.audit_logs = db[collections.AUDIT_LOGS]

    async def _require_readonly_gmail(self, user_id: str) -> tuple[str, str, dict[str, Any]]:
        gmail = GmailService(self.db)
        conn_doc = await self.settings_col.find_one({"key": gmail._conn_key(user_id)})
        if not conn_doc or not conn_doc.get("connected"):
            raise AppError(
                "Gmail is not connected. Connect Gmail in Settings first.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="gmail_not_connected",
            )
        scope_str = str(conn_doc.get("scope") or "")
        if GMAIL_READONLY_SCOPE not in scope_str.split():
            await self.settings_col.update_one(
                {"key": gmail._conn_key(user_id)},
                {"$set": {"reauth_required": True, "updated_at": utc_now()}},
            )
            raise AppError(
                "Gmail read permission (gmail.readonly) is required. Please reauthorize Gmail in Settings.",
                status_code=status.HTTP_403_FORBIDDEN,
                code="gmail_reauth_required",
            )
        token, email_addr = await gmail._get_valid_access_token(user_id=user_id)
        return token, email_addr, conn_doc

    async def _match_conversation(
        self, parsed: dict[str, Any]
    ) -> tuple[bool, str | None, dict[str, Any] | None]:
        """Match incoming message to (company_id, contact_id, email_log) with high confidence."""
        # 1. Exact Gmail threadId match against sent email_logs
        log_doc = await self.email_logs.find_one(
            {
                "gmail_thread_id": parsed["gmail_thread_id"],
                "delivery_status": EmailDeliveryStatus.SENT.value,
            }
        )
        if log_doc:
            return True, "gmail_thread_id", log_doc

        # 2. In-Reply-To / References header match against stored message IDs
        ref_tokens = {
            tok.strip("<> ")
            for tok in f"{parsed.get('in_reply_to', '')} {parsed.get('references', '')}".split()
            if tok.strip()
        }
        if ref_tokens:
            async for candidate in self.email_logs.find(
                {"delivery_status": EmailDeliveryStatus.SENT.value}
            ):
                gmail_mid = str(candidate.get("gmail_message_id") or "").strip("<> ")
                rfc_mid = str(candidate.get("rfc_message_id") or "").strip("<> ")
                if (gmail_mid and gmail_mid in ref_tokens) or (rfc_mid and rfc_mid in ref_tokens):
                    return True, "in_reply_to_header", candidate

        # 3. Sender email match against imported contacts
        sender_email = parsed.get("sender_email", "")
        if sender_email:
            contact_doc = await self.contacts.find_one({"email": sender_email})
            if contact_doc:
                sent_log = await self.email_logs.find_one(
                    {
                        "contact_id": str(contact_doc["_id"]),
                        "delivery_status": EmailDeliveryStatus.SENT.value,
                    }
                )
                return (
                    True,
                    "sender_email",
                    sent_log
                    or {
                        "company_id": contact_doc["company_id"],
                        "contact_id": str(contact_doc["_id"]),
                    },
                )

        return False, None, None

    async def _ingest_message(
        self,
        *,
        owner_id: str,
        my_gmail: str,
        msg_resource: dict[str, Any],
    ) -> tuple[bool, bool]:
        """Ingest one full Gmail message idempotently. Returns (ingested_new, matched)."""
        gmail_id = str(msg_resource["id"])
        if await self.incoming.find_one({"gmail_message_id": gmail_id}):
            return False, False

        parsed = parse_gmail_message(msg_resource)
        # Skip our own outgoing messages
        if "SENT" in parsed["label_ids"] or parsed["sender_email"] == my_gmail:
            return False, False
        if not parsed["sender_email"]:
            return False, False

        matched, match_reason, match_ref = await self._match_conversation(parsed)
        now = utc_now()

        company_id: str | None = None
        contact_id: str | None = None
        application_id: str | None = None
        company_name: str | None = None

        if matched and match_ref is not None:
            company_id = str(match_ref["company_id"])
            contact_id = str(match_ref["contact_id"])
            if ObjectId.is_valid(company_id):
                comp = await self.companies.find_one({"_id": ObjectId(company_id)})
                if comp:
                    company_name = comp["name"]

            app_doc = await self.applications.find_one(
                {"company_id": company_id, "contact_id": contact_id}
            )
            if app_doc:
                application_id = str(app_doc["_id"])
                app_updates: dict[str, Any] = {
                    "received_at": parsed["received_at"],
                    "updated_at": now,
                }
                # Never overwrite advanced statuses (Interested, Interview, Rejected, Closed)
                if app_doc.get("status") not in _ADVANCED_APP_STATUSES:
                    app_updates["status"] = ApplicationStatus.REPLIED.value
                    app_updates["last_status_change_at"] = now
                await self.applications.update_one(
                    {"_id": app_doc["_id"]},
                    {"$set": app_updates},
                )

            await self.threads.update_one(
                {"gmail_thread_id": parsed["gmail_thread_id"]},
                {
                    "$set": {
                        "gmail_thread_id": parsed["gmail_thread_id"],
                        "company_id": company_id,
                        "contact_id": contact_id,
                        "application_id": application_id,
                        "subject": parsed["subject"],
                        "snippet": parsed["snippet"],
                        "is_read": False,
                        "last_message_at": parsed["received_at"],
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )

        # Optional AI analysis (never blocks sync or WhatsApp if disabled/unavailable)
        ai_analysis = await AIService(self.db).analyze_reply_safe(
            user_id=owner_id,
            subject=parsed["subject"],
            body_text=parsed["body_text"],
        )

        await self.incoming.insert_one(
            {
                "owner_id": owner_id,
                "gmail_message_id": parsed["gmail_message_id"],
                "gmail_thread_id": parsed["gmail_thread_id"],
                "sender_name": parsed["sender_name"],
                "sender_email": parsed["sender_email"],
                "recipient_email": parsed["recipient_email"],
                "subject": parsed["subject"],
                "snippet": parsed["snippet"],
                "body_text": parsed["body_text"],
                "received_at": parsed["received_at"],
                "is_read": False,
                "matched": matched,
                "match_reason": match_reason,
                "company_id": company_id,
                "company_name": company_name,
                "contact_id": contact_id,
                "application_id": application_id,
                "ai_analysis": ai_analysis.model_dump() if ai_analysis else None,
                "created_at": now,
                "updated_at": now,
            }
        )

        # Trigger owner-only WhatsApp notification without ever blocking Gmail sync
        wa_preview = ai_analysis.summary if ai_analysis else parsed["snippet"]
        try:
            await WhatsAppService(self.db).enqueue_reply_notification(
                user_id=owner_id,
                gmail_message_id=parsed["gmail_message_id"],
                matched=matched,
                company_name=company_name,
                recruiter_email=parsed["sender_email"],
                subject=parsed["subject"],
                preview_text=wa_preview,
            )
        except Exception:
            logger.warning("WhatsApp notification enqueue failed; continuing Gmail sync.")

        return True, matched

    async def sync_gmail(self, *, user_id: str) -> SyncInboxResponse:
        """Run incremental history sync or initial/fallback sync with cursor persistence."""
        access_token, my_gmail, conn_doc = await self._require_readonly_gmail(user_id)
        gmail = GmailService(self.db)
        client, should_close = gmail._get_client()
        auth_headers = {"Authorization": f"Bearer {access_token}"}

        async def _handle_auth_error(resp: httpx.Response) -> None:
            if resp.status_code in (401, 403):
                await self.settings_col.update_one(
                    {"key": gmail._conn_key(user_id)},
                    {"$set": {"reauth_required": True, "updated_at": utc_now()}},
                )
                raise AppError(
                    "Gmail read permissions were revoked or expired. Please reauthorize Gmail in Settings.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="gmail_reauth_required",
                )

        try:
            history_id = conn_doc.get("history_id")
            mode = "incremental" if history_id else "initial"
            message_ids: list[str] = []
            new_history_id: str | None = history_id

            if history_id:
                hist_resp = await client.get(
                    GMAIL_HISTORY_URL,
                    headers=auth_headers,
                    params={"startHistoryId": history_id, "historyTypes": "messageAdded"},
                )
                await _handle_auth_error(hist_resp)
                if hist_resp.status_code == 404:
                    logger.warning("Gmail historyId %s expired; falling back to controlled full resync.", history_id)
                    mode = "resync_expired_cursor"
                    history_id = None
                elif hist_resp.status_code != 200:
                    raise AppError(
                        f"Gmail history sync failed ({hist_resp.status_code}).",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        code="gmail_history_failed",
                    )
                else:
                    hdata = hist_resp.json()
                    new_history_id = str(hdata.get("historyId") or history_id)
                    for item in hdata.get("history") or []:
                        for added in item.get("messagesAdded") or []:
                            mid = (added.get("message") or {}).get("id")
                            if mid and mid not in message_ids:
                                message_ids.append(mid)

            if not history_id:
                prof_resp = await client.get(GMAIL_PROFILE_URL, headers=auth_headers)
                await _handle_auth_error(prof_resp)
                if prof_resp.status_code == 200:
                    new_history_id = str(prof_resp.json().get("historyId") or "") or new_history_id

                list_resp = await client.get(
                    GMAIL_MESSAGES_URL,
                    headers=auth_headers,
                    params={"q": "in:inbox -from:me", "maxResults": 50},
                )
                await _handle_auth_error(list_resp)
                if list_resp.status_code != 200:
                    raise AppError(
                        f"Failed to list Gmail messages ({list_resp.status_code}).",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        code="gmail_list_failed",
                    )
                for m in list_resp.json().get("messages") or []:
                    mid = m.get("id")
                    if mid and mid not in message_ids:
                        message_ids.append(mid)

            ingested_new = 0
            matched_count = 0
            unmatched_count = 0

            for mid in message_ids:
                if await self.incoming.find_one({"gmail_message_id": mid}):
                    continue
                msg_resp = await client.get(
                    f"{GMAIL_MESSAGES_URL}/{mid}",
                    headers=auth_headers,
                    params={"format": "full"},
                )
                await _handle_auth_error(msg_resp)
                if msg_resp.status_code != 200:
                    continue
                is_new, is_matched = await self._ingest_message(
                    owner_id=user_id,
                    my_gmail=my_gmail,
                    msg_resource=msg_resp.json(),
                )
                if is_new:
                    ingested_new += 1
                    if is_matched:
                        matched_count += 1
                    else:
                        unmatched_count += 1

            now = utc_now()
            await self.settings_col.update_one(
                {"key": gmail._conn_key(user_id)},
                {
                    "$set": {
                        "history_id": new_history_id,
                        "last_sync_at": now,
                        "updated_at": now,
                    }
                },
            )
            return SyncInboxResponse(
                mode=mode,
                messages_scanned=len(message_ids),
                new_messages_ingested=ingested_new,
                matched_replies=matched_count,
                unmatched_messages=unmatched_count,
                history_id=new_history_id,
            )
        finally:
            if should_close:
                await client.aclose()

    async def list_inbox(
        self,
        *,
        owner_id: str,
        search: str = "",
        filter_mode: str = "all",
    ) -> InboxListResponse:
        query: dict[str, Any] = {"owner_id": owner_id}
        if filter_mode == "matched":
            query["matched"] = True
        elif filter_mode == "unmatched":
            query["matched"] = False
        elif filter_mode == "unread":
            query["is_read"] = False

        if search.strip():
            escaped = re.escape(search.strip())
            query["$or"] = [
                {"company_name": {"$regex": escaped, "$options": "i"}},
                {"sender_email": {"$regex": escaped, "$options": "i"}},
                {"subject": {"$regex": escaped, "$options": "i"}},
                {"snippet": {"$regex": escaped, "$options": "i"}},
            ]

        docs = await self.incoming.find(query).sort("received_at", -1).to_list(length=200)
        items: list[IncomingMessageOut] = []
        for doc in docs:
            serialized = serialize_id(doc)
            assert serialized is not None

            app_ctx: OriginalApplicationContext | None = None
            if doc.get("matched") and doc.get("company_id") and doc.get("contact_id"):
                app_doc = await self.applications.find_one(
                    {"company_id": doc["company_id"], "contact_id": doc["contact_id"]}
                )
                sent_log = await self.email_logs.find_one(
                    {
                        "company_id": doc["company_id"],
                        "contact_id": doc["contact_id"],
                        "delivery_status": EmailDeliveryStatus.SENT.value,
                    }
                )
                app_ctx = OriginalApplicationContext(
                    application_id=str(app_doc["_id"]) if app_doc else None,
                    application_status=app_doc.get("status") if app_doc else None,
                    sent_at=sent_log.get("sent_at") if sent_log else None,
                    received_at=app_doc.get("received_at") if app_doc else doc.get("received_at"),
                    campaign_id=sent_log.get("campaign_id") if sent_log else None,
                    gmail_message_id=sent_log.get("gmail_message_id") if sent_log else None,
                )

            items.append(
                IncomingMessageOut(
                    id=serialized["id"],
                    gmail_message_id=serialized["gmail_message_id"],
                    gmail_thread_id=serialized["gmail_thread_id"],
                    sender_name=serialized.get("sender_name"),
                    sender_email=serialized["sender_email"],
                    recipient_email=serialized.get("recipient_email"),
                    subject=serialized["subject"],
                    snippet=serialized["snippet"],
                    body_text=serialized["body_text"],
                    received_at=serialized["received_at"],
                    is_read=bool(serialized.get("is_read", False)),
                    matched=bool(serialized.get("matched", False)),
                    match_reason=serialized.get("match_reason"),
                    company_id=serialized.get("company_id"),
                    company_name=serialized.get("company_name"),
                    contact_id=serialized.get("contact_id"),
                    gmail_url=f"https://mail.google.com/mail/u/0/#inbox/{serialized['gmail_thread_id']}",
                    application_context=app_ctx,
                    ai_analysis=(
                        ReplyAnalysisOut(**serialized["ai_analysis"])
                        if serialized.get("ai_analysis")
                        else None
                    ),
                )
            )

        total_count = await self.incoming.count_documents({"owner_id": owner_id})
        unread_count = await self.incoming.count_documents({"owner_id": owner_id, "is_read": False})
        matched_count = await self.incoming.count_documents({"owner_id": owner_id, "matched": True})
        unmatched_count = await self.incoming.count_documents({"owner_id": owner_id, "matched": False})

        return InboxListResponse(
            items=items,
            total_count=total_count,
            unread_count=unread_count,
            matched_count=matched_count,
            unmatched_count=unmatched_count,
        )

    async def mark_as_read(self, *, owner_id: str, message_id: str) -> IncomingMessageOut:
        if not ObjectId.is_valid(message_id):
            raise AppError("Invalid message ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.incoming.find_one({"_id": ObjectId(message_id), "owner_id": owner_id})
        if not doc:
            raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        now = utc_now()
        await self.incoming.update_one(
            {"_id": ObjectId(message_id)},
            {"$set": {"is_read": True, "updated_at": now}},
        )
        await self.threads.update_one(
            {"gmail_thread_id": doc["gmail_thread_id"]},
            {"$set": {"is_read": True, "updated_at": now}},
        )
        res = await self.list_inbox(owner_id=owner_id)
        for item in res.items:
            if item.id == message_id:
                return item
        raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

    async def analyze_message(self, *, owner_id: str, message_id: str) -> IncomingMessageOut:
        """Generate or regenerate structured AI analysis for an incoming message."""
        if not ObjectId.is_valid(message_id):
            raise AppError("Invalid message ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.incoming.find_one({"_id": ObjectId(message_id), "owner_id": owner_id})
        if not doc:
            raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        analysis = await AIService(self.db).analyze_reply(
            user_id=owner_id,
            subject=doc.get("subject", ""),
            body_text=doc.get("body_text", ""),
        )
        await self.incoming.update_one(
            {"_id": ObjectId(message_id)},
            {"$set": {"ai_analysis": analysis.model_dump(), "updated_at": utc_now()}},
        )
        res = await self.list_inbox(owner_id=owner_id)
        for item in res.items:
            if item.id == message_id:
                return item
        raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

    async def apply_suggested_status(
        self,
        *,
        owner_id: str,
        actor_email: str,
        message_id: str,
        new_status: ApplicationStatus,
        confirmed: bool,
    ) -> IncomingMessageOut:
        """Explicitly confirm and apply an application status update from a matched reply."""
        if not confirmed:
            raise AppError(
                "Explicit user confirmation is required before updating application status.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="confirmation_required",
            )
        if not ObjectId.is_valid(message_id):
            raise AppError("Invalid message ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        doc = await self.incoming.find_one({"_id": ObjectId(message_id), "owner_id": owner_id})
        if not doc:
            raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        if not doc.get("matched") or not doc.get("company_id") or not doc.get("contact_id"):
            raise AppError(
                "Message is not matched to an application.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="message_unmatched",
            )

        now = utc_now()
        await self.applications.update_one(
            {"company_id": doc["company_id"], "contact_id": doc["contact_id"]},
            {
                "$set": {
                    "status": new_status.value,
                    "last_status_change_at": now,
                    "updated_at": now,
                }
            },
        )
        await self.audit_logs.insert_one(
            {
                "action": "application_status_confirmed",
                "actor": actor_email,
                "title": f"Updated application status to '{new_status.value}'",
                "description": f"Company: {doc.get('company_name')} | From AI/Inbox review",
                "created_at": now,
            }
        )
        res = await self.list_inbox(owner_id=owner_id)
        for item in res.items:
            if item.id == message_id:
                return item
        raise AppError("Message not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")


async def start_gmail_polling_loop(db: AsyncDatabase) -> asyncio.Task[None] | None:
    """Start background periodic Gmail sync loop for local development when enabled."""
    settings = get_settings()
    if not settings.GMAIL_POLL_ENABLED:
        return None

    async def _poll() -> None:
        while True:
            try:
                async for conn in db[collections.SETTINGS].find({"connected": True}):
                    owner_id = conn.get("owner_id")
                    if owner_id:
                        try:
                            await InboxService(db).sync_gmail(user_id=str(owner_id))
                        except AppError:
                            pass
            except Exception:
                logger.warning("Periodic Gmail poll iteration encountered an error.")
            await asyncio.sleep(settings.GMAIL_POLL_INTERVAL_SECONDS)

    return asyncio.create_task(_poll())
