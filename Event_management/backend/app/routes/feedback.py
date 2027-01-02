from datetime import datetime, timezone
import re
from flask import Blueprint, request, jsonify, g, send_file, current_app
from app.extensions import db
from app.models.event import Event
from app.models.registration import Registration
from app.models.settings import AppSetting
from app.models.feedback import FeedbackRequest, FeedbackResponse, FEEDBACK_QUESTIONS, RATING_KEYS
from app.services.email_service import get_email_status, send_feedback_invitation
from app.services.excel_service import build_feedback_excel
from app.utils.decorators import roles_required, token_required

feedback_bp = Blueprint("feedback", __name__, url_prefix="/api/feedback")


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (text or "event").strip())
    return cleaned.strip("_")[:60] or "event"


def _resolve_public_base_url() -> str:
    configured = (current_app.config.get("PUBLIC_APP_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    # Fallback to request origin when PUBLIC_APP_URL is not explicitly set
    proto = request.headers.get("X-Forwarded-Proto", request.scheme).split(",")[0].strip()
    host = request.headers.get("X-Forwarded-Host", request.host).split(",")[0].strip()
    return f"{proto}://{host}".rstrip("/")


def _eligible_registrations(event: Event, mode: str = "attended") -> list:
    if mode == "all":
        return (
            event.registrations.filter(Registration.status.in_(["Pending", "Approved"]))
            .order_by(Registration.student_name.asc())
            .all()
        )
    if mode == "approved":
        return (
            event.registrations.filter_by(status="Approved")
            .order_by(Registration.student_name.asc())
            .all()
        )
    # Default: attended participants
    return (
        event.registrations.filter_by(status="Approved", attendance_status="Present")
        .order_by(Registration.student_name.asc())
        .all()
    )


def _compute_feedback_stats(responses: list[FeedbackResponse], requests_list: list[FeedbackRequest]) -> dict:
    total_invited = len(requests_list)
    emails_sent = sum(1 for r in requests_list if r.email_status == "Sent")
    emails_failed = sum(1 for r in requests_list if r.email_status == "Failed")
    emails_pending = sum(1 for r in requests_list if r.email_status == "Pending")
    response_count = len(responses)
    response_rate = round((response_count / total_invited) * 100, 1) if total_invited > 0 else 0.0

    question_stats = []
    for q in FEEDBACK_QUESTIONS:
        key = q["key"]
        vals = [getattr(resp, key) for resp in responses]
        avg = round(sum(vals) / len(vals), 2) if vals else 0.0
        dist = {str(score): sum(1 for v in vals if v == score) for score in range(1, 6)}
        question_stats.append({
            **q,
            "average": avg,
            "count": len(vals),
            "distribution": dist,
        })

    overall_avg = (
        round(sum(r.overall_rating for r in responses) / response_count, 2)
        if response_count > 0
        else 0.0
    )

    return {
        "total_invited": total_invited,
        "emails_sent": emails_sent,
        "emails_failed": emails_failed,
        "emails_pending": emails_pending,
        "response_count": response_count,
        "response_rate": response_rate,
        "overall_average": overall_avg,
        "question_stats": question_stats,
    }


@feedback_bp.get("/questions")
def get_questions():
    return jsonify({"questions": FEEDBACK_QUESTIONS})


@feedback_bp.get("/form/<string:token>")
def get_feedback_form(token: str):
    fb_req = FeedbackRequest.query.filter_by(token=(token or "").strip()).first()
    if not fb_req or not fb_req.event:
        return jsonify({"error": "This feedback link is invalid or no longer active."}), 404

    event = fb_req.event
    institution_name = AppSetting.get_value(
        "institution_name",
        current_app.config.get("INSTITUTION_NAME", "College Event Portal"),
    )
    return jsonify({
        "event": {
            "id": event.id,
            "title": event.title,
            "category": event.category,
            "event_date": event.event_date.isoformat() if event.event_date else None,
            "venue": event.venue,
            "organizer": event.organizer,
            "institution_name": institution_name,
        },
        "participant": {
            "name": fb_req.recipient_name,
            "email": fb_req.recipient_email,
        },
        "questions": FEEDBACK_QUESTIONS,
        "already_submitted": fb_req.submitted_at is not None,
        "submitted_at": fb_req.submitted_at.isoformat() if fb_req.submitted_at else None,
    })


@feedback_bp.post("/form/<string:token>")
def submit_feedback_form(token: str):
    fb_req = FeedbackRequest.query.filter_by(token=(token or "").strip()).first()
    if not fb_req or not fb_req.event:
        return jsonify({"error": "This feedback link is invalid or no longer active."}), 404

    if fb_req.submitted_at is not None or fb_req.response is not None:
        return jsonify({"error": "Feedback has already been submitted using this link. Thank you!"}), 409

    data = request.get_json(silent=True) or {}
    ratings = {}
    errors = {}
    for q in FEEDBACK_QUESTIONS:
        key = q["key"]
        raw = data.get(key)
        try:
            val = int(raw)
        except (TypeError, ValueError):
            errors[key] = f"Please rate question {q['number']} from 1 to 5."
            continue
        if val < 1 or val > 5:
            errors[key] = f"Rating for question {q['number']} must be between 1 and 5."
            continue
        ratings[key] = val

    if errors:
        return jsonify({"error": "Please answer all 5 rating questions.", "fields": errors}), 400

    note = str(data.get("note") or "").strip()[:2000]
    overall = round(sum(ratings[k] for k in RATING_KEYS) / len(RATING_KEYS), 2)
    now = datetime.now(timezone.utc)

    reg = fb_req.registration
    resp = FeedbackResponse(
        request_id=fb_req.id,
        event_id=fb_req.event_id,
        registration_id=fb_req.registration_id,
        student_name=fb_req.recipient_name,
        student_email=fb_req.recipient_email,
        department=reg.department if reg else "",
        **ratings,
        overall_rating=overall,
        note=note or None,
        submitted_at=now,
    )
    fb_req.submitted_at = now
    db.session.add(resp)
    db.session.commit()

    return jsonify({
        "message": "Thank you! Your genuine feedback has been recorded.",
        "response": resp.to_dict(),
    }), 201


@feedback_bp.get("/my")
@token_required
def my_feedback_items():
    user_email = g.current_user.email.lower()
    regs = Registration.query.filter(
        db.or_(
            Registration.user_id == g.current_user.id,
            db.func.lower(Registration.student_email) == user_email,
        )
    ).all()
    reg_ids = [r.id for r in regs]
    if not reg_ids:
        return jsonify({"items": []})

    reqs = FeedbackRequest.query.filter(FeedbackRequest.registration_id.in_(reg_ids)).order_by(
        FeedbackRequest.created_at.desc()
    ).all()
    return jsonify({
        "items": [
            {
                **req.to_dict(),
                "event_title": req.event.title if req.event else "",
                "event_date": req.event.event_date.isoformat() if req.event and req.event.event_date else None,
            }
            for req in reqs
        ]
    })


@feedback_bp.get("/overview")
@roles_required("admin", "coordinator")
def feedback_overview():
    all_requests = FeedbackRequest.query.all()
    all_responses = FeedbackResponse.query.all()
    stats = _compute_feedback_stats(all_responses, all_requests)
    return jsonify({
        "stats": stats,
        "email": get_email_status(),
        "questions": FEEDBACK_QUESTIONS,
    })


@feedback_bp.get("/events/<int:event_id>")
@roles_required("admin", "coordinator")
def get_event_feedback(event_id: int):
    event = db.session.get(Event, event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    mode = (request.args.get("mode") or "attended").strip().lower()
    if mode not in {"attended", "approved", "all"}:
        mode = "attended"

    reqs = FeedbackRequest.query.filter_by(event_id=event.id).order_by(FeedbackRequest.created_at.desc()).all()
    resps = FeedbackResponse.query.filter_by(event_id=event.id).order_by(FeedbackResponse.submitted_at.desc()).all()
    req_by_reg = {r.registration_id: r for r in reqs}

    eligible = _eligible_registrations(event, mode=mode)
    participants = []
    for reg in eligible:
        existing_req = req_by_reg.get(reg.id)
        participants.append({
            "registration_id": reg.id,
            "student_name": reg.student_name,
            "student_email": reg.student_email,
            "prn": reg.prn,
            "department": reg.department,
            "status": reg.status,
            "attendance_status": reg.attendance_status,
            "feedback_request": existing_req.to_dict() if existing_req else None,
        })

    base_url = _resolve_public_base_url()
    requests_payload = [
        {**r.to_dict(), "feedback_url": f"{base_url}/feedback/{r.token}"}
        for r in reqs
    ]

    return jsonify({
        "event": event.to_dict(include_stats=True),
        "mode": mode,
        "email": get_email_status(),
        "questions": FEEDBACK_QUESTIONS,
        "stats": _compute_feedback_stats(resps, reqs),
        "participants": participants,
        "requests": requests_payload,
        "responses": [r.to_dict() for r in resps],
        "public_base_url": base_url,
    })


@feedback_bp.post("/events/<int:event_id>/send")
@roles_required("admin", "coordinator")
def send_event_feedback(event_id: int):
    event = db.session.get(Event, event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    data = request.get_json(silent=True) or {}
    mode = str(data.get("mode") or "attended").strip().lower()
    if mode not in {"attended", "approved", "all"}:
        mode = "attended"

    reg_ids = data.get("registration_ids")
    resend = bool(data.get("resend", False))
    create_links_only = bool(data.get("links_only", False))
    subject = str(data.get("subject") or "").strip()[:200] or None
    custom_message = str(data.get("message") or "").strip()[:2000] or None

    if isinstance(reg_ids, list) and reg_ids:
        clean_ids = []
        for x in reg_ids:
            try:
                clean_ids.append(int(x))
            except (TypeError, ValueError):
                continue
        targets = Registration.query.filter(
            Registration.event_id == event.id,
            Registration.id.in_(clean_ids),
        ).all()
    else:
        targets = _eligible_registrations(event, mode=mode)

    if not targets:
        return jsonify({"error": "No eligible participants found for feedback."}), 400

    email_status = get_email_status()
    if not create_links_only and not email_status["configured"]:
        return jsonify({
            "error": (
                "Email credentials are not configured yet. Configure RESEND_API_KEY + RESEND_FROM_EMAIL "
                "or EMAIL_ADDRESS + EMAIL_APP_PASSWORD in environment variables — or use 'Generate Links Only' "
                "to copy and share feedback links manually."
            )
        }), 400

    institution_name = AppSetting.get_value(
        "institution_name",
        current_app.config.get("INSTITUTION_NAME", "College Event Portal"),
    )
    base_url = _resolve_public_base_url()

    sent_count = 0
    failed_count = 0
    skipped_count = 0
    created_count = 0
    errors_sample = []

    for reg in targets:
        fb_req = FeedbackRequest.query.filter_by(
            event_id=event.id,
            registration_id=reg.id,
        ).first()
        if not fb_req:
            fb_req = FeedbackRequest(
                event_id=event.id,
                registration_id=reg.id,
                recipient_name=reg.student_name,
                recipient_email=reg.student_email,
                email_status="Pending",
            )
            db.session.add(fb_req)
            db.session.flush()
            created_count += 1
        else:
            fb_req.recipient_name = reg.student_name
            fb_req.recipient_email = reg.student_email

        if create_links_only:
            continue

        # Never spam participants who already submitted feedback
        if fb_req.submitted_at is not None:
            skipped_count += 1
            continue

        if fb_req.email_status == "Sent" and not resend:
            skipped_count += 1
            continue

        feedback_url = f"{base_url}/feedback/{fb_req.token}"
        fb_req.send_attempts = int(fb_req.send_attempts or 0) + 1
        try:
            send_feedback_invitation(
                recipient_email=reg.student_email,
                recipient_name=reg.student_name,
                event_title=event.title,
                institution_name=institution_name,
                feedback_url=feedback_url,
                subject=subject,
                custom_message=custom_message,
            )
            fb_req.email_status = "Sent"
            fb_req.email_sent_at = datetime.now(timezone.utc)
            fb_req.email_error = None
            sent_count += 1
        except Exception as exc:
            fb_req.email_status = "Failed"
            fb_req.email_error = str(exc)[:390]
            failed_count += 1
            if len(errors_sample) < 3:
                errors_sample.append(f"{reg.student_email}: {exc}")

    db.session.commit()

    if create_links_only:
        return jsonify({
            "message": f"Feedback links ready for {len(targets)} participant(s) ({created_count} newly created).",
            "created": created_count,
            "total": len(targets),
        })

    msg = f"Feedback emails processed — Sent: {sent_count}, Failed: {failed_count}, Skipped: {skipped_count}."
    return jsonify({
        "message": msg,
        "sent": sent_count,
        "failed": failed_count,
        "skipped": skipped_count,
        "errors": errors_sample,
    }), (200 if sent_count > 0 or failed_count == 0 else 502)


@feedback_bp.post("/requests/<int:req_id>/resend")
@roles_required("admin", "coordinator")
def resend_feedback_request(req_id: int):
    fb_req = db.session.get(FeedbackRequest, req_id)
    if not fb_req or not fb_req.event:
        return jsonify({"error": "Feedback invitation not found."}), 404

    if fb_req.submitted_at is not None:
        return jsonify({"error": "Participant has already submitted feedback."}), 400

    email_status = get_email_status()
    if not email_status["configured"]:
        return jsonify({
            "error": "Email service is not configured. Set RESEND_API_KEY + RESEND_FROM_EMAIL or SMTP credentials."
        }), 400

    institution_name = AppSetting.get_value(
        "institution_name",
        current_app.config.get("INSTITUTION_NAME", "College Event Portal"),
    )
    base_url = _resolve_public_base_url()
    feedback_url = f"{base_url}/feedback/{fb_req.token}"

    fb_req.send_attempts = int(fb_req.send_attempts or 0) + 1
    try:
        send_feedback_invitation(
            recipient_email=fb_req.recipient_email,
            recipient_name=fb_req.recipient_name,
            event_title=fb_req.event.title,
            institution_name=institution_name,
            feedback_url=feedback_url,
        )
        fb_req.email_status = "Sent"
        fb_req.email_sent_at = datetime.now(timezone.utc)
        fb_req.email_error = None
        db.session.commit()
        return jsonify({"message": f"Feedback email sent to {fb_req.recipient_email}.", "request": fb_req.to_dict()})
    except Exception as exc:
        fb_req.email_status = "Failed"
        fb_req.email_error = str(exc)[:390]
        db.session.commit()
        return jsonify({"error": f"Failed to send email: {exc}"}), 502


@feedback_bp.get("/events/<int:event_id>/export")
@roles_required("admin", "coordinator")
def export_event_feedback(event_id: int):
    event = db.session.get(Event, event_id)
    if not event:
        return jsonify({"error": "Event not found."}), 404

    reqs = FeedbackRequest.query.filter_by(event_id=event.id).all()
    resps = FeedbackResponse.query.filter_by(event_id=event.id).order_by(FeedbackResponse.submitted_at.desc()).all()
    stats = _compute_feedback_stats(resps, reqs)
    stream = build_feedback_excel(event, stats, resps)
    filename = f"feedback_report_{_safe_filename(event.title)}.xlsx"
    return send_file(
        stream,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
