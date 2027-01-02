from datetime import datetime, timezone
from app.extensions import db

VALID_PAYMENT_STATUSES = {
    "pending",
    "pending_verification",
    "paid",
    "failed",
    "rejected",
    "refunded",
}

VALID_PAYMENT_PROVIDERS = {"razorpay", "upi_manual"}


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.String(64), unique=True, nullable=True, index=True)

    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    registration_id = db.Column(db.Integer, db.ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    student_name = db.Column(db.String(150), nullable=False)
    student_email = db.Column(db.String(150), nullable=False, index=True)
    prn = db.Column(db.String(60), nullable=False)

    amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(10), nullable=False, default="INR")
    amount_paise = db.Column(db.Integer, nullable=False)

    provider = db.Column(db.String(30), nullable=False, default="upi_manual", index=True)  # razorpay | upi_manual
    status = db.Column(db.String(30), nullable=False, default="pending", index=True)

    razorpay_order_id = db.Column(db.String(100), nullable=True, index=True)
    razorpay_payment_id = db.Column(db.String(100), nullable=True, index=True)
    razorpay_signature = db.Column(db.String(255), nullable=True)

    utr_reference = db.Column(db.String(100), nullable=True, index=True)
    payment_note = db.Column(db.String(300), nullable=True)

    verified_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = db.Column(db.DateTime, nullable=True)
    admin_remarks = db.Column(db.String(300), nullable=True)

    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    event = db.relationship("Event")
    registration = db.relationship("Registration")
    verifier = db.relationship("User", foreign_keys=[verified_by])

    def ensure_receipt_no(self) -> str:
        if not self.receipt_no:
            year = (self.paid_at or datetime.now(timezone.utc)).year
            self.receipt_no = f"PAY-{year}-{self.id:05d}"
        return self.receipt_no

    def to_dict(self, include_event: bool = False) -> dict:
        data = {
            "id": self.id,
            "receipt_no": self.receipt_no or "",
            "event_id": self.event_id,
            "registration_id": self.registration_id,
            "user_id": self.user_id,
            "student_name": self.student_name,
            "student_email": self.student_email,
            "prn": self.prn,
            "amount": round(float(self.amount or 0.0), 2),
            "currency": self.currency,
            "amount_paise": int(self.amount_paise or 0),
            "provider": self.provider,
            "provider_label": "Razorpay Online" if self.provider == "razorpay" else "College UPI / Manual",
            "status": self.status,
            "razorpay_order_id": self.razorpay_order_id or "",
            "razorpay_payment_id": self.razorpay_payment_id or "",
            "utr_reference": self.utr_reference or "",
            "payment_note": self.payment_note or "",
            "verified_by_name": self.verifier.full_name if self.verifier else ("Razorpay Auto-Verify" if self.provider == "razorpay" and self.status == "paid" else ""),
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "admin_remarks": self.admin_remarks or "",
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_event and self.event:
            data["event"] = {
                "id": self.event.id,
                "title": self.event.title,
                "category": self.event.category,
                "event_date": self.event.event_date.isoformat() if self.event.event_date else None,
                "organizer": self.event.organizer,
                "venue": self.event.venue,
                "registration_fee": round(float(self.event.registration_fee or 0.0), 2),
            }
        return data
