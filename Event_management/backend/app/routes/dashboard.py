from datetime import date
from flask import Blueprint, jsonify
from app.extensions import db
from app.models.event import Event
from app.models.registration import Registration
from app.models.user import User
from app.models.feedback import FeedbackResponse
from app.models.payment import Payment
from app.utils.decorators import roles_required

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


@dashboard_bp.get("")
@roles_required("admin", "coordinator")
def get_dashboard():
    total_events = Event.query.count()
    upcoming_events_count = Event.query.filter_by(event_status="Upcoming").count()
    ongoing_events_count = Event.query.filter_by(event_status="Ongoing").count()
    completed_events_count = Event.query.filter_by(event_status="Completed").count()
    open_for_reg_count = Event.query.filter(
        Event.registration_status == "Open",
        Event.event_status.in_(["Upcoming", "Ongoing"]),
    ).count()

    total_registrations = Registration.query.filter(
        Registration.status.in_(["Pending", "Approved"])
    ).count()
    pending_registrations = Registration.query.filter_by(status="Pending").count()
    total_attended = Registration.query.filter_by(
        status="Approved", attendance_status="Present"
    ).count()

    # Count distinct registered students by email + registered student accounts
    registered_student_emails = {
        r[0].lower()
        for r in db.session.query(Registration.student_email).distinct().all()
        if r[0]
    }
    student_user_emails = {
        u[0].lower()
        for u in db.session.query(User.email).filter_by(role="student").all()
        if u[0]
    }
    total_students = len(registered_student_emails | student_user_emails)

    recent_events = [
        ev.to_dict(include_stats=True)
        for ev in Event.query.order_by(Event.created_at.desc(), Event.id.desc()).limit(5).all()
    ]

    upcoming_events = [
        ev.to_dict(include_stats=True)
        for ev in Event.query.filter(
            Event.event_status.in_(["Upcoming", "Ongoing"]),
            Event.event_date >= date.today(),
        )
        .order_by(Event.event_date.asc(), Event.id.asc())
        .limit(5)
        .all()
    ]

    recent_registrations = [
        reg.to_dict(include_event=True)
        for reg in Registration.query.order_by(Registration.registered_at.desc(), Registration.id.desc())
        .limit(8)
        .all()
    ]

    fb_all = FeedbackResponse.query.all()
    feedback_responses = len(fb_all)
    avg_feedback_rating = (
        round(sum(f.overall_rating for f in fb_all) / feedback_responses, 2)
        if feedback_responses > 0
        else 0.0
    )
    paid_rows = Payment.query.filter_by(status="paid").all()
    total_collected = round(sum(float(p.amount or 0) for p in paid_rows), 2)
    pending_payments = Payment.query.filter_by(status="pending_verification").count()

    return jsonify(
        {
            "stats": {
                "total_events": total_events,
                "upcoming_events": upcoming_events_count,
                "ongoing_events": ongoing_events_count,
                "completed_events": completed_events_count,
                "total_registrations": total_registrations,
                "pending_registrations": pending_registrations,
                "total_attended": total_attended,
                "total_students": total_students,
                "open_for_registration": open_for_reg_count,
                "feedback_responses": feedback_responses,
                "avg_feedback_rating": avg_feedback_rating,
                "total_collected": total_collected,
                "pending_payments": pending_payments,
            },
            "recent_events": recent_events,
            "upcoming_events": upcoming_events,
            "recent_registrations": recent_registrations,
        }
    )
