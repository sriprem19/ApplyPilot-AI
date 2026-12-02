"""Immutable domain constants and the version-controlled internship email template."""

from enum import StrEnum
import hashlib
from types import MappingProxyType


# =============================================================================
# NON-NEGOTIABLE IMMUTABLE APPLICATION EMAIL TEMPLATE
# Do NOT rewrite, personalize, or allow any AI model to alter this text.
# =============================================================================
IMMUTABLE_TEMPLATE_VERSION = "1.1.0"

IMMUTABLE_EMAIL_SUBJECT = "Application for Software & AI/ML Internship – Punna Sri Prem (2027 B.Tech)"

IMMUTABLE_EMAIL_BODY = """Dear Hiring Team,

My name is Punna Sri Prem, and I am a 2027 B.Tech student at Keshav Memorial Institute of Technology (KMIT), specializing in Computer Science and Engineering (AI & ML).

I would welcome the opportunity to join your team as an unpaid intern for 3 months to gain hands-on industry experience, contribute to real-world projects, and add value to your company. Should my performance meet your expectations during this period, I would be grateful to be considered for a formal internship or full-time offer.

I have practical experience with Python, React.js, FastAPI, Flask, Flutter, TensorFlow, and MongoDB, and have built projects including InterviewProAI (an AI-powered interview preparation platform), SafeHer (a women's safety mobile application), and a Generative AI-based Jewellery Pattern Generator.

I am eager to learn, take ownership, and make a meaningful impact on your team. I have attached my resume for your review and would appreciate your consideration for any suitable opportunities.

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
