"""Immutable domain constants and the version-controlled internship email template."""

from enum import StrEnum
import hashlib
from types import MappingProxyType


# =============================================================================
# NON-NEGOTIABLE IMMUTABLE APPLICATION EMAIL TEMPLATE
# Do NOT rewrite, personalize, or allow any AI model to alter this text.
# =============================================================================
IMMUTABLE_TEMPLATE_VERSION = "1.0.0"

IMMUTABLE_EMAIL_SUBJECT = "Application for Unpaid IT Internship – 2027 B.Tech Student"

IMMUTABLE_EMAIL_BODY = """Dear Hiring Team,
My name is Punna Sri Prem, and I am a 2027 B.Tech student from Keshav Memorial Institute of Technology (KMIT), specializing in Computer Science Engineering (AI & ML).
I am interested in joining your company as an unpaid IT intern to gain practical experience, work on real-world projects, and enhance my technical skills.
I have hands-on experience with Python, React.js, FastAPI, Flask, Flutter, TensorFlow, and MongoDB. I have worked on projects such as InterviewProAI, an AI-powered interview preparation platform, SafeHer, a women safety mobile application, and a Generative AI-based Jewellery Pattern Generator.
I am eager to learn, contribute to your team, and gain industry exposure. Please consider me for any suitable internship opportunities.
I have attached my resume for your reference.
Thank you for your time and consideration.
Best regards,
Punna Sri Prem
B.Tech – CSE (AI & ML), 2027 Batch
Keshav Memorial Institute of Technology
Phone: +91 7093760819
Email: punnasriprem1411@gmail.com
GitHub: https://github.com/sriprem19"""

IMMUTABLE_TEMPLATE_SHA256 = hashlib.sha256(
    f"{IMMUTABLE_EMAIL_SUBJECT}\n---\n{IMMUTABLE_EMAIL_BODY}".encode("utf-8")
).hexdigest()

IMMUTABLE_EMAIL_TEMPLATE = MappingProxyType(
    {
        "key": "default_unpaid_it_internship_2027",
        "version": IMMUTABLE_TEMPLATE_VERSION,
        "subject": IMMUTABLE_EMAIL_SUBJECT,
        "body": IMMUTABLE_EMAIL_BODY,
        "sha256": IMMUTABLE_TEMPLATE_SHA256,
        "immutable": True,
    }
)


class EmailDeliveryStatus(StrEnum):
    """Email sending/delivery status (kept strictly separate from application progress)."""

    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    PENDING = "pending"
    PROCESSING = "processing"
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class ApplicationStatus(StrEnum):
    """Internship application progress status."""

    NOT_APPLIED = "Not Applied"
    APPROVED = "Approved"
    SENT = "Sent"
    REPLIED = "Replied"
    INTERESTED = "Interested"
    INTERVIEW = "Interview"
    REJECTED = "Rejected"
    FOLLOW_UP = "Follow-up"
    CLOSED = "Closed"


class CampaignStatus(StrEnum):
    """Email campaign lifecycle status."""

    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SENDING = "sending"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
