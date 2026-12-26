"""Tests for Centralized College ERP JWT authentication, RBAC, student isolation,
and idempotent Event Manager -> Certificate Automation sync.
"""

import base64
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import app as app_module
import email_distribution
import event_manager_bridge


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_jwt(secret: str, user_id: str, role: str, email: str, exp_offset: int = 3600, alg: str = "HS256") -> str:
    header = _b64u(json.dumps({"alg": alg, "typ": "JWT"}).encode("utf-8"))
    payload = _b64u(json.dumps({
        "sub": str(user_id),
        "role": role,
        "email": email,
        "iat": int(time.time()),
        "exp": int(time.time()) + exp_offset,
    }).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    if alg == "HS256":
        sig = _b64u(hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    else:
        sig = _b64u(b"none")
    return f"{header}.{payload}.{sig}"


class TestErpAuthAndSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_distribution.sqlite3"
        self.gen_dir = Path(self.tmp.name) / "generated"
        self.gen_dir.mkdir(parents=True, exist_ok=True)
        self.secret = "test-shared-jwt-secret-for-unit-tests-only"

        email_distribution.initialize_database(self.db_path)

        self.orig_auth = app_module.app.config.get("AUTH_REQUIRED")
        self.orig_secret = app_module.app.config.get("JWT_SECRET_KEY")
        self.orig_db = app_module.DISTRIBUTION_DB_PATH
        self.orig_gen = app_module.GENERATED_CERTIFICATE_DIRECTORY

        app_module.app.config["AUTH_REQUIRED"] = True
        app_module.app.config["JWT_SECRET_KEY"] = self.secret
        app_module.DISTRIBUTION_DB_PATH = self.db_path
        app_module.GENERATED_CERTIFICATE_DIRECTORY = self.gen_dir

        self.client = app_module.app.test_client()

    def tearDown(self):
        app_module.app.config["AUTH_REQUIRED"] = self.orig_auth
        app_module.app.config["JWT_SECRET_KEY"] = self.orig_secret
        app_module.DISTRIBUTION_DB_PATH = self.orig_db
        app_module.GENERATED_CERTIFICATE_DIRECTORY = self.orig_gen
        self.tmp.cleanup()

    def test_public_health_accessible_without_auth(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)

    def test_protected_endpoints_reject_missing_invalid_expired_and_alg_none(self):
        for endpoint in ("/api/students", "/api/student-lists", "/api/stats", "/api/my-certificates"):
            self.assertEqual(self.client.get(endpoint).status_code, 401, endpoint)

        bad_sig = _make_jwt("wrong-secret", "1", "admin", "admin@college.edu")
        self.assertEqual(
            self.client.get("/api/stats", headers={"Authorization": f"Bearer {bad_sig}"}).status_code,
            401,
        )

        expired = _make_jwt(self.secret, "1", "admin", "admin@college.edu", exp_offset=-60)
        self.assertEqual(
            self.client.get("/api/stats", headers={"Authorization": f"Bearer {expired}"}).status_code,
            401,
        )

        alg_none = _make_jwt(self.secret, "1", "admin", "admin@college.edu", alg="none")
        self.assertEqual(
            self.client.get("/api/stats", headers={"Authorization": f"Bearer {alg_none}"}).status_code,
            401,
        )

    def test_cookie_and_bearer_auth_both_work(self):
        admin_tok = _make_jwt(self.secret, "1", "admin", "admin@college.edu")
        r_bearer = self.client.get("/api/stats", headers={"Authorization": f"Bearer {admin_tok}"})
        self.assertEqual(r_bearer.status_code, 200)
        self.assertIn("batches", r_bearer.get_json())

        self.client.set_cookie("college_erp_token", admin_tok)
        r_cookie = self.client.get("/api/stats")
        self.assertEqual(r_cookie.status_code, 200)

    def test_rbac_student_and_coordinator_restrictions(self):
        student_tok = _make_jwt(self.secret, "20", "student", "student1@college.edu")
        coord_tok = _make_jwt(self.secret, "2", "coordinator", "coord@college.edu")
        admin_tok = _make_jwt(self.secret, "1", "admin", "admin@college.edu")

        # Student blocked from all staff endpoints
        for method, path in (
            ("GET", "/api/students"),
            ("GET", "/api/student-lists"),
            ("GET", "/api/stats"),
            ("GET", "/api/integrations/event-manager/events"),
            ("POST", "/api/integrations/event-manager/import"),
            ("PUT", "/api/settings/template"),
        ):
            fn = getattr(self.client, method.lower())
            resp = fn(path, headers={"Authorization": f"Bearer {student_tok}"})
            self.assertEqual(resp.status_code, 403, f"Student should get 403 on {method} {path}")

        # Coordinator can view stats & read settings, cannot modify template/signatories
        self.assertEqual(
            self.client.get("/api/stats", headers={"Authorization": f"Bearer {coord_tok}"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(
                "/api/settings/template",
                json={"settings": {}},
                headers={"Authorization": f"Bearer {coord_tok}"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                "/api/settings/signatories",
                json={"signatories": []},
                headers={"Authorization": f"Bearer {coord_tok}"},
            ).status_code,
            403,
        )

        # Admin passes the RBAC guard (gets 400 validation error instead of 403)
        self.assertEqual(
            self.client.put(
                "/api/settings/template",
                json={"settings": {}},
                headers={"Authorization": f"Bearer {admin_tok}"},
            ).status_code,
            400,
        )

    def test_student_certificate_isolation(self):
        # Seed two students in one batch, mark both Generated with fake PDFs
        res = email_distribution.sync_event_manager_batch(
            event_id=7,
            event_name="Cloud Lab",
            students=[
                {
                    "name": "Alice",
                    "original_name": "Alice",
                    "email": "alice@college.edu",
                    "course": "Cloud Lab",
                    "certificate_details": {"event_name": "Cloud Lab", "source_registration_id": "101"},
                },
                {
                    "name": "Bob",
                    "original_name": "Bob",
                    "email": "bob@college.edu",
                    "course": "Cloud Lab",
                    "certificate_details": {"event_name": "Cloud Lab", "source_registration_id": "102"},
                },
            ],
            synced_by="admin@college.edu",
            database_path=self.db_path,
        )
        list_id = res["list"]["id"]
        students = email_distribution.get_students(self.db_path, list_id)["students"]
        by_email = {s["email"]: s for s in students}
        for s in students:
            pdf_file = self.gen_dir / f"{s['id']}.pdf"
            pdf_file.write_bytes(f"%PDF-1.4 {s['name']}".encode("utf-8"))
            email_distribution.mark_certificate_generated(s["id"], list_id, pdf_file.name, self.db_path)

        alice_tok = _make_jwt(self.secret, "10", "student", "alice@college.edu")
        list_resp = self.client.get("/api/my-certificates", headers={"Authorization": f"Bearer {alice_tok}"})
        self.assertEqual(list_resp.status_code, 200)
        certs = list_resp.get_json()["certificates"]
        self.assertEqual(len(certs), 1)
        self.assertEqual(certs[0]["student_email"], "alice@college.edu")

        # Alice can download her own PDF
        own_pdf = self.client.get(
            f"/api/my-certificates/{by_email['alice@college.edu']['id']}/pdf",
            headers={"Authorization": f"Bearer {alice_tok}"},
        )
        self.assertEqual(own_pdf.status_code, 200)
        self.assertTrue(own_pdf.data.startswith(b"%PDF-1.4"))

        # Alice CANNOT download Bob's PDF
        bobs_pdf = self.client.get(
            f"/api/my-certificates/{by_email['bob@college.edu']['id']}/pdf",
            headers={"Authorization": f"Bearer {alice_tok}"},
        )
        self.assertEqual(bobs_pdf.status_code, 404)

    def test_event_manager_import_mapping_and_idempotent_resync(self):
        coord_tok = _make_jwt(self.secret, "2", "coordinator", "coord@college.edu")
        mock_payload_1 = {
            "event": {
                "id": 42,
                "event_name": "Cybersecurity Workshop",
                "event_date": "2026-12-10",
                "organizer": "CSE Department",
                "venue": "Lab 3",
            },
            "eligible_count": 2,
            "participants": [
                {
                    "registration_id": 501,
                    "student_name": "Pranav Patil",
                    "student_email": "pranav@college.edu",
                    "prn": "PRN2026101",
                    "department": "Computer Engineering",
                    "academic_year": "TE",
                },
                {
                    "registration_id": 502,
                    "student_name": "Invalid Email User",
                    "student_email": "not-an-email",
                    "prn": "PRN2026102",
                    "department": "IT",
                    "academic_year": "SE",
                },
            ],
        }
        with patch.object(event_manager_bridge, "fetch_eligible_participants", return_value=mock_payload_1):
            r1 = self.client.post(
                "/api/integrations/event-manager/import",
                json={"event_id": 42},
                headers={"Authorization": f"Bearer {coord_tok}"},
            )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()
        self.assertEqual(d1["imported_count"], 2)
        self.assertEqual(d1["invalid_count"], 1)
        self.assertEqual(d1["skipped_existing_count"], 0)
        batch_id = d1["list"]["id"]

        # Verify field mapping in SQLite
        roster = email_distribution.get_students(self.db_path, batch_id)["students"]
        pranav = next(s for s in roster if s["email"] == "pranav@college.edu")
        self.assertEqual(pranav["certificate_details"]["issue_date"], "2026-12-10")
        self.assertEqual(pranav["certificate_details"]["organization_name"], "CSE Department")
        self.assertEqual(pranav["certificate_details"]["prn"], "PRN2026101")
        self.assertEqual(pranav["certificate_details"]["source_event_id"], "42")

        # Mark Pranav as Sent to confirm re-sync preserves sent status
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE students SET email_status = 'Sent' WHERE id = ?", (pranav["id"],))
        conn.commit()
        conn.close()

        # Re-sync with 1 existing + 1 newly marked eligible student
        mock_payload_2 = {
            **mock_payload_1,
            "eligible_count": 3,
            "participants": mock_payload_1["participants"] + [
                {
                    "registration_id": 503,
                    "student_name": "Sneha Joshi",
                    "student_email": "sneha@college.edu",
                    "prn": "PRN2026103",
                    "department": "Computer Engineering",
                    "academic_year": "BE",
                }
            ],
        }
        with patch.object(event_manager_bridge, "fetch_eligible_participants", return_value=mock_payload_2):
            r2 = self.client.post(
                "/api/integrations/event-manager/import",
                json={"event_id": 42},
                headers={"Authorization": f"Bearer {coord_tok}"},
            )
        self.assertEqual(r2.status_code, 200)
        d2 = r2.get_json()
        self.assertTrue(d2["reused_batch"])
        self.assertEqual(d2["list"]["id"], batch_id)
        self.assertEqual(d2["imported_count"], 1)
        self.assertEqual(d2["skipped_existing_count"], 2)

        # Confirm Pranav's Sent status & original certificate_id were preserved
        roster2 = email_distribution.get_students(self.db_path, batch_id)["students"]
        pranav2 = next(s for s in roster2 if s["email"] == "pranav@college.edu")
        self.assertEqual(pranav2["email_status"], "Sent")
        self.assertEqual(pranav2["certificate_id"], pranav["certificate_id"])


if __name__ == "__main__":
    unittest.main()
