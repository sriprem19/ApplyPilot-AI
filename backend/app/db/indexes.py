"""Idempotent MongoDB index creation across all collections."""

import logging
from pymongo import ASCENDING, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.db import collections


logger = logging.getLogger(__name__)


async def ensure_indexes(db: AsyncDatabase) -> None:
    """Create indexes and uniqueness constraints for all collections."""
    # users
    await db[collections.USERS].create_index([("email", ASCENDING)], unique=True, name="uq_users_email")

    # companies (normalized_name prevents duplicate company entries)
    await db[collections.COMPANIES].create_index(
        [("normalized_name", ASCENDING)], unique=True, name="uq_companies_normalized_name"
    )
    await db[collections.COMPANIES].create_index([("name", ASCENDING)], name="idx_companies_name")

    # contacts (unique email per company, fast lookup by email & company_id)
    await db[collections.CONTACTS].create_index(
        [("email", ASCENDING)], unique=True, name="uq_contacts_email"
    )
    await db[collections.CONTACTS].create_index([("company_id", ASCENDING)], name="idx_contacts_company_id")

    # resumes (unique sha256 per owner)
    await db[collections.RESUMES].create_index([("owner_id", ASCENDING)], name="idx_resumes_owner_id")
    await db[collections.RESUMES].create_index([("is_default", ASCENDING)], name="idx_resumes_is_default")
    await db[collections.RESUMES].create_index(
        [("owner_id", ASCENDING), ("sha256", ASCENDING)],
        unique=True,
        name="uq_resumes_owner_sha256",
    )

    # email_templates (key + version unique)
    await db[collections.EMAIL_TEMPLATES].create_index(
        [("key", ASCENDING), ("version", ASCENDING)],
        unique=True,
        name="uq_email_templates_key_version",
    )

    # campaigns
    await db[collections.CAMPAIGNS].create_index([("status", ASCENDING)], name="idx_campaigns_status")
    await db[collections.CAMPAIGNS].create_index([("created_at", DESCENDING)], name="idx_campaigns_created_at")

    # email_logs: prevent the same campaign from sending twice to the same recipient
    await db[collections.EMAIL_LOGS].create_index(
        [("campaign_id", ASCENDING), ("contact_id", ASCENDING)],
        unique=True,
        name="uq_email_logs_campaign_contact",
    )
    await db[collections.EMAIL_LOGS].create_index([("delivery_status", ASCENDING)], name="idx_email_logs_status")
    await db[collections.EMAIL_LOGS].create_index(
        [("gmail_thread_id", ASCENDING)], sparse=True, name="idx_email_logs_gmail_thread"
    )
    await db[collections.EMAIL_LOGS].create_index(
        [("gmail_message_id", ASCENDING)], sparse=True, name="idx_email_logs_gmail_message"
    )

    # email_threads
    await db[collections.EMAIL_THREADS].create_index(
        [("gmail_thread_id", ASCENDING)], unique=True, name="uq_email_threads_gmail_thread_id"
    )
    await db[collections.EMAIL_THREADS].create_index(
        [("company_id", ASCENDING), ("last_message_at", DESCENDING)],
        name="idx_email_threads_company_last_msg",
    )
    await db[collections.EMAIL_THREADS].create_index([("is_read", ASCENDING)], name="idx_email_threads_is_read")

    # incoming_messages (prevent duplicate message ingestion)
    await db[collections.INCOMING_MESSAGES].create_index(
        [("gmail_message_id", ASCENDING)], unique=True, name="uq_incoming_messages_gmail_id"
    )
    await db[collections.INCOMING_MESSAGES].create_index(
        [("gmail_thread_id", ASCENDING)], name="idx_incoming_messages_thread_id"
    )
    await db[collections.INCOMING_MESSAGES].create_index(
        [("matched", ASCENDING), ("is_read", ASCENDING), ("received_at", DESCENDING)],
        name="idx_incoming_messages_filter",
    )

    # applications (one application per company+contact or per company)
    await db[collections.APPLICATIONS].create_index(
        [("company_id", ASCENDING), ("contact_id", ASCENDING)],
        unique=True,
        name="uq_applications_company_contact",
    )
    await db[collections.APPLICATIONS].create_index([("status", ASCENDING)], name="idx_applications_status")

    # notifications
    await db[collections.NOTIFICATIONS].create_index(
        [("idempotency_key", ASCENDING)], unique=True, name="uq_notifications_idempotency_key"
    )
    await db[collections.NOTIFICATIONS].create_index(
        [("whatsapp_message_id", ASCENDING)], sparse=True, name="idx_notifications_wa_msg_id"
    )
    await db[collections.NOTIFICATIONS].create_index(
        [("created_at", DESCENDING)], name="idx_notifications_created_at"
    )
    await db[collections.NOTIFICATIONS].create_index([("status", ASCENDING)], name="idx_notifications_status")

    # webhook_events (deduplicate Meta webhook callbacks)
    await db[collections.WEBHOOK_EVENTS].create_index(
        [("event_key", ASCENDING)], unique=True, name="uq_webhook_events_key"
    )

    # settings (single-user key-value configuration)
    await db[collections.SETTINGS].create_index([("key", ASCENDING)], unique=True, name="uq_settings_key")

    # audit_logs (immutable trail for approvals & sending actions)
    await db[collections.AUDIT_LOGS].create_index(
        [("created_at", DESCENDING)], name="idx_audit_logs_created_at"
    )
    await db[collections.AUDIT_LOGS].create_index([("action", ASCENDING)], name="idx_audit_logs_action")

    logger.info("MongoDB indexes ensured across all collections")
