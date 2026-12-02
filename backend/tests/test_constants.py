"""Tests verifying the immutable internship email template is exact and unaltered."""

from app.core.constants import (
    IMMUTABLE_EMAIL_BODY,
    IMMUTABLE_EMAIL_SUBJECT,
    IMMUTABLE_EMAIL_TEMPLATE,
)


def test_immutable_email_subject_is_exact() -> None:
    assert (
        IMMUTABLE_EMAIL_SUBJECT
        == "Application for Software & AI/ML Internship – Punna Sri Prem (2027 B.Tech)"
    )


def test_immutable_email_body_contains_exact_content() -> None:
    expected_lines = [
        "Dear Hiring Team,",
        "",
        "My name is Punna Sri Prem, and I am a 2027 B.Tech student at Keshav Memorial Institute of Technology (KMIT), specializing in Computer Science and Engineering (AI & ML).",
        "",
        "I would welcome the opportunity to join your team as an unpaid intern for 3 months to gain hands-on industry experience, contribute to real-world projects, and add value to your company. Should my performance meet your expectations during this period, I would be grateful to be considered for a formal internship or full-time offer.",
        "",
        "I have practical experience with Python, React.js, FastAPI, Flask, Flutter, TensorFlow, and MongoDB, and have built projects including InterviewProAI (an AI-powered interview preparation platform), SafeHer (a women's safety mobile application), and a Generative AI-based Jewellery Pattern Generator.",
        "",
        "I am eager to learn, take ownership, and make a meaningful impact on your team. I have attached my resume for your review and would appreciate your consideration for any suitable opportunities.",
        "",
        "Thank you for your time and consideration.",
        "",
        "Best regards,",
        "Punna Sri Prem",
        "B.Tech – CSE (AI & ML), 2027 Batch",
        "Keshav Memorial Institute of Technology",
        "Phone: +91 7093760819",
        "Email: punnasriprem1411@gmail.com",
        "GitHub: https://github.com/sriprem19",
    ]
    assert IMMUTABLE_EMAIL_BODY == "\n".join(expected_lines)
    assert IMMUTABLE_EMAIL_TEMPLATE["immutable"] is True
