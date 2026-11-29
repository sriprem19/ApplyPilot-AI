"""Tests verifying the immutable internship email template is exact and unaltered."""

from app.core.constants import (
    IMMUTABLE_EMAIL_BODY,
    IMMUTABLE_EMAIL_SUBJECT,
    IMMUTABLE_EMAIL_TEMPLATE,
)


def test_immutable_email_subject_is_exact() -> None:
    assert IMMUTABLE_EMAIL_SUBJECT == "Application for Unpaid IT Internship – 2027 B.Tech Student"


def test_immutable_email_body_contains_exact_content() -> None:
    expected_lines = [
        "Dear Hiring Team,",
        "My name is Punna Sri Prem, and I am a 2027 B.Tech student from Keshav Memorial Institute of Technology (KMIT), specializing in Computer Science Engineering (AI & ML).",
        "I am interested in joining your company as an unpaid IT intern to gain practical experience, work on real-world projects, and enhance my technical skills.",
        "I have hands-on experience with Python, React.js, FastAPI, Flask, Flutter, TensorFlow, and MongoDB. I have worked on projects such as InterviewProAI, an AI-powered interview preparation platform, SafeHer, a women safety mobile application, and a Generative AI-based Jewellery Pattern Generator.",
        "I am eager to learn, contribute to your team, and gain industry exposure. Please consider me for any suitable internship opportunities.",
        "I have attached my resume for your reference.",
        "Thank you for your time and consideration.",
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
