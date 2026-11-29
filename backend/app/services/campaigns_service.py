"""Campaign preparation, immutable email preview, explicit approval, and persistent sending queue."""

import asyncio
from datetime import timedelta
import logging
from typing import Any

from bson import ObjectId
from fastapi import status
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.constants import (
    ApplicationStatus,
    CampaignStatus,
    EmailDeliveryStatus,
    IMMUTABLE_EMAIL_BODY,
    IMMUTABLE_EMAIL_SUBJECT,
    IMMUTABLE_EMAIL_TEMPLATE,
)
from app.core.exceptions import AppError
from app.db import collections
from app.db.repositories.base import serialize_id, utc_now
from app.models.campaigns import (
    CampaignCreateRequest,
    CampaignOut,
    CampaignPreviewResponse,
    CampaignProgressCounts,
    CampaignRecipientPreview,
    CampaignRetryRequest,
)
from app.models.gmail import SingleRecipientSendResponse
from app.services.gmail_service import GmailService
from app.services.resumes_service import _to_resume_out


logger = logging.getLogger(__name__)
_active_campaign_tasks: dict[str, asyncio.Task[None]] = {}


def spawn_campaign_worker(
    db: AsyncDatabase,
    campaign_id: str,
    owner_id: str,
    owner_email: str,
) -> None:
    """Launch a background sequential queue worker for a campaign if not already running."""
    existing = _active_campaign_tasks.get(campaign_id)
    if existing is not None and not existing.done():
        return

    async def _runner() -> None:
        try:
            await CampaignsService(db).process_campaign_queue(
                campaign_id=campaign_id,
                owner_id=owner_id,
                owner_email=owner_email,
            )
        except Exception:
            logger.exception("Campaign worker crashed for campaign_id=%s", campaign_id)
        finally:
            _active_campaign_tasks.pop(campaign_id, None)

    _active_campaign_tasks[campaign_id] = asyncio.create_task(_runner())


async def recover_interrupted_campaigns(db: AsyncDatabase) -> None:
    """Recover queue state safely after a backend restart."""
    now = utc_now()
    # Mark any mid-flight 'processing' items as ambiguous failures (never blindly resend)
    await db[collections.EMAIL_LOGS].update_many(
        {"delivery_status": EmailDeliveryStatus.PROCESSING.value},
        {
            "$set": {
                "delivery_status": EmailDeliveryStatus.FAILED.value,
                "failure_kind": "ambiguous",
                "error_message": "Backend restarted while send was in progress; verify in Gmail Sent before retrying.",
                "updated_at": now,
            }
        },
    )

    # Resume any campaigns that were actively 'sending'
    sending_campaigns = await db[collections.CAMPAIGNS].find(
        {"status": CampaignStatus.SENDING.value}
    ).to_list(length=50)
    for camp in sending_campaigns:
        cid = str(camp["_id"])
        owner_id = str(camp["owner_id"])
        pending_count = await db[collections.EMAIL_LOGS].count_documents(
            {"campaign_id": cid, "delivery_status": EmailDeliveryStatus.PENDING.value}
        )
        if pending_count > 0:
            spawn_campaign_worker(db, cid, owner_id, "system_recovery")
        else:
            await db[collections.CAMPAIGNS].update_one(
                {"_id": camp["_id"]},
                {
                    "$set": {
                        "status": CampaignStatus.COMPLETED.value,
                        "completed_at": now,
                        "updated_at": now,
                    }
                },
            )


class CampaignsService:
    """Manages campaign drafts, previews, approvals, and persistent sequential sending."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db
        self.campaigns = db[collections.CAMPAIGNS]
        self.contacts = db[collections.CONTACTS]
        self.companies = db[collections.COMPANIES]
        self.resumes = db[collections.RESUMES]
        self.email_logs = db[collections.EMAIL_LOGS]
        self.applications = db[collections.APPLICATIONS]
        self.audit_logs = db[collections.AUDIT_LOGS]

    async def compute_progress(self, campaign_id: str) -> CampaignProgressCounts:
        logs = await self.email_logs.find({"campaign_id": campaign_id}).to_list(length=1000)
        total = len(logs)
        counts = {
            "pending": 0,
            "processing": 0,
            "sent": 0,
            "failed": 0,
            "skipped": 0,
            "cancelled": 0,
        }
        for log in logs:
            st = log.get("delivery_status")
            if st in (EmailDeliveryStatus.PENDING.value, EmailDeliveryStatus.APPROVED.value, EmailDeliveryStatus.PENDING_APPROVAL.value):
                counts["pending"] += 1
            elif st == EmailDeliveryStatus.PROCESSING.value:
                counts["processing"] += 1
            elif st == EmailDeliveryStatus.SENT.value:
                counts["sent"] += 1
            elif st == EmailDeliveryStatus.FAILED.value:
                counts["failed"] += 1
            elif st == EmailDeliveryStatus.SKIPPED.value:
                counts["skipped"] += 1
            elif st == EmailDeliveryStatus.CANCELLED.value:
                counts["cancelled"] += 1

        terminal = counts["sent"] + counts["failed"] + counts["skipped"] + counts["cancelled"]
        pct = round((terminal / total) * 100, 1) if total > 0 else 0.0
        return CampaignProgressCounts(
            total_recipients=total,
            pending=counts["pending"],
            processing=counts["processing"],
            sent=counts["sent"],
            failed=counts["failed"],
            skipped=counts["skipped"],
            cancelled=counts["cancelled"],
            progress_percentage=pct,
        )

    async def _serialize_campaign(self, doc: dict[str, Any]) -> CampaignOut:
        serialized = serialize_id(doc)
        assert serialized is not None
        progress = await self.compute_progress(serialized["id"])
        return CampaignOut(**serialized, progress=progress)

    async def list_campaigns(self, *, owner_id: str) -> list[CampaignOut]:
        docs = (
            await self.campaigns.find({"owner_id": owner_id})
            .sort("created_at", -1)
            .to_list(length=100)
        )
        return [await self._serialize_campaign(doc) for doc in docs]

    async def create_campaign(
        self, *, owner_id: str, owner_email: str, payload: CampaignCreateRequest
    ) -> CampaignOut:
        if payload.resume_id:
            if not ObjectId.is_valid(payload.resume_id):
                raise AppError("Invalid resume ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
            resume_doc = await self.resumes.find_one(
                {"_id": ObjectId(payload.resume_id), "owner_id": owner_id}
            )
        else:
            resume_doc = await self.resumes.find_one({"owner_id": owner_id, "is_default": True})

        if not resume_doc:
            raise AppError(
                "Please upload and select a default resume PDF before creating a campaign.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="resume_required",
            )

        unique_contact_ids = list(dict.fromkeys(payload.contact_ids))
        contact_docs: list[dict[str, Any]] = []
        seen_emails: set[str] = set()
        for cid in unique_contact_ids:
            if not ObjectId.is_valid(cid):
                continue
            cdoc = await self.contacts.find_one({"_id": ObjectId(cid)})
            if cdoc and cdoc["email"].lower() not in seen_emails:
                seen_emails.add(cdoc["email"].lower())
                contact_docs.append(cdoc)

        if not contact_docs:
            raise AppError(
                "No valid imported contacts were selected for this campaign.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="contacts_required",
            )

        now = utc_now()
        campaign_doc = {
            "owner_id": owner_id,
            "name": payload.name.strip(),
            "template_key": IMMUTABLE_EMAIL_TEMPLATE["key"],
            "template_version": IMMUTABLE_EMAIL_TEMPLATE["version"],
            "resume_id": str(resume_doc["_id"]),
            "resume_filename": resume_doc["filename"],
            "status": CampaignStatus.PENDING_APPROVAL.value,
            "total_recipients": len(contact_docs),
            "approved_at": None,
            "started_at": None,
            "paused_at": None,
            "completed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        res = await self.campaigns.insert_one(campaign_doc)
        campaign_id = str(res.inserted_id)
        campaign_doc["_id"] = res.inserted_id

        for cdoc in contact_docs:
            await self.email_logs.insert_one(
                {
                    "campaign_id": campaign_id,
                    "company_id": cdoc["company_id"],
                    "contact_id": str(cdoc["_id"]),
                    "recipient_email": cdoc["email"],
                    "delivery_status": EmailDeliveryStatus.PENDING_APPROVAL.value,
                    "failure_kind": None,
                    "gmail_message_id": None,
                    "gmail_thread_id": None,
                    "error_message": None,
                    "approved_at": None,
                    "sent_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
            )

        await self.audit_logs.insert_one(
            {
                "action": "campaign_created",
                "actor": owner_email,
                "title": f"Prepared campaign '{payload.name.strip()}'",
                "description": f"{len(contact_docs)} recipients | Resume: {resume_doc['filename']}",
                "created_at": now,
            }
        )

        return await self._serialize_campaign(campaign_doc)

    async def preview_campaign(self, *, owner_id: str, campaign_id: str) -> CampaignPreviewResponse:
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        resume_doc = await self.resumes.find_one(
            {"_id": ObjectId(campaign_doc["resume_id"]), "owner_id": owner_id}
        )
        if not resume_doc:
            raise AppError(
                "Attached resume for this campaign no longer exists.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="resume_missing",
            )

        logs = await self.email_logs.find({"campaign_id": campaign_id}).to_list(length=500)
        recipients: list[CampaignRecipientPreview] = []
        for log in logs:
            company_name = "Unknown Company"
            if ObjectId.is_valid(log["company_id"]):
                comp = await self.companies.find_one({"_id": ObjectId(log["company_id"])})
                if comp:
                    company_name = comp["name"]
            contact_name = None
            if ObjectId.is_valid(log["contact_id"]):
                cont = await self.contacts.find_one({"_id": ObjectId(log["contact_id"])})
                if cont:
                    contact_name = cont.get("name")
            recipients.append(
                CampaignRecipientPreview(
                    contact_id=log["contact_id"],
                    company_id=log["company_id"],
                    company_name=company_name,
                    contact_name=contact_name,
                    recipient_email=log["recipient_email"],
                    delivery_status=EmailDeliveryStatus(log["delivery_status"]),
                    failure_kind=log.get("failure_kind"),
                    error_message=log.get("error_message"),
                    gmail_message_id=log.get("gmail_message_id"),
                    gmail_thread_id=log.get("gmail_thread_id"),
                    sent_at=log.get("sent_at"),
                )
            )

        return CampaignPreviewResponse(
            campaign=await self._serialize_campaign(campaign_doc),
            subject=IMMUTABLE_EMAIL_SUBJECT,
            body=IMMUTABLE_EMAIL_BODY,
            template_immutable=True,
            resume=_to_resume_out(resume_doc),
            recipients=recipients,
        )

    async def approve_campaign(
        self, *, owner_id: str, owner_email: str, campaign_id: str
    ) -> CampaignOut:
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        now = utc_now()
        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": CampaignStatus.APPROVED.value, "approved_at": now, "updated_at": now}},
        )
        await self.email_logs.update_many(
            {"campaign_id": campaign_id, "delivery_status": EmailDeliveryStatus.PENDING_APPROVAL.value},
            {"$set": {"delivery_status": EmailDeliveryStatus.APPROVED.value, "approved_at": now, "updated_at": now}},
        )

        logs = await self.email_logs.find({"campaign_id": campaign_id}).to_list(length=500)
        for log in logs:
            await self.applications.update_one(
                {
                    "company_id": log["company_id"],
                    "contact_id": log["contact_id"],
                    "status": ApplicationStatus.NOT_APPLIED.value,
                },
                {
                    "$set": {
                        "status": ApplicationStatus.APPROVED.value,
                        "last_status_change_at": now,
                        "updated_at": now,
                    }
                },
            )

        await self.audit_logs.insert_one(
            {
                "action": "campaign_approved",
                "actor": owner_email,
                "title": f"Approved campaign '{campaign_doc['name']}'",
                "description": f"Approved {campaign_doc['total_recipients']} recipients.",
                "created_at": now,
            }
        )

        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def _require_gmail_connected(self, user_id: str) -> None:
        gmail_status = await GmailService(self.db).get_status(user_id=user_id)
        if not gmail_status.connected:
            raise AppError(
                "Gmail is not connected. Connect your Gmail account in Settings before sending.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="gmail_not_connected",
            )

    async def start_campaign(
        self,
        *,
        owner_id: str,
        owner_email: str,
        campaign_id: str,
        confirmed: bool,
        spawn_worker: bool = True,
    ) -> CampaignOut:
        if not confirmed:
            raise AppError(
                "Explicit confirmation is required to start campaign sending.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="confirmation_required",
            )
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        if campaign_doc["status"] != CampaignStatus.APPROVED.value:
            raise AppError(
                "Campaign must be in 'approved' status before starting.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="campaign_not_approved",
            )

        await self._require_gmail_connected(owner_id)

        now = utc_now()
        logs = await self.email_logs.find({"campaign_id": campaign_id}).to_list(length=1000)
        for log in logs:
            if log.get("delivery_status") != EmailDeliveryStatus.APPROVED.value:
                continue
            already_sent = await self.email_logs.find_one(
                {
                    "recipient_email": log["recipient_email"],
                    "delivery_status": EmailDeliveryStatus.SENT.value,
                }
            )
            if already_sent:
                await self.email_logs.update_one(
                    {"_id": log["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.SKIPPED.value,
                            "error_message": "Duplicate recipient email already sent.",
                            "updated_at": now,
                        }
                    },
                )
            else:
                await self.email_logs.update_one(
                    {"_id": log["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.PENDING.value,
                            "updated_at": now,
                        }
                    },
                )

        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {
                "$set": {
                    "status": CampaignStatus.SENDING.value,
                    "started_at": now,
                    "updated_at": now,
                }
            },
        )
        await self.audit_logs.insert_one(
            {
                "action": "campaign_started",
                "actor": owner_email,
                "title": f"Started campaign '{campaign_doc['name']}'",
                "description": "Queued approved recipients for sequential Gmail sending.",
                "created_at": now,
            }
        )

        if spawn_worker:
            spawn_campaign_worker(self.db, campaign_id, owner_id, owner_email)

        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def pause_campaign(
        self, *, owner_id: str, owner_email: str, campaign_id: str
    ) -> CampaignOut:
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        if campaign_doc["status"] != CampaignStatus.SENDING.value:
            raise AppError(
                "Only actively sending campaigns can be paused.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_campaign_state",
            )

        now = utc_now()
        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": CampaignStatus.PAUSED.value, "paused_at": now, "updated_at": now}},
        )
        await self.audit_logs.insert_one(
            {
                "action": "campaign_paused",
                "actor": owner_email,
                "title": f"Paused campaign '{campaign_doc['name']}'",
                "description": "Remaining pending recipients paused.",
                "created_at": now,
            }
        )
        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def resume_campaign(
        self,
        *,
        owner_id: str,
        owner_email: str,
        campaign_id: str,
        spawn_worker: bool = True,
    ) -> CampaignOut:
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")
        if campaign_doc["status"] != CampaignStatus.PAUSED.value:
            raise AppError(
                "Only paused campaigns can be resumed.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="invalid_campaign_state",
            )

        await self._require_gmail_connected(owner_id)
        now = utc_now()
        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": CampaignStatus.SENDING.value, "updated_at": now}},
        )
        await self.audit_logs.insert_one(
            {
                "action": "campaign_resumed",
                "actor": owner_email,
                "title": f"Resumed campaign '{campaign_doc['name']}'",
                "description": "Resumed sequential sending for remaining pending recipients.",
                "created_at": now,
            }
        )
        if spawn_worker:
            spawn_campaign_worker(self.db, campaign_id, owner_id, owner_email)

        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def cancel_campaign(
        self, *, owner_id: str, owner_email: str, campaign_id: str
    ) -> CampaignOut:
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        now = utc_now()
        await self.email_logs.update_many(
            {
                "campaign_id": campaign_id,
                "delivery_status": {
                    "$in": [
                        EmailDeliveryStatus.PENDING.value,
                        EmailDeliveryStatus.APPROVED.value,
                        EmailDeliveryStatus.PENDING_APPROVAL.value,
                    ]
                },
            },
            {"$set": {"delivery_status": EmailDeliveryStatus.CANCELLED.value, "updated_at": now}},
        )
        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": CampaignStatus.CANCELLED.value, "updated_at": now}},
        )
        await self.audit_logs.insert_one(
            {
                "action": "campaign_cancelled",
                "actor": owner_email,
                "title": f"Cancelled campaign '{campaign_doc['name']}'",
                "description": "Cancelled all remaining unsent recipients.",
                "created_at": now,
            }
        )
        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def retry_failed_recipients(
        self,
        *,
        owner_id: str,
        owner_email: str,
        campaign_id: str,
        payload: CampaignRetryRequest,
        spawn_worker: bool = True,
    ) -> CampaignOut:
        if not payload.confirmed:
            raise AppError(
                "Explicit confirmation is required before retrying failed recipients.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="confirmation_required",
            )
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")
        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        await self._require_gmail_connected(owner_id)

        query: dict[str, Any] = {
            "campaign_id": campaign_id,
            "delivery_status": EmailDeliveryStatus.FAILED.value,
        }
        if payload.contact_ids:
            query["contact_id"] = {"$in": payload.contact_ids}

        failed_logs = await self.email_logs.find(query).to_list(length=500)
        if not failed_logs:
            raise AppError(
                "No failed recipients found to retry.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="no_failed_recipients",
            )

        non_transient = [
            log for log in failed_logs if log.get("failure_kind") in ("permanent", "ambiguous")
        ]
        if non_transient and not payload.include_permanent_or_ambiguous:
            raise AppError(
                "Selected failures include permanent or ambiguous outcomes. Confirm include_permanent_or_ambiguous=true to retry.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="permanent_or_ambiguous_confirmation_required",
            )

        now = utc_now()
        requeued = 0
        for log in failed_logs:
            if log.get("gmail_message_id"):
                continue  # Safety guard: never retry if a message ID was recorded
            await self.email_logs.update_one(
                {"_id": log["_id"]},
                {
                    "$set": {
                        "delivery_status": EmailDeliveryStatus.PENDING.value,
                        "error_message": None,
                        "failure_kind": None,
                        "updated_at": now,
                    }
                },
            )
            requeued += 1

        await self.campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": CampaignStatus.SENDING.value, "updated_at": now}},
        )
        await self.audit_logs.insert_one(
            {
                "action": "campaign_retried",
                "actor": owner_email,
                "title": f"Retried {requeued} failed recipients in '{campaign_doc['name']}'",
                "description": f"Include permanent/ambiguous: {payload.include_permanent_or_ambiguous}",
                "created_at": now,
            }
        )

        if spawn_worker and requeued > 0:
            spawn_campaign_worker(self.db, campaign_id, owner_id, owner_email)

        updated = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
        assert updated is not None
        return await self._serialize_campaign(updated)

    async def process_campaign_queue(
        self,
        *,
        campaign_id: str,
        owner_id: str,
        owner_email: str,
        gmail_service: GmailService | None = None,
        interval_seconds: float | None = None,
    ) -> None:
        """Sequentially process pending recipients for an active 'sending' campaign."""
        settings = get_settings()
        delay = settings.CAMPAIGN_SEND_INTERVAL_SECONDS if interval_seconds is None else interval_seconds
        gmail = gmail_service or GmailService(self.db)

        while True:
            campaign_doc = await self.campaigns.find_one({"_id": ObjectId(campaign_id)})
            if not campaign_doc or campaign_doc.get("status") != CampaignStatus.SENDING.value:
                break

            # Conservative hourly rate limit check
            one_hour_ago = utc_now() - timedelta(hours=1)
            recent_sent = 0
            async for doc in self.email_logs.find(
                {"delivery_status": EmailDeliveryStatus.SENT.value}
            ):
                sent_at = doc.get("sent_at")
                if sent_at and sent_at >= one_hour_ago:
                    recent_sent += 1
            if recent_sent >= settings.CAMPAIGN_MAX_SENDS_PER_HOUR:
                now = utc_now()
                await self.campaigns.update_one(
                    {"_id": ObjectId(campaign_id)},
                    {"$set": {"status": CampaignStatus.PAUSED.value, "paused_at": now, "updated_at": now}},
                )
                await self.audit_logs.insert_one(
                    {
                        "action": "campaign_rate_limited",
                        "actor": "system",
                        "title": f"Paused '{campaign_doc['name']}' (hourly rate limit)",
                        "description": f"Reached {settings.CAMPAIGN_MAX_SENDS_PER_HOUR} sends/hour limit.",
                        "created_at": now,
                    }
                )
                break

            pending_docs = (
                await self.email_logs.find(
                    {"campaign_id": campaign_id, "delivery_status": EmailDeliveryStatus.PENDING.value}
                )
                .sort("created_at", 1)
                .limit(1)
                .to_list(length=1)
            )
            if not pending_docs:
                now = utc_now()
                await self.campaigns.update_one(
                    {"_id": ObjectId(campaign_id)},
                    {"$set": {"status": CampaignStatus.COMPLETED.value, "completed_at": now, "updated_at": now}},
                )
                await self.audit_logs.insert_one(
                    {
                        "action": "campaign_completed",
                        "actor": owner_email,
                        "title": f"Completed campaign '{campaign_doc['name']}'",
                        "description": "Finished processing all queued recipients.",
                        "created_at": now,
                    }
                )
                break

            log_doc = pending_docs[0]
            now = utc_now()

            # Idempotency & duplicate prevention check
            if log_doc.get("gmail_message_id"):
                await self.email_logs.update_one(
                    {"_id": log_doc["_id"]},
                    {"$set": {"delivery_status": EmailDeliveryStatus.SENT.value, "updated_at": now}},
                )
                continue

            dup_sent = await self.email_logs.find_one(
                {
                    "recipient_email": log_doc["recipient_email"],
                    "delivery_status": EmailDeliveryStatus.SENT.value,
                }
            )
            if dup_sent:
                await self.email_logs.update_one(
                    {"_id": log_doc["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.SKIPPED.value,
                            "error_message": "Duplicate recipient email already sent.",
                            "updated_at": now,
                        }
                    },
                )
                continue

            await self.email_logs.update_one(
                {"_id": log_doc["_id"]},
                {"$set": {"delivery_status": EmailDeliveryStatus.PROCESSING.value, "updated_at": now}},
            )

            try:
                send_res = await gmail.send_application_email(
                    user_id=owner_id,
                    recipient_email=log_doc["recipient_email"],
                    resume_id=campaign_doc["resume_id"],
                )
                sent_time = utc_now()
                await self.email_logs.update_one(
                    {"_id": log_doc["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.SENT.value,
                            "gmail_message_id": send_res["gmail_message_id"],
                            "gmail_thread_id": send_res["gmail_thread_id"],
                            "failure_kind": None,
                            "error_message": None,
                            "sent_at": sent_time,
                            "updated_at": sent_time,
                        }
                    },
                )
                await self.applications.update_one(
                    {"company_id": log_doc["company_id"], "contact_id": log_doc["contact_id"]},
                    {
                        "$set": {
                            "status": ApplicationStatus.SENT.value,
                            "last_status_change_at": sent_time,
                            "updated_at": sent_time,
                        }
                    },
                )
            except AppError as exc:
                fail_time = utc_now()
                await self.email_logs.update_one(
                    {"_id": log_doc["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.FAILED.value,
                            "failure_kind": exc.failure_kind or "permanent",
                            "error_message": exc.message,
                            "updated_at": fail_time,
                        }
                    },
                )
            except Exception as exc:
                fail_time = utc_now()
                await self.email_logs.update_one(
                    {"_id": log_doc["_id"]},
                    {
                        "$set": {
                            "delivery_status": EmailDeliveryStatus.FAILED.value,
                            "failure_kind": "ambiguous",
                            "error_message": f"Unexpected error ({type(exc).__name__}); verify in Gmail Sent before retrying.",
                            "updated_at": fail_time,
                        }
                    },
                )

            if delay > 0:
                await asyncio.sleep(delay)

    async def send_single_recipient(
        self,
        *,
        owner_id: str,
        owner_email: str,
        campaign_id: str,
        contact_id: str,
        approved: bool,
        gmail_service: GmailService | None = None,
    ) -> SingleRecipientSendResponse:
        """Send one approved recipient email via Gmail API with idempotency protection."""
        if not approved:
            raise AppError(
                "Explicit user approval is required before sending.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="approval_required",
            )
        if not ObjectId.is_valid(campaign_id):
            raise AppError("Invalid campaign ID.", status_code=status.HTTP_400_BAD_REQUEST, code="invalid_id")

        campaign_doc = await self.campaigns.find_one(
            {"_id": ObjectId(campaign_id), "owner_id": owner_id}
        )
        if not campaign_doc:
            raise AppError("Campaign not found.", status_code=status.HTTP_404_NOT_FOUND, code="not_found")

        if campaign_doc["status"] not in (CampaignStatus.APPROVED.value, CampaignStatus.SENDING.value):
            raise AppError(
                "Campaign must be explicitly approved before sending.",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="campaign_not_approved",
            )

        log_doc = await self.email_logs.find_one(
            {"campaign_id": campaign_id, "contact_id": contact_id}
        )
        if not log_doc:
            raise AppError(
                "Recipient is not part of this campaign.",
                status_code=status.HTTP_404_NOT_FOUND,
                code="recipient_not_found",
            )

        if (
            log_doc.get("delivery_status") == EmailDeliveryStatus.SENT.value
            or log_doc.get("gmail_message_id")
        ):
            raise AppError(
                "Email has already been sent to this recipient in this campaign.",
                status_code=status.HTTP_409_CONFLICT,
                code="duplicate_send_prevented",
            )

        now = utc_now()
        gmail = gmail_service or GmailService(self.db)
        try:
            send_result = await gmail.send_application_email(
                user_id=owner_id,
                recipient_email=log_doc["recipient_email"],
                resume_id=campaign_doc["resume_id"],
            )
        except AppError as exc:
            await self.email_logs.update_one(
                {"_id": log_doc["_id"]},
                {
                    "$set": {
                        "delivery_status": EmailDeliveryStatus.FAILED.value,
                        "failure_kind": exc.failure_kind or "permanent",
                        "error_message": exc.message,
                        "updated_at": now,
                    }
                },
            )
            await self.audit_logs.insert_one(
                {
                    "action": "email_send_failed",
                    "actor": owner_email,
                    "title": f"Failed to send email to {log_doc['recipient_email']}",
                    "description": exc.message,
                    "created_at": now,
                }
            )
            raise

        await self.email_logs.update_one(
            {"_id": log_doc["_id"]},
            {
                "$set": {
                    "delivery_status": EmailDeliveryStatus.SENT.value,
                    "gmail_message_id": send_result["gmail_message_id"],
                    "gmail_thread_id": send_result["gmail_thread_id"],
                    "failure_kind": None,
                    "error_message": None,
                    "sent_at": now,
                    "updated_at": now,
                }
            },
        )
        await self.applications.update_one(
            {"company_id": log_doc["company_id"], "contact_id": contact_id},
            {
                "$set": {
                    "status": ApplicationStatus.SENT.value,
                    "last_status_change_at": now,
                    "updated_at": now,
                }
            },
        )
        await self.audit_logs.insert_one(
            {
                "action": "email_sent",
                "actor": owner_email,
                "title": f"Sent application email to {log_doc['recipient_email']}",
                "description": (
                    f"Campaign: {campaign_doc['name']} | "
                    f"Message ID: {send_result['gmail_message_id']} | "
                    f"Thread ID: {send_result['gmail_thread_id']}"
                ),
                "created_at": now,
            }
        )

        return SingleRecipientSendResponse(
            campaign_id=campaign_id,
            contact_id=contact_id,
            recipient_email=log_doc["recipient_email"],
            delivery_status=EmailDeliveryStatus.SENT.value,
            gmail_message_id=send_result["gmail_message_id"],
            gmail_thread_id=send_result["gmail_thread_id"],
            sent_at=now,
        )
