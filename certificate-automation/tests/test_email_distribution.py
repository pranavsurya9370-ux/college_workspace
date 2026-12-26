import os
from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from pypdf import PdfReader
from openpyxl import Workbook, load_workbook

import app as app_module
import email_distribution
from certificate_service import (
    CertificateRenderer,
    DEFAULT_SIGNATORIES,
    DEFAULT_TEMPLATE_SETTINGS,
    render_certificate_html,
)
from email_service import send_certificate


class FakeCertificateRenderer:
    output_dir = None

    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        return False

    def render_pdf(
        self,
        student,
        certificate_id,
        settings,
        signatories,
        output_path=None,
    ):
        details = student.get("certificate_details") or {}
        path = (
            Path(output_path)
            if output_path
            else Path(self.output_dir) / f"{certificate_id}.pdf"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(
            (
                f"%PDF-FAKE {student['name']} {certificate_id} "
                f"{student.get('course', '')} "
                f"{details.get('event_name', '')}"
            ).encode("utf-8")
        )
        return path


class EmailDistributionTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "test.sqlite3"
        self.pdf_directory = Path(self.temporary_directory.name) / "pdf"
        self.pdf_directory.mkdir()
        self.student_list_directory = (
            Path(self.temporary_directory.name) / "student_lists"
        )
        self.generated_certificate_directory = (
            Path(self.temporary_directory.name) / "generated"
        )
        self.original_student_list_directory = app_module.STUDENT_LIST_FILES_DIR
        app_module.STUDENT_LIST_FILES_DIR = self.student_list_directory
        self.original_generated_certificate_directory = (
            app_module.GENERATED_CERTIFICATE_DIRECTORY
        )
        app_module.GENERATED_CERTIFICATE_DIRECTORY = (
            self.generated_certificate_directory
        )
        FakeCertificateRenderer.output_dir = self.pdf_directory
        self.original_database_path = app_module.DISTRIBUTION_DB_PATH
        app_module.DISTRIBUTION_DB_PATH = self.database_path
        self.original_pdf_history_directory = email_distribution.PDF_HISTORY_DIR
        email_distribution.PDF_HISTORY_DIR = (
            Path(self.temporary_directory.name) / "history_pdfs"
        )
        self.original_email_generated_pdf_directory = (
            email_distribution.GENERATED_PDF_DIR
        )
        email_distribution.GENERATED_PDF_DIR = (
            self.generated_certificate_directory
        )
        email_distribution._initialized_paths.discard(
            str(self.database_path.resolve())
        )
        self.app_context = app_module.app.test_client()
        app_module.app.config["TESTING"] = True
        self.sent_messages = []
        self.attempts = []
        self.failures_remaining = {}

        self.sender_patch = patch.object(
            email_distribution,
            "send_certificate",
            side_effect=self.fake_send,
        )
        self.renderer_patch = patch.object(
            email_distribution,
            "CertificateRenderer",
            FakeCertificateRenderer,
        )
        self.config_patch = patch.object(
            app_module,
            "email_credentials_configured",
            return_value=True,
        )
        self.worker_patch = patch.object(app_module, "start_email_job")
        self.sender_patch.start()
        self.renderer_patch.start()
        self.config_patch.start()
        self.worker_patch.start()
        self._upload_students()

    def tearDown(self):
        self.worker_patch.stop()
        self.config_patch.stop()
        self.renderer_patch.stop()
        self.sender_patch.stop()
        app_module.DISTRIBUTION_DB_PATH = self.original_database_path
        app_module.STUDENT_LIST_FILES_DIR = self.original_student_list_directory
        app_module.GENERATED_CERTIFICATE_DIRECTORY = (
            self.original_generated_certificate_directory
        )
        email_distribution.PDF_HISTORY_DIR = self.original_pdf_history_directory
        email_distribution.GENERATED_PDF_DIR = (
            self.original_email_generated_pdf_directory
        )
        self.temporary_directory.cleanup()

    def fake_send(self, **message):
        attachment = Path(message["pdf_path"]).read_bytes()
        captured = {
            "to": message["receiver_email"],
            "name": message["student_name"],
            "subject": message["subject"],
            "body": message["body"],
            "attachment": attachment,
            "certificate_id": Path(message["pdf_path"]).stem,
        }
        self.attempts.append(captured)
        remaining = self.failures_remaining.get(message["receiver_email"], 0)
        if remaining:
            self.failures_remaining[message["receiver_email"]] = remaining - 1
            raise RuntimeError("Mock SMTP failure")
        self.sent_messages.append(captured)

    def _upload_students(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Student_Name", "Email", "Course"])
        sheet.append(["Alice Example", "alice@example.test", "Advanced Excel"])
        sheet.append(["Bob Example", "bob@example.test", "Data Science"])
        sheet.append(["No Email", "invalid-address", "Networking"])
        stream = tempfile.SpooledTemporaryFile()
        workbook.save(stream)
        workbook.close()
        stream.seek(0)
        response = self.app_context.post(
            "/api/students/upload",
            data={"file": (stream, "students.xlsx")},
            content_type="multipart/form-data",
        )
        stream.close()
        self.assertEqual(response.status_code, 200, response.get_json())
        self.students = response.get_json()["students"]
        self.list_id = response.get_json()["list"]["id"]

    def _upload_workbook(self, filename, headers, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        stream = tempfile.SpooledTemporaryFile()
        workbook.save(stream)
        workbook.close()
        stream.seek(0)
        response = self.app_context.post(
            "/api/students/upload",
            data={"file": (stream, filename)},
            content_type="multipart/form-data",
        )
        stream.close()
        return response

    def _run_job(self, response):
        self.assertEqual(response.status_code, 202, response.get_json())
        job_id = response.get_json()["job"]["id"]
        email_distribution.process_email_job(
            job_id,
            lambda: (
                DEFAULT_TEMPLATE_SETTINGS.copy(),
                DEFAULT_SIGNATORIES.copy(),
            ),
            self.database_path,
        )
        return self.app_context.get(f"/api/email/jobs/{job_id}").get_json()["job"]

    def test_individual_send_substitutes_template_and_persists_history(self):
        template_response = self.app_context.put(
            "/api/email/template",
            json={
                "subject": "Hello {{STUDENT_NAME}}",
                "body": "Your {{COURSE_NAME}} certificate from {{COLLEGE_NAME}}.",
            },
        )
        self.assertEqual(template_response.status_code, 200)

        response = self.app_context.post(
            "/api/email/send",
            json={"student_id": self.students[0]["id"]},
        )
        job = self._run_job(response)

        self.assertEqual(job["sent"], 1)
        self.assertEqual(job["failed"], 0)
        self.assertEqual(len(self.sent_messages), 1)
        message = self.sent_messages[0]
        self.assertEqual(message["to"], "alice@example.test")
        self.assertEqual(message["subject"], "Hello Alice Example")
        self.assertIn("Advanced Excel", message["body"])
        self.assertIn("Guru Gobind Singh College", message["body"])
        self.assertIn(
            f"Alice Example {self.students[0]['certificate_id']}".encode("utf-8"),
            message["attachment"],
        )

        refreshed = self.app_context.get("/api/students").get_json()
        self.assertIn(
            self.students[0]["id"],
            [student["id"] for student in refreshed["students"]],
        )
        all_records = self.app_context.get(
            "/api/students?include_inactive=1"
        ).get_json()["students"]
        sent_record = next(
            student for student in all_records
            if student["id"] == self.students[0]["id"]
        )
        self.assertEqual(sent_record["email_status"], "Sent")
        self.assertTrue(sent_record["is_active"])
        self.assertTrue(sent_record["certificate_record_id"])
        self.assertEqual(sent_record["certificate_status"], "Generated")
        self.assertTrue(
            (self.generated_certificate_directory / f"{sent_record['id']}.pdf").is_file()
        )
        list_summary = next(
            item
            for item in self.app_context.get(
                "/api/student-lists"
            ).get_json()["lists"]
            if item["id"] == self.list_id
        )
        self.assertEqual(list_summary["remaining_count"], 2)
        self.assertEqual(list_summary["sent_count"], 1)
        history = self.app_context.get("/api/email/history").get_json()["history"]
        self.assertEqual(history[0]["status"], "Sent")
        self.assertTrue(history[0]["pdf_filename"])
        pdf_response = self.app_context.get(
            f"/api/email/history/{history[0]['id']}/certificate"
        )
        self.assertEqual(pdf_response.status_code, 200)
        self.assertIn(b"Alice Example", pdf_response.data)
        pdf_response.close()
        email_distribution._initialized_paths.discard(
            str(self.database_path.resolve())
        )
        self.assertEqual(
            email_distribution.get_email_history(
                database_path=self.database_path
            )[0]["status"],
            "Sent",
        )
        self.assertEqual(
            history[0]["certificate_id"],
            self.students[0]["certificate_id"],
        )
        self.assertEqual(history[0]["course_name"], "Advanced Excel")

    def test_sent_student_can_be_edited_without_changing_stable_ids(self):
        self._run_job(
            self.app_context.post(
                "/api/email/send",
                json={"student_id": self.students[0]["id"]},
            )
        )
        original_student = self.students[0]
        edited = self.app_context.put(
            f"/api/student-lists/{self.list_id}/students/{original_student['id']}",
            json={
                "name": "Alice Updated",
                "email": "alice.updated@example.test",
                "course": "Advanced Excel",
            },
        )
        self.assertEqual(edited.status_code, 200, edited.get_json())
        edited_record = edited.get_json()["student"]
        self.assertEqual(edited_record["id"], original_student["id"])
        self.assertEqual(
            edited_record["certificate_record_id"],
            original_student["certificate_record_id"],
        )
        self.assertEqual(edited_record["name"], "Alice Updated")
        self.assertEqual(edited_record["email_status"], "Pending")
        self.assertEqual(edited_record["certificate_status"], "Not generated")

        email_distribution._initialized_paths.discard(
            str(self.database_path.resolve())
        )
        persisted = self.app_context.get(
            f"/api/students?list_id={self.list_id}"
        ).get_json()["students"]
        self.assertEqual(len(persisted), 3)
        student = next(
            row for row in persisted if row["id"] == original_student["id"]
        )
        self.assertEqual(student["name"], "Alice Updated")
        self.assertEqual(student["email"], "alice.updated@example.test")
        self.assertEqual(student["email_status"], "Pending")
        self.assertEqual(student["certificate_status"], "Not generated")

    def test_removed_sent_student_stays_removed_after_database_reopen(self):
        self._run_job(
            self.app_context.post(
                "/api/email/send",
                json={"student_id": self.students[0]["id"]},
            )
        )
        removed = self.app_context.post(
            f"/api/student-lists/{self.list_id}/students/remove",
            json={"student_ids": [self.students[0]["id"]]},
        )
        self.assertEqual(removed.status_code, 200, removed.get_json())
        self.assertNotIn(
            self.students[0]["id"],
            [student["id"] for student in removed.get_json()["students"]],
        )

        email_distribution._initialized_paths.discard(
            str(self.database_path.resolve())
        )
        reopened = self.app_context.get(
            f"/api/students?list_id={self.list_id}"
        ).get_json()["students"]
        self.assertNotIn(
            self.students[0]["id"],
            [student["id"] for student in reopened],
        )
        all_records = self.app_context.get(
            f"/api/students?list_id={self.list_id}&include_inactive=1"
        ).get_json()["students"]
        self.assertIn(
            self.students[0]["id"],
            [student["id"] for student in all_records],
        )

    def test_identical_workbook_upload_reuses_existing_students(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Student Name", "Student Email"])
        sheet.append(["Sam Example", "sam@example.test"])
        workbook_bytes = BytesIO()
        workbook.save(workbook_bytes)
        workbook.close()
        payload = workbook_bytes.getvalue()

        def upload():
            return self.app_context.post(
                "/api/students/upload",
                data={"file": (BytesIO(payload), "repeat.xlsx")},
                content_type="multipart/form-data",
            )

        first = upload()
        self.assertEqual(first.status_code, 200, first.get_json())
        first_data = first.get_json()
        second = upload()
        self.assertEqual(second.status_code, 200, second.get_json())
        second_data = second.get_json()

        self.assertFalse(first_data["reused_existing"])
        self.assertTrue(second_data["reused_existing"])
        self.assertEqual(first_data["list"]["id"], second_data["list"]["id"])
        self.assertEqual(
            [student["id"] for student in first_data["students"]],
            [student["id"] for student in second_data["students"]],
        )
        self.assertEqual(second_data["total_students"], 1)

    def test_individual_and_bulk_certificate_downloads_persist_status(self):
        student = self.students[0]
        individual = self.app_context.get(
            f"/api/student-lists/{self.list_id}/students/{student['id']}/certificate.pdf"
        )
        self.assertEqual(individual.status_code, 200)
        self.assertIn(b"PDF-FAKE Alice Example", individual.data)
        individual.close()

        refreshed = self.app_context.get(
            f"/api/students?list_id={self.list_id}"
        ).get_json()["students"]
        generated = next(row for row in refreshed if row["id"] == student["id"])
        self.assertEqual(generated["certificate_status"], "Generated")
        self.assertEqual(generated["certificate_pdf"], f"{student['id']}.pdf")

        bulk = self.app_context.post(
            f"/api/student-lists/{self.list_id}/certificates",
            json={
                "student_ids": [
                    self.students[0]["id"],
                    self.students[1]["id"],
                ]
            },
        )
        self.assertEqual(bulk.status_code, 200, bulk.get_json())
        with ZipFile(BytesIO(bulk.data)) as archive:
            names = archive.namelist()
        self.assertEqual(
            set(names),
            {
                f"{self.students[0]['certificate_id']}.pdf",
                f"{self.students[1]['certificate_id']}.pdf",
            },
        )
        self.assertEqual(bulk.headers["X-Certificates-Generated"], "2")
        self.assertEqual(bulk.headers["X-Certificates-Skipped"], "0")

        all_certificates = self.app_context.post(
            f"/api/student-lists/{self.list_id}/certificates",
            json={"all": True},
        )
        self.assertEqual(
            all_certificates.status_code,
            200,
            all_certificates.get_json(),
        )
        with ZipFile(BytesIO(all_certificates.data)) as archive:
            self.assertEqual(len(archive.namelist()), 3)

    def test_bulk_send_skips_invalid_retries_failures_and_not_successes(self):
        self.failures_remaining["bob@example.test"] = 1
        response = self.app_context.post(
            "/api/email/bulk",
            json={
                "mode": "selected",
                "student_ids": [student["id"] for student in self.students],
            },
        )
        first_job = self._run_job(response)

        self.assertEqual(
            (first_job["sent"], first_job["failed"], first_job["skipped"]),
            (1, 1, 1),
        )
        statuses = {
            student["email"]: student["email_status"]
            for student in self.app_context.get(
                "/api/students?include_inactive=1"
            ).get_json()["students"]
        }
        self.assertEqual(statuses["alice@example.test"], "Sent")
        self.assertEqual(statuses["bob@example.test"], "Failed")
        self.assertEqual(statuses["invalid-address"], "Skipped")

        pending_response = self.app_context.post(
            "/api/email/bulk",
            json={"mode": "pending"},
        )
        retry_job = self._run_job(pending_response)
        self.assertEqual((retry_job["sent"], retry_job["failed"]), (1, 0))
        destinations = [message["to"] for message in self.sent_messages]
        self.assertEqual(destinations.count("alice@example.test"), 1)
        self.assertEqual(destinations.count("bob@example.test"), 1)
        self.assertEqual(
            len(self.app_context.get("/api/email/history").get_json()["history"]),
            4,
        )

    def test_send_all_and_active_job_duplicate_guard(self):
        response = self.app_context.post("/api/email/bulk", json={"mode": "all"})
        self.assertEqual(response.status_code, 202)
        second_response = self.app_context.post(
            "/api/email/bulk",
            json={"mode": "all"},
        )
        self.assertEqual(second_response.status_code, 409)

        job = self._run_job(response)
        self.assertEqual((job["sent"], job["skipped"]), (2, 1))

    def test_already_sent_requires_explicit_individual_resend(self):
        first = self._run_job(
            self.app_context.post(
                "/api/email/send",
                json={"student_id": self.students[0]["id"]},
            )
        )
        self.assertEqual(first["sent"], 1)

        blocked = self.app_context.post(
            "/api/email/send",
            json={"student_id": self.students[0]["id"]},
        )
        self.assertEqual(blocked.status_code, 409)

        resent = self._run_job(
            self.app_context.post(
                "/api/email/send",
                json={
                    "student_id": self.students[0]["id"],
                    "resend": True,
                },
            )
        )
        self.assertEqual(resent["sent"], 1)
        self.assertEqual(
            [message["to"] for message in self.sent_messages],
            ["alice@example.test", "alice@example.test"],
        )
        history = self.app_context.get("/api/email/history").get_json()["history"]
        self.assertEqual(len(history), 2)
        self.assertNotEqual(history[0]["pdf_filename"], history[1]["pdf_filename"])
        for entry in history:
            response = self.app_context.get(
                f"/api/email/history/{entry['id']}/certificate"
            )
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_failed_send_remains_active_until_explicit_removal(self):
        self.failures_remaining["alice@example.test"] = 1
        job = self._run_job(
            self.app_context.post(
                "/api/email/send",
                json={"student_id": self.students[0]["id"]},
            )
        )
        self.assertEqual(job["failed"], 1)
        active = self.app_context.get("/api/students").get_json()["students"]
        self.assertIn(self.students[0]["id"], [student["id"] for student in active])
        self.assertEqual(
            next(
                student for student in active
                if student["id"] == self.students[0]["id"]
            )["email_status"],
            "Failed",
        )

        removed = self.app_context.post(
            f"/api/student-lists/{self.list_id}/students/remove",
            json={"student_ids": [self.students[0]["id"]]},
        )
        self.assertEqual(removed.status_code, 200, removed.get_json())
        self.assertNotIn(
            self.students[0]["id"],
            [student["id"] for student in removed.get_json()["students"]],
        )
        history = self.app_context.get(
            f"/api/email/history?list_id={self.list_id}"
        ).get_json()["history"]
        self.assertEqual(history[0]["status"], "Failed")
        records = self.app_context.get(
            "/api/students?include_inactive=1"
        ).get_json()["students"]
        self.assertEqual(
            next(student for student in records if student["id"] == self.students[0]["id"])[
                "original_name"
            ],
            "Alice Example",
        )

    def test_upload_validation_and_format_copy_preserve_original_workbook(self):
        response = self._upload_workbook(
            "  format list.xlsx",
            ["Student_Name", "Email", "Course_Name"],
            [
                ["  Alice Example  ", " alice@example.test ", "  AI  "],
                ["Bob Example", "alice@example.test", "Workshop"],
                [None, None, None],
                ["Missing Email", "", ""],
                ["Bad Address", "invalid-address", ""],
            ],
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        list_id = payload["list"]["id"]
        self.assertEqual(payload["validation"]["empty_rows"], 1)
        self.assertEqual(payload["validation"]["duplicate_emails"], 1)
        self.assertEqual(payload["validation"]["invalid_emails"], 1)
        self.assertEqual(payload["validation"]["missing_emails"], 1)
        self.assertEqual(payload["students"][0]["name"], "Alice Example")
        self.assertEqual(payload["students"][0]["original_name"], "  Alice Example  ")
        self.assertEqual(payload["students"][1]["email_status"], "Skipped")

        source_path = Path(
            email_distribution.get_student_list_source_path(
                list_id,
                self.database_path,
            )
        )
        original_bytes = source_path.read_bytes()
        preview = self.app_context.get(
            f"/api/student-lists/{list_id}/format-preview"
        )
        self.assertEqual(preview.status_code, 200, preview.get_json())
        preview_data = preview.get_json()
        self.assertEqual(preview_data["total_rows"], 4)
        self.assertEqual(preview_data["validation"]["empty_rows"], 1)
        self.assertEqual(preview_data["rows"][0]["name"], "Alice Example")
        self.assertTrue(preview_data["rows"][1]["issues"])

        formatted = self.app_context.get(
            f"/api/student-lists/{list_id}/formatted-workbook"
        )
        self.assertEqual(formatted.status_code, 200)
        downloaded = load_workbook(
            BytesIO(formatted.data),
            read_only=True,
            data_only=True,
        )
        output_sheet = downloaded.active
        output_rows = list(output_sheet.iter_rows(values_only=True))
        downloaded.close()
        self.assertEqual(
            output_rows[0][:3],
            ("Student Name", "Student Email", "Course Name"),
        )
        self.assertEqual(output_rows[1][:3], ("Alice Example", "alice@example.test", "AI"))
        self.assertEqual(len(output_rows), 5)
        self.assertEqual(source_path.read_bytes(), original_bytes)

        job = self._run_job(
            self.app_context.post(
                "/api/email/bulk",
                json={"mode": "all", "list_id": list_id},
            )
        )
        self.assertEqual((job["sent"], job["skipped"]), (1, 1))
        self.assertEqual(
            [message["to"] for message in self.sent_messages],
            ["alice@example.test"],
        )

    def test_selected_send_only_targets_selected_recipient(self):
        response = self.app_context.post(
            "/api/email/bulk",
            json={
                "mode": "selected",
                "student_ids": [self.students[1]["id"]],
            },
        )
        job = self._run_job(response)
        self.assertEqual(job["sent"], 1)
        self.assertEqual(
            [message["to"] for message in self.sent_messages],
            ["bob@example.test"],
        )

    def test_two_column_uploads_are_isolated_and_persist_editable_records(self):
        first_response = self._upload_workbook(
            "AI Workshop Students.xlsx",
            ["Student Name", "Student Email"],
            [["Mira Patel", "mira@example.test"], ["Noah Reed", "noah@example.test"]],
        )
        second_response = self._upload_workbook(
            "Design Seminar.xlsx",
            ["Student Name", "Student Email"],
            [["Iris Chen", "iris@example.test"]],
        )
        self.assertEqual(first_response.status_code, 200, first_response.get_json())
        self.assertEqual(second_response.status_code, 200, second_response.get_json())
        first = first_response.get_json()
        second = second_response.get_json()
        first_list_id = first["list"]["id"]
        second_list_id = second["list"]["id"]
        self.assertNotEqual(first_list_id, second_list_id)

        lists = self.app_context.get("/api/student-lists").get_json()["lists"]
        listed = {item["id"]: item for item in lists}
        self.assertEqual(listed[first_list_id]["student_count"], 2)
        self.assertEqual(listed[second_list_id]["student_count"], 1)

        opened = self.app_context.put(
            "/api/student-lists/active",
            json={"list_id": first_list_id},
        )
        self.assertEqual(opened.status_code, 200)
        active = self.app_context.get("/api/students").get_json()
        self.assertEqual(active["list_id"], first_list_id)
        self.assertEqual(
            {student["email"] for student in active["students"]},
            {"mira@example.test", "noah@example.test"},
        )
        self.assertEqual(
            self.app_context.get(
                f"/api/students?list_id={second_list_id}"
            ).get_json()["students"][0]["email"],
            "iris@example.test",
        )

        mira = first["students"][0]
        edit_response = self.app_context.put(
            f"/api/student-lists/{first_list_id}/students/{mira['id']}",
            json={
                "name": "Mira P.",
                "email": "mira.updated@example.test",
                "course": "Applied AI",
                "certificate_details": {
                    "event_name": "Spring Workshop",
                    "certificate_description": "Completed the workshop.",
                    "issue_date": "2026-03-10",
                },
            },
        )
        self.assertEqual(edit_response.status_code, 200, edit_response.get_json())
        invalid_email = self.app_context.put(
            f"/api/student-lists/{first_list_id}/students/{mira['id']}",
            json={"email": "not-an-email"},
        )
        self.assertEqual(invalid_email.status_code, 400)

        email_distribution._initialized_paths.discard(
            str(self.database_path.resolve())
        )
        persisted = self.app_context.get(
            f"/api/students?list_id={first_list_id}"
        ).get_json()["students"]
        updated = next(student for student in persisted if student["id"] == mira["id"])
        other = next(student for student in persisted if student["id"] != mira["id"])
        self.assertEqual(updated["name"], "Mira P.")
        self.assertEqual(updated["original_name"], "Mira Patel")
        self.assertEqual(updated["course"], "Applied AI")
        self.assertEqual(
            updated["certificate_details"]["event_name"],
            "Spring Workshop",
        )
        self.assertEqual(other["name"], "Noah Reed")
        self.assertEqual(
            self.app_context.get(
                f"/api/students?list_id={second_list_id}"
            ).get_json()["students"][0]["name"],
            "Iris Chen",
        )

    def test_group_certificate_edits_apply_only_to_selected_or_current_list(self):
        first_response = self._upload_workbook(
            "Selected Group.xlsx",
            ["Student Name", "Student Email"],
            [["Sam Lee", "sam@example.test"], ["Taylor Gray", "taylor@example.test"]],
        )
        second_response = self._upload_workbook(
            "Other Group.xlsx",
            ["Student Name", "Student Email"],
            [["Jordan Kim", "jordan@example.test"]],
        )
        first = first_response.get_json()
        second = second_response.get_json()
        first_id = first["list"]["id"]
        second_id = second["list"]["id"]
        first_students = first["students"]

        selected_edit = self.app_context.put(
            f"/api/student-lists/{first_id}/details",
            json={
                "fields": {
                    "course": "Artificial Intelligence Workshop",
                    "event_name": "Spring Series",
                    "certificate_description": "Successfully completed the workshop.",
                },
                "student_ids": [first_students[0]["id"]],
            },
        )
        self.assertEqual(selected_edit.status_code, 200, selected_edit.get_json())
        edited = selected_edit.get_json()["students"]
        self.assertEqual(edited[0]["course"], "Artificial Intelligence Workshop")
        self.assertEqual(edited[0]["certificate_details"]["event_name"], "Spring Series")
        self.assertEqual(edited[1]["course"], "")

        all_edit = self.app_context.put(
            f"/api/student-lists/{first_id}/details",
            json={
                "fields": {"organization_name": "GCOERC"},
                "apply_to_all": True,
            },
        )
        self.assertEqual(all_edit.status_code, 200, all_edit.get_json())
        self.assertTrue(
            all(
                student["certificate_details"]["organization_name"] == "GCOERC"
                for student in all_edit.get_json()["students"]
            )
        )
        foreign_student = second["students"][0]
        rejected = self.app_context.put(
            f"/api/student-lists/{first_id}/details",
            json={
                "fields": {"course": "Wrong list"},
                "student_ids": [foreign_student["id"]],
            },
        )
        self.assertEqual(rejected.status_code, 400)
        malformed_selection = self.app_context.put(
            f"/api/student-lists/{first_id}/details",
            json={
                "fields": {"course": "Wrong list"},
                "student_ids": [{"id": foreign_student["id"]}],
            },
        )
        self.assertEqual(malformed_selection.status_code, 400)
        untouched = self.app_context.get(
            f"/api/students?list_id={second_id}"
        ).get_json()["students"][0]
        self.assertEqual(untouched["course"], "")

    def test_sending_and_deleting_one_list_preserves_other_list_and_history(self):
        first_response = self._upload_workbook(
            "Workshop List.xlsx",
            ["Student Name", "Student Email", "Course Name", "Event Name"],
            [["Avery Stone", "avery@example.test", "AI Workshop", "Spring Lab"]],
        )
        second_response = self._upload_workbook(
            "Seminar List.xlsx",
            ["Student Name", "Student Email"],
            [["Rory Park", "rory@example.test"]],
        )
        first_list_id = first_response.get_json()["list"]["id"]
        second_list_id = second_response.get_json()["list"]["id"]
        files_before = set(self.student_list_directory.glob("*.xlsx"))

        job = self._run_job(
            self.app_context.post(
                "/api/email/bulk",
                json={"mode": "all", "list_id": first_list_id},
            )
        )
        self.assertEqual(job["sent"], 1)
        self.assertEqual(
            [message["to"] for message in self.sent_messages],
            ["avery@example.test"],
        )
        self.assertIn(b"Avery Stone", self.sent_messages[0]["attachment"])
        self.assertIn(b"AI Workshop", self.sent_messages[0]["attachment"])
        self.assertIn(b"Spring Lab", self.sent_messages[0]["attachment"])

        deleted = self.app_context.delete(
            f"/api/student-lists/{first_list_id}"
        )
        self.assertEqual(deleted.status_code, 200, deleted.get_json())
        self.assertEqual(
            self.app_context.get(
                f"/api/students?list_id={second_list_id}"
            ).get_json()["students"][0]["email"],
            "rory@example.test",
        )
        self.assertEqual(
            len(self.app_context.get(
                f"/api/email/history?list_id={first_list_id}"
            ).get_json()["history"]),
            1,
        )
        history = self.app_context.get(
            f"/api/email/history?list_id={first_list_id}"
        ).get_json()["history"]
        pdf_response = self.app_context.get(
            f"/api/email/history/{history[0]['id']}/certificate"
        )
        self.assertEqual(pdf_response.status_code, 200)
        pdf_response.close()
        connection = sqlite3.connect(self.database_path)
        retained_count = connection.execute(
            "SELECT COUNT(*) FROM students WHERE list_id = ?",
            (first_list_id,),
        ).fetchone()[0]
        connection.close()
        self.assertEqual(retained_count, 1)
        self.assertEqual(
            len(files_before - set(self.student_list_directory.glob("*.xlsx"))),
            1,
        )
        self.assertEqual(
            self.app_context.get("/api/students").get_json()["list_id"],
            second_list_id,
        )

    def test_missing_email_credentials_are_reported_without_queueing(self):
        with patch.object(app_module, "email_credentials_configured", return_value=False):
            response = self.app_context.post(
                "/api/email/send",
                json={"student_id": self.students[0]["id"]},
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("EMAIL_ADDRESS", response.get_json()["error"])
        self.assertIn("EMAIL_APP_PASSWORD", response.get_json()["error"])


class LegacyMigrationTests(unittest.TestCase):
    def test_existing_roster_and_delivery_history_migrate_to_legacy_list(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "legacy.sqlite3"
            connection = sqlite3.connect(database_path)
            connection.executescript(
                """
                CREATE TABLE students (
                    id TEXT PRIMARY KEY,
                    certificate_id TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    course TEXT NOT NULL DEFAULT '',
                    email_status TEXT NOT NULL DEFAULT 'Pending',
                    last_error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE app_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE email_jobs (
                    id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    resend_sent INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE email_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT,
                    student_id TEXT,
                    student_name TEXT NOT NULL,
                    student_email TEXT NOT NULL,
                    certificate_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempted_at TEXT NOT NULL,
                    completed_at TEXT,
                    error TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE email_job_items (
                    job_id TEXT NOT NULL,
                    student_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    history_id INTEGER,
                    error TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (job_id, student_id),
                    FOREIGN KEY (job_id) REFERENCES email_jobs(id)
                );
                """
            )
            connection.execute(
                """
                INSERT INTO students
                    (id, certificate_id, name, email, course, email_status,
                     last_error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-student-id",
                    "CERT-0001",
                    "Legacy Student",
                    "legacy@example.test",
                    "Legacy course",
                    "Sent",
                    "",
                    "2025-01-02T03:04:05+00:00",
                ),
            )
            connection.execute(
                "INSERT INTO app_metadata (key, value) VALUES (?, ?)",
                ("upload_filename", "legacy-workbook.xlsx"),
            )
            connection.execute(
                """
                INSERT INTO email_jobs
                    (id, mode, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                ("legacy-job", "single", "completed", "2025-01-02", "2025-01-02"),
            )
            connection.execute(
                """
                INSERT INTO email_history
                    (job_id, student_id, student_name, student_email,
                     certificate_id, status, attempted_at, completed_at, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-job",
                    "legacy-student-id",
                    "Legacy Student",
                    "legacy@example.test",
                    "CERT-0001",
                    "Sent",
                    "2025-01-02T03:04:05+00:00",
                    "2025-01-02T03:04:06+00:00",
                    "",
                ),
            )
            connection.execute(
                """
                INSERT INTO email_job_items (job_id, student_id, status)
                VALUES (?, ?, ?)
                """,
                ("legacy-job", "legacy-student-id", "Sent"),
            )
            connection.commit()
            connection.close()

            resolved_path = str(database_path.resolve())
            try:
                email_distribution.initialize_database(database_path)
                roster = email_distribution.get_students(
                    database_path,
                    include_inactive=True,
                )
                history = email_distribution.get_email_history(
                    database_path=database_path,
                    list_id="legacy-list",
                )
                lists = email_distribution.get_student_lists(database_path)
                self.assertEqual(roster["list_id"], "legacy-list")
                self.assertEqual(roster["filename"], "legacy-workbook.xlsx")
                self.assertEqual(roster["students"][0]["id"], "legacy-student-id")
                self.assertEqual(roster["students"][0]["certificate_id"], "CERT-0001")
                self.assertEqual(roster["students"][0]["email_status"], "Sent")
                self.assertEqual(history[0]["status"], "Sent")
                self.assertEqual(history[0]["list_id"], "legacy-list")
                self.assertEqual(lists["active_list_id"], "legacy-list")
            finally:
                email_distribution._initialized_paths.discard(resolved_path)


class CertificatePdfTests(unittest.TestCase):
    def test_individual_certificate_overrides_render_in_existing_template(self):
        html = render_certificate_html(
            {
                "name": "Preview Student",
                "course": "Artificial Intelligence Workshop",
                "certificate_details": {
                    "event_name": "Spring Lab",
                    "certificate_heading": "WORKSHOP CERTIFICATE",
                    "certificate_description": "Completed the hands-on workshop.",
                    "organization_name": "Applied Learning Group",
                    "college_name": "Example Technical Institute",
                    "issue_date": "2025-08-03",
                },
            },
            "CERT-OVERRIDE-01",
            DEFAULT_TEMPLATE_SETTINGS,
            DEFAULT_SIGNATORIES,
        )
        for expected in (
            "Preview Student",
            "Artificial Intelligence Workshop — Spring Lab",
            "WORKSHOP CERTIFICATE",
            "Completed the hands-on workshop.",
            "Applied Learning Group",
            "Example Technical Institute",
            "03 August 2025",
        ):
            self.assertIn(expected, html)

    def test_pdf_contains_selected_student_and_a4_landscape_page(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "personalized.pdf"
            student = {
                "name": "PDF Test Student",
                "email": "pdf@example.test",
                "course": "Certificate QA",
            }
            with CertificateRenderer() as renderer:
                renderer.render_pdf(
                    student,
                    "CERT-PDF-TEST",
                    DEFAULT_TEMPLATE_SETTINGS,
                    DEFAULT_SIGNATORIES,
                    output_path,
                )

            reader = PdfReader(str(output_path))
            self.assertEqual(len(reader.pages), 1)
            text = reader.pages[0].extract_text()
            self.assertIn("PDF Test Student", text)
            self.assertIn("Certificate QA", text)
            self.assertIn("CERT-PDF-TEST", text)
            self.assertGreater(
                float(reader.pages[0].mediabox.width),
                float(reader.pages[0].mediabox.height),
            )


class EmailServiceTests(unittest.TestCase):
    def test_email_service_attaches_pdf_without_cc(self):
        from email import message_from_bytes
        from email.policy import default
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "certificate.pdf"
            pdf_path.write_bytes(b"%PDF-test")
            smtp = MagicMock()

            with patch.dict(
                os.environ,
                {
                    "EMAIL_ADDRESS": "sender@example.test",
                    "EMAIL_APP_PASSWORD": "mock-password",
                },
            ), patch("email_service.smtplib.SMTP_SSL") as smtp_factory:
                smtp_factory.return_value.__enter__.return_value = smtp
                send_certificate(
                    "student@example.test",
                    "Test Student",
                    pdf_path,
                    subject="Your certificate",
                    body="Personal message",
                )

            sent_message = smtp.send_message.call_args.args[0]
            parsed = message_from_bytes(sent_message.as_bytes(), policy=default)
            self.assertEqual(parsed["To"], "student@example.test")
            self.assertIsNone(parsed["Cc"])
            attachments = list(parsed.iter_attachments())
            self.assertEqual(len(attachments), 1)
            self.assertEqual(attachments[0].get_content_type(), "application/pdf")
            self.assertEqual(attachments[0].get_filename(), "certificate.pdf")
            self.assertEqual(attachments[0].get_payload(decode=True), b"%PDF-test")


if __name__ == "__main__":
    unittest.main()
