"""Canonical MongoDB collection names for ApplyPilot AI."""

USERS = "users"
COMPANIES = "companies"
CONTACTS = "contacts"
RESUMES = "resumes"
CAMPAIGNS = "campaigns"
EMAIL_TEMPLATES = "email_templates"
EMAIL_LOGS = "email_logs"
EMAIL_THREADS = "email_threads"
INCOMING_MESSAGES = "incoming_messages"
APPLICATIONS = "applications"
NOTIFICATIONS = "notifications"
WEBHOOK_EVENTS = "webhook_events"
SETTINGS = "settings"
AUDIT_LOGS = "audit_logs"

ALL_COLLECTIONS: tuple[str, ...] = (
    USERS,
    COMPANIES,
    CONTACTS,
    RESUMES,
    CAMPAIGNS,
    EMAIL_TEMPLATES,
    EMAIL_LOGS,
    EMAIL_THREADS,
    INCOMING_MESSAGES,
    APPLICATIONS,
    NOTIFICATIONS,
    WEBHOOK_EVENTS,
    SETTINGS,
    AUDIT_LOGS,
)
