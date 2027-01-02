from datetime import datetime, timezone
import json
import re
from flask import Blueprint, request, jsonify, g, send_file, current_app
from app.extensions import db
from app.models.event import Event
from app.models.registration import Registration
from app.models.payment import Payment, VALID_PAYMENT_STATUSES, VALID_PAYMENT_PROVIDERS
from app.models.settings import AppSetting
from app.services.payment_service import (
    create_razorpay_order,
    get_public_payment_config,
    get_razorpay_credentials,
    is_razorpay_configured,
    verify_razorpay_signature,
    verify_webhook_signature,
)
from app.services.excel_service import build_payments_excel
from app.utils.decorators import roles_required, token_required

payments_bp = Blueprint("payments", __name__, url_prefix="/api/payments")

_UTR_REGEX = re.compile(r"^[A-Za-z0-9._/\-]{6,64}$")


def _find_student_registration(event_id: int, user) -> Registration | None:
    return (
        Registration.query.filter(
            Registration.event_id == event_id,
            Registration.status.in_(["Pending", "Approved"]),
            db.or_(
                Registration.user_id == user.id,
                db.func.lower(Registration.student_email) == user.email.lower(),
            ),
        )
        .order_by(Registration.id.desc())
        .first()
    )


def _compute_payment_stats(payments: list[Payment]) -> dict:
    paid = [p for p in payments if p.status == "paid"]
    pending_verification = [p for p in payments if p.status == "pending_verification"]
    pending = [p for p in payments if p.status == "pending"]
    failed = [p for p in payments if p.status in ("failed", "rejected")]
    refunded = [p for p in payments if p.status == "refunded"]
    return {
        "total_transactions": len(payments),
        "total_collected": round(sum(float(p.amount or 0) for p in paid), 2),
        "paid_count": len(paid),
        "pending_verification_count": len(pending_verification),
        "pending_count": len(pending),
        "failed_count": len(failed),
        "refunded_count": len(refunded),
        "refunded_amount": round(sum(float(p.amount or 0) for p in refunded), 2),
    }


@payments_bp.get("/config")
def payment_config():
    return jsonify(get_public_payment_config())


@payments_bp.post("/events/<int:event_id>/create-order")
@token_required
def create_payment_order(event_id: int):
    event = db.session.get(Event, event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    fee = round(float(event.registration_fee or 0.0), 2)
    if fee <= 0:
        return jsonify({"error": "This is a free event. No payment is required."}), 400

    reg = _find_student_registration(event.id, g.current_user)
    if not reg:
        return jsonify({"error": "Please register for this event before initiating payment."}), 400

    existing_paid = Payment.query.filter_by(registration_id=reg.id, status="paid").first()
    if existing_paid:
        return jsonify({
            "error": "Payment has already been completed for this registration.",
            "payment": existing_paid.to_dict(include_event=True),
        }), 409

    if not is_razorpay_configured():
        return jsonify({
            "error": (
                "Online Razorpay checkout is not configured yet. Please use College UPI / Manual payment "
                "or ask the administrator to add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in Coolify."
            )
        }), 503

    amount_paise = int(round(fee * 100))
    payment = Payment(
        event_id=event.id,
        registration_id=reg.id,
        user_id=g.current_user.id,
        student_name=reg.student_name,
        student_email=reg.student_email,
        prn=reg.prn,
        amount=fee,
        currency="INR",
        amount_paise=amount_paise,
        provider="razorpay",
        status="pending",
    )
    db.session.add(payment)
    db.session.flush()

    receipt_ref = f"EV{event.id}-R{reg.id}-P{payment.id}"
    try:
        order = create_razorpay_order(
            amount_paise=amount_paise,
            receipt=receipt_ref,
            notes={
                "event_id": str(event.id),
                "event_title": event.title,
                "registration_id": str(reg.id),
                "student_email": reg.student_email,
                "prn": reg.prn,
            },
        )
    except Exception as exc:
        db.session.rollback()
        return jsonify({"error": str(exc)}), 502

    payment.razorpay_order_id = order.get("id")
    db.session.commit()

    key_id, _, _ = get_razorpay_credentials()
    institution_name = AppSetting.get_value(
        "institution_name",
        current_app.config.get("INSTITUTION_NAME", "College Event Portal"),
    )
    return jsonify({
        "key_id": key_id,
        "order_id": payment.razorpay_order_id,
        "amount_paise": amount_paise,
        "amount": fee,
        "currency": "INR",
        "payment_id": payment.id,
        "institution_name": institution_name,
        "event_title": event.title,
        "prefill": {
            "name": reg.student_name,
            "email": reg.student_email,
            "contact": reg.contact_number,
        },
    }), 201


@payments_bp.post("/verify")
@token_required
def verify_payment():
    data = request.get_json(silent=True) or {}
    order_id = str(data.get("razorpay_order_id") or "").strip()
    payment_id = str(data.get("razorpay_payment_id") or "").strip()
    signature = str(data.get("razorpay_signature") or "").strip()

    if not order_id or not payment_id or not signature:
        return jsonify({"error": "Missing Razorpay payment verification parameters."}), 400

    payment = Payment.query.filter_by(razorpay_order_id=order_id).first()
    if not payment:
        return jsonify({"error": "Payment order not found."}), 404

    is_owner = (
        payment.user_id == g.current_user.id
        or payment.student_email.lower() == g.current_user.email.lower()
    )
    if not is_owner and g.current_user.role not in ("admin", "coordinator"):
        return jsonify({"error": "You are not authorized to verify this payment."}), 403

    if payment.status == "paid":
        return jsonify({"payment": payment.to_dict(include_event=True), "message": "Payment already verified."})

    if not verify_razorpay_signature(order_id, payment_id, signature):
        payment.status = "failed"
        payment.admin_remarks = "Razorpay signature verification failed."
        db.session.commit()
        return jsonify({"error": "Payment signature verification failed. Please contact the organizer."}), 400

    now = datetime.now(timezone.utc)
    payment.razorpay_payment_id = payment_id
    payment.razorpay_signature = signature
    payment.status = "paid"
    payment.paid_at = now
    payment.verified_at = now
    payment.ensure_receipt_no()
    db.session.commit()

    return jsonify({
        "payment": payment.to_dict(include_event=True),
        "message": f"Payment verified successfully! Receipt: {payment.receipt_no}",
    })


@payments_bp.post("/webhook")
def razorpay_webhook():
    raw_body = request.get_data(cache=False) or b""
    signature = request.headers.get("X-Razorpay-Signature", "").strip()
    if not verify_webhook_signature(raw_body, signature):
        return jsonify({"error": "Invalid webhook signature."}), 400

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return jsonify({"error": "Invalid JSON payload."}), 400

    event_name = payload.get("event")
    entity = (((payload.get("payload") or {}).get("payment") or {}).get("entity")) or {}
    order_id = str(entity.get("order_id") or "").strip()
    rp_payment_id = str(entity.get("id") or "").strip()
    if not order_id:
        return jsonify({"status": "ignored"})

    payment = Payment.query.filter_by(razorpay_order_id=order_id).first()
    if not payment:
        return jsonify({"status": "order_not_found"})

    if event_name == "payment.captured" and payment.status != "paid":
        now = datetime.now(timezone.utc)
        payment.status = "paid"
        payment.razorpay_payment_id = rp_payment_id or payment.razorpay_payment_id
        payment.paid_at = now
        payment.verified_at = now
        payment.ensure_receipt_no()
        db.session.commit()
    elif event_name == "payment.failed" and payment.status == "pending":
        payment.status = "failed"
        payment.razorpay_payment_id = rp_payment_id or payment.razorpay_payment_id
        payment.admin_remarks = str(entity.get("error_description") or "Payment failed")[:300]
        db.session.commit()

    return jsonify({"status": "ok"})


@payments_bp.post("/events/<int:event_id>/submit-upi")
@token_required
def submit_upi_payment(event_id: int):
    event = db.session.get(Event, event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    fee = round(float(event.registration_fee or 0.0), 2)
    if fee <= 0:
        return jsonify({"error": "This is a free event. No payment is required."}), 400

    reg = _find_student_registration(event.id, g.current_user)
    if not reg:
        return jsonify({"error": "Please register for this event before submitting payment details."}), 400

    existing_paid = Payment.query.filter_by(registration_id=reg.id, status="paid").first()
    if existing_paid:
        return jsonify({"error": "Payment is already verified as Paid for this registration."}), 409

    data = request.get_json(silent=True) or {}
    utr = str(data.get("utr_reference") or "").strip().upper()
    note = str(data.get("payment_note") or "").strip()[:300] or None

    if not _UTR_REGEX.fullmatch(utr):
        return jsonify({
            "error": "Please enter a valid UTR / Transaction Reference ID (6–64 alphanumeric characters)."
        }), 400

    duplicate_utr = Payment.query.filter(
        Payment.utr_reference == utr,
        Payment.registration_id != reg.id,
        Payment.status.in_(["pending_verification", "paid"]),
    ).first()
    if duplicate_utr:
        return jsonify({"error": "This UTR / Transaction Reference ID has already been submitted."}), 409

    existing_pending = Payment.query.filter_by(
        registration_id=reg.id,
        provider="upi_manual",
        status="pending_verification",
    ).first()
    if existing_pending:
        existing_pending.utr_reference = utr
        existing_pending.payment_note = note
        existing_pending.amount = fee
        existing_pending.amount_paise = int(round(fee * 100))
        payment = existing_pending
    else:
        payment = Payment(
            event_id=event.id,
            registration_id=reg.id,
            user_id=g.current_user.id,
            student_name=reg.student_name,
            student_email=reg.student_email,
            prn=reg.prn,
            amount=fee,
            currency="INR",
            amount_paise=int(round(fee * 100)),
            provider="upi_manual",
            status="pending_verification",
            utr_reference=utr,
            payment_note=note,
        )
        db.session.add(payment)

    db.session.commit()
    return jsonify({
        "payment": payment.to_dict(include_event=True),
        "message": "Transaction reference submitted! An organizer will verify your payment shortly.",
    }), 201


@payments_bp.get("/my")
@token_required
def my_payments():
    user_email = g.current_user.email.lower()
    payments = (
        Payment.query.filter(
            db.or_(
                Payment.user_id == g.current_user.id,
                db.func.lower(Payment.student_email) == user_email,
            )
        )
        .order_by(Payment.created_at.desc())
        .all()
    )
    return jsonify({"payments": [p.to_dict(include_event=True) for p in payments]})


@payments_bp.get("")
@roles_required("admin", "coordinator")
def list_payments():
    query = Payment.query.join(Event)

    event_id = request.args.get("event_id")
    if event_id:
        try:
            query = query.filter(Payment.event_id == int(event_id))
        except ValueError:
            pass

    status = (request.args.get("status") or "").strip().lower()
    if status in VALID_PAYMENT_STATUSES:
        query = query.filter(Payment.status == status)

    provider = (request.args.get("provider") or "").strip().lower()
    if provider in VALID_PAYMENT_PROVIDERS:
        query = query.filter(Payment.provider == provider)

    search = (request.args.get("search") or "").strip()
    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(
                Payment.student_name.ilike(like),
                Payment.student_email.ilike(like),
                Payment.prn.ilike(like),
                Payment.receipt_no.ilike(like),
                Payment.utr_reference.ilike(like),
                Payment.razorpay_payment_id.ilike(like),
                Payment.razorpay_order_id.ilike(like),
                Event.title.ilike(like),
            )
        )

    rows = query.order_by(Payment.created_at.desc(), Payment.id.desc()).all()
    all_payments = Payment.query.all()
    return jsonify({
        "payments": [p.to_dict(include_event=True) for p in rows],
        "total": len(rows),
        "stats": _compute_payment_stats(all_payments),
        "config": get_public_payment_config(),
    })


@payments_bp.patch("/<int:payment_id>/verify")
@roles_required("admin", "coordinator")
def staff_update_payment(payment_id: int):
    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"error": "Payment record not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status") or "").strip().lower()
    if new_status not in {"paid", "rejected", "refunded", "failed"}:
        return jsonify({"error": "Status must be paid, rejected, refunded, or failed."}), 400

    remarks = str(data.get("admin_remarks") or "").strip()[:300] or None
    now = datetime.now(timezone.utc)
    payment.status = new_status
    payment.admin_remarks = remarks
    payment.verified_by = g.current_user.id
    payment.verified_at = now
    if new_status == "paid":
        payment.paid_at = payment.paid_at or now
        payment.ensure_receipt_no()

    db.session.commit()
    return jsonify({
        "payment": payment.to_dict(include_event=True),
        "message": f"Payment marked as {new_status.replace('_', ' ').title()}.",
    })


@payments_bp.get("/<int:payment_id>/receipt")
@token_required
def get_payment_receipt(payment_id: int):
    payment = db.session.get(Payment, payment_id)
    if not payment:
        return jsonify({"error": "Payment record not found."}), 404

    is_owner = (
        payment.user_id == g.current_user.id
        or payment.student_email.lower() == g.current_user.email.lower()
    )
    if not is_owner and g.current_user.role not in ("admin", "coordinator"):
        return jsonify({"error": "You do not have permission to view this receipt."}), 403

    institution_name = AppSetting.get_value(
        "institution_name",
        current_app.config.get("INSTITUTION_NAME", "College Event Portal"),
    )
    return jsonify({
        "receipt": {
            **payment.to_dict(include_event=True),
            "institution_name": institution_name,
        }
    })


@payments_bp.get("/export")
@roles_required("admin", "coordinator")
def export_payments():
    query = Payment.query.join(Event)
    event_id = request.args.get("event_id")
    if event_id:
        try:
            query = query.filter(Payment.event_id == int(event_id))
        except ValueError:
            pass
    status = (request.args.get("status") or "").strip().lower()
    if status in VALID_PAYMENT_STATUSES:
        query = query.filter(Payment.status == status)

    payments = query.order_by(Payment.created_at.desc()).all()
    stream = build_payments_excel(payments)
    return send_file(
        stream,
        as_attachment=True,
        download_name="event_payments_report.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
