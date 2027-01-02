from datetime import date
import hashlib
import hmac
import json
from app.extensions import db
from app.models.event import Event
from app.models.registration import Registration
from app.models.user import User


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_user_and_token(client, name, email, password, role="student"):
    user = User(full_name=name, email=email, role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.get_json()
    return user, res.get_json()["token"]


def _create_paid_event_and_reg(admin_user, student_user, fee=150.0):
    ev = Event(
        title="National Coding Hackathon",
        description="Annual college hackathon competition",
        category="Technical",
        event_date=date(2027, 2, 20),
        start_time="09:00",
        end_time="17:00",
        venue="Main Auditorium",
        organizer="CS Department",
        coordinator_name="Prof. Sharma",
        coordinator_contact="9876543210",
        max_capacity=100,
        registration_start_date=date(2026, 1, 1),
        registration_end_date=date(2027, 2, 19),
        registration_fee=fee,
        registration_status="Open",
        event_status="Completed",
        created_by=admin_user.id,
    )
    db.session.add(ev)
    db.session.flush()
    reg = Registration(
        event_id=ev.id,
        user_id=student_user.id,
        student_name=student_user.full_name,
        prn="PRN2027001",
        student_email=student_user.email,
        department="Computer",
        academic_year="TE",
        contact_number="9876500001",
        status="Approved",
        attendance_status="Present",
    )
    db.session.add(reg)
    db.session.commit()
    return ev, reg


def test_feedback_links_email_submit_and_export(app, client, monkeypatch):
    with app.app_context():
        admin, admin_tok = _create_user_and_token(client, "Admin User", "admin@college.edu", "admin1234", "admin")
        student, student_tok = _create_user_and_token(client, "Riya Patil", "riya@college.edu", "student123", "student")
        ev, reg = _create_paid_event_and_reg(admin, student, fee=0.0)

        # 1. Generate links without email credentials
        monkeypatch.delenv("RESEND_API_KEY", raising=False)
        monkeypatch.delenv("EMAIL_ADDRESS", raising=False)
        res = client.post(
            f"/api/feedback/events/{ev.id}/send",
            json={"mode": "attended", "links_only": True},
            headers=_auth_header(admin_tok),
        )
        assert res.status_code == 200
        assert res.get_json()["created"] == 1

        # 2. Sending emails without creds fails honestly
        fail_res = client.post(
            f"/api/feedback/events/{ev.id}/send",
            json={"mode": "attended"},
            headers=_auth_header(admin_tok),
        )
        assert fail_res.status_code == 400

        # 3. Mock email sending succeeds and records Sent
        sent_calls = []
        monkeypatch.setenv("EMAIL_ADDRESS", "events@college.edu")
        monkeypatch.setenv("EMAIL_APP_PASSWORD", "fake-app-password")
        monkeypatch.setattr(
            "app.routes.feedback.send_feedback_invitation",
            lambda **kwargs: sent_calls.append(kwargs),
        )
        send_res = client.post(
            f"/api/feedback/events/{ev.id}/send",
            json={"mode": "attended"},
            headers=_auth_header(admin_tok),
        )
        assert send_res.status_code == 200
        assert send_res.get_json()["sent"] == 1
        assert len(sent_calls) == 1
        assert "/feedback/" in sent_calls[0]["feedback_url"]

        # Fetch token from event feedback endpoint
        detail = client.get(f"/api/feedback/events/{ev.id}", headers=_auth_header(admin_tok)).get_json()
        token = detail["requests"][0]["token"]
        assert detail["stats"]["emails_sent"] == 1
        assert len(detail["questions"]) == 5

        # Student sees pending feedback in /my
        my_fb = client.get("/api/feedback/my", headers=_auth_header(student_tok)).get_json()
        assert len(my_fb["items"]) == 1
        assert my_fb["items"][0]["submitted"] is False

        # Public form works without login
        form_res = client.get(f"/api/feedback/form/{token}")
        assert form_res.status_code == 200
        assert form_res.get_json()["already_submitted"] is False
        assert len(form_res.get_json()["questions"]) == 5

        # Invalid rating rejected
        bad = client.post(f"/api/feedback/form/{token}", json={"q1_organization": 9})
        assert bad.status_code == 400

        # Valid submission with genuine note
        submit = client.post(
            f"/api/feedback/form/{token}",
            json={
                "q1_organization": 5,
                "q2_content_quality": 4,
                "q3_arrangements": 5,
                "q4_support": 5,
                "q5_recommendation": 4,
                "note": "Very well conducted competition! loved the problem statements.",
            },
        )
        assert submit.status_code == 201
        assert submit.get_json()["response"]["overall_rating"] == 4.6

        # Duplicate submission blocked
        dup = client.post(
            f"/api/feedback/form/{token}",
            json={
                "q1_organization": 5,
                "q2_content_quality": 5,
                "q3_arrangements": 5,
                "q4_support": 5,
                "q5_recommendation": 5,
            },
        )
        assert dup.status_code == 409

        # Admin stats and Excel export work
        updated = client.get(f"/api/feedback/events/{ev.id}", headers=_auth_header(admin_tok)).get_json()
        assert updated["stats"]["response_count"] == 1
        assert updated["stats"]["response_rate"] == 100.0
        assert updated["stats"]["overall_average"] == 4.6
        assert "loved the problem statements" in updated["responses"][0]["note"]

        exp = client.get(f"/api/feedback/events/{ev.id}/export", headers=_auth_header(admin_tok))
        assert exp.status_code == 200
        assert len(exp.data) > 500


def test_payments_upi_and_razorpay_verification(app, client, monkeypatch):
    with app.app_context():
        admin, admin_tok = _create_user_and_token(client, "Admin Pay", "adminpay@college.edu", "admin1234", "admin")
        student, student_tok = _create_user_and_token(client, "Amit Joshi", "amit@college.edu", "student123", "student")
        other, other_tok = _create_user_and_token(client, "Other Student", "other@college.edu", "student123", "student")
        ev, reg = _create_paid_event_and_reg(admin, student, fee=250.0)

        # Configure College UPI settings
        s_res = client.put(
            "/api/settings",
            json={
                "payment_settings": {
                    "upi_id": "college@sbi",
                    "upi_payee_name": "College Event Cell",
                    "payment_instructions": "Pay exact fee and enter UTR.",
                }
            },
            headers=_auth_header(admin_tok),
        )
        assert s_res.status_code == 200
        pub_cfg = client.get("/api/payments/config").get_json()
        assert pub_cfg["upi_configured"] is True
        assert pub_cfg["upi_id"] == "college@sbi"

        # Student submits UTR -> status is pending_verification (not fake paid)
        sub = client.post(
            f"/api/payments/events/{ev.id}/submit-upi",
            json={"utr_reference": "UTR436123456789", "payment_note": "Paid via GPay"},
            headers=_auth_header(student_tok),
        )
        assert sub.status_code == 201
        pay_id = sub.get_json()["payment"]["id"]
        assert sub.get_json()["payment"]["status"] == "pending_verification"

        # Other student cannot read receipt
        deny = client.get(f"/api/payments/{pay_id}/receipt", headers=_auth_header(other_tok))
        assert deny.status_code == 403

        # Admin verifies payment -> paid + receipt_no generated
        ver = client.patch(
            f"/api/payments/{pay_id}/verify",
            json={"status": "paid", "admin_remarks": "Verified in bank statement"},
            headers=_auth_header(admin_tok),
        )
        assert ver.status_code == 200
        verified = ver.get_json()["payment"]
        assert verified["status"] == "paid"
        assert verified["receipt_no"].startswith("PAY-")

        # Owner can read receipt
        rcpt = client.get(f"/api/payments/{pay_id}/receipt", headers=_auth_header(student_tok))
        assert rcpt.status_code == 200
        assert rcpt.get_json()["receipt"]["receipt_no"] == verified["receipt_no"]

        # Razorpay create-order + HMAC-SHA256 verification (mocked API call)
        ev2, reg2 = _create_paid_event_and_reg(admin, other, fee=500.0)
        monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_mock123")
        monkeypatch.setenv("RAZORPAY_KEY_SECRET", "mock_secret_xyz")
        monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "mock_wh_secret")
        monkeypatch.setattr(
            "app.routes.payments.create_razorpay_order",
            lambda **kw: {"id": "order_mock_001", "amount": kw["amount_paise"], "currency": "INR"},
        )
        ord_res = client.post(
            f"/api/payments/events/{ev2.id}/create-order",
            headers=_auth_header(other_tok),
        )
        assert ord_res.status_code == 201
        assert ord_res.get_json()["order_id"] == "order_mock_001"
        assert "key_secret" not in ord_res.get_json()

        # Tampered signature rejected
        bad_sig = client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_mock_001",
                "razorpay_payment_id": "pay_mock_001",
                "razorpay_signature": "bad_sig",
            },
            headers=_auth_header(other_tok),
        )
        assert bad_sig.status_code == 400

        # Valid HMAC signature accepted
        good_sig = hmac.new(
            b"mock_secret_xyz",
            b"order_mock_001|pay_mock_001",
            hashlib.sha256,
        ).hexdigest()
        ok_sig = client.post(
            "/api/payments/verify",
            json={
                "razorpay_order_id": "order_mock_001",
                "razorpay_payment_id": "pay_mock_001",
                "razorpay_signature": good_sig,
            },
            headers=_auth_header(other_tok),
        )
        assert ok_sig.status_code == 200
        assert ok_sig.get_json()["payment"]["status"] == "paid"

        # Dashboard & Payments stats reflect real ₹750 collected
        p_list = client.get("/api/payments", headers=_auth_header(admin_tok)).get_json()
        assert p_list["stats"]["total_collected"] == 750.0
        assert p_list["stats"]["paid_count"] == 2

        dash = client.get("/api/dashboard", headers=_auth_header(admin_tok)).get_json()
        assert dash["stats"]["total_collected"] == 750.0

        # Excel export works
        exp = client.get("/api/payments/export", headers=_auth_header(admin_tok))
        assert exp.status_code == 200
        assert len(exp.data) > 500
