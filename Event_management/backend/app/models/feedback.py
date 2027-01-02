from datetime import datetime, timezone
import secrets
from app.extensions import db

FEEDBACK_QUESTIONS = [
    {
        "key": "q1_organization",
        "number": 1,
        "label": "Overall Event Organization",
        "prompt": "How well was the event planned, scheduled, and organized?",
    },
    {
        "key": "q2_content_quality",
        "number": 2,
        "label": "Content & Competition Quality",
        "prompt": "How relevant, engaging, and useful was the competition/event content?",
    },
    {
        "key": "q3_arrangements",
        "number": 3,
        "label": "Venue & Technical Arrangements",
        "prompt": "How satisfied were you with the venue, facilities, or technical setup?",
    },
    {
        "key": "q4_support",
        "number": 4,
        "label": "Coordinator & Volunteer Support",
        "prompt": "How helpful and responsive were the coordinators and volunteers?",
    },
    {
        "key": "q5_recommendation",
        "number": 5,
        "label": "Future Participation & Recommendation",
        "prompt": "How likely are you to join or recommend future college events?",
    },
]

RATING_KEYS = [q["key"] for q in FEEDBACK_QUESTIONS]


class FeedbackRequest(db.Model):
    __tablename__ = "feedback_requests"
    __table_args__ = (
        db.UniqueConstraint("event_id", "registration_id", name="uq_feedback_event_reg"),
    )

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    registration_id = db.Column(db.Integer, db.ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False, index=True)
    token = db.Column(db.String(96), unique=True, nullable=False, index=True, default=lambda: secrets.token_urlsafe(32))

    recipient_name = db.Column(db.String(150), nullable=False)
    recipient_email = db.Column(db.String(150), nullable=False, index=True)

    email_status = db.Column(db.String(20), nullable=False, default="Pending", index=True)  # Pending | Sent | Failed
    email_sent_at = db.Column(db.DateTime, nullable=True)
    email_error = db.Column(db.String(400), nullable=True)
    send_attempts = db.Column(db.Integer, nullable=False, default=0)

    submitted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    event = db.relationship("Event")
    registration = db.relationship("Registration")
    response = db.relationship("FeedbackResponse", back_populates="request", uselist=False, cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "registration_id": self.registration_id,
            "token": self.token,
            "feedback_path": f"/feedback/{self.token}",
            "recipient_name": self.recipient_name,
            "recipient_email": self.recipient_email,
            "email_status": self.email_status,
            "email_sent_at": self.email_sent_at.isoformat() if self.email_sent_at else None,
            "email_error": self.email_error or "",
            "send_attempts": int(self.send_attempts or 0),
            "submitted": self.submitted_at is not None,
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
            "overall_rating": round(float(self.response.overall_rating), 2) if self.response else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class FeedbackResponse(db.Model):
    __tablename__ = "feedback_responses"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("feedback_requests.id", ondelete="CASCADE"), unique=True, nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    registration_id = db.Column(db.Integer, db.ForeignKey("registrations.id", ondelete="SET NULL"), nullable=True, index=True)

    student_name = db.Column(db.String(150), nullable=False)
    student_email = db.Column(db.String(150), nullable=False)
    department = db.Column(db.String(120), nullable=False, default="")

    q1_organization = db.Column(db.Integer, nullable=False)
    q2_content_quality = db.Column(db.Integer, nullable=False)
    q3_arrangements = db.Column(db.Integer, nullable=False)
    q4_support = db.Column(db.Integer, nullable=False)
    q5_recommendation = db.Column(db.Integer, nullable=False)

    overall_rating = db.Column(db.Float, nullable=False)
    note = db.Column(db.Text, nullable=True)

    submitted_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    request = db.relationship("FeedbackRequest", back_populates="response")
    event = db.relationship("Event")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "request_id": self.request_id,
            "event_id": self.event_id,
            "event_title": self.event.title if self.event else "",
            "registration_id": self.registration_id,
            "student_name": self.student_name,
            "student_email": self.student_email,
            "department": self.department,
            "q1_organization": self.q1_organization,
            "q2_content_quality": self.q2_content_quality,
            "q3_arrangements": self.q3_arrangements,
            "q4_support": self.q4_support,
            "q5_recommendation": self.q5_recommendation,
            "overall_rating": round(float(self.overall_rating), 2),
            "note": self.note or "",
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
        }
