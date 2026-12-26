from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook

import app as app_module
import email_distribution
from app_config import DEFAULT_SIGNATORIES, DEFAULT_TEMPLATE_SETTINGS


class FakeRenderer:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def render_pdf(self, student, certificate_id, settings, signatories, output_path=None):
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(
            f"%PDF-FAKE {student['name']} <{student['email']}> {certificate_id}".encode("utf-8")
        )
        return path


def build_xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    if headers is not None:
        ws.append(list(headers))
    for row in rows:
        ws.append(list(row))
    buffer = BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


class MultiBatchAndWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.db_path = root / "test.sqlite3"
        self.list_dir = root / "student_lists"
        self.gen_dir = root / "generated"
        self.hist_dir = root / "history"

        self._saved = (
            app_module.DISTRIBUTION_DB_PATH,
            app_module.STUDENT_LIST_FILES_DIR,
            app_module.GENERATED_CERTIFICATE_DIRECTORY,
            email_distribution.PDF_HISTORY_DIR,
            email_distribution.GENERATED_PDF_DIR,
        )
        app_module.DISTRIBUTION_DB_PATH = self.db_path
        app_module.STUDENT_LIST_FILES_DIR = self.list_dir
        app_module.GENERATED_CERTIFICATE_DIRECTORY = self.gen_dir
        email_distribution.PDF_HISTORY_DIR = self.hist_dir
        email_distribution.GENERATED_PDF_DIR = self.gen_dir
        email_distribution._initialized_paths.discard(str(self.db_path.resolve()))

        self.client = app_module.app.test_client()
        self.sent = []
        self.fail_once = set()

        self.patches = [
            patch.object(email_distribution, "CertificateRenderer", FakeRenderer),
            patch.object(email_distribution, "send_certificate", side_effect=self._fake_send),
            patch.object(app_module, "email_credentials_configured", return_value=True),
            patch.object(app_module, "start_email_job"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        (
            app_module.DISTRIBUTION_DB_PATH,
            app_module.STUDENT_LIST_FILES_DIR,
            app_module.GENERATED_CERTIFICATE_DIRECTORY,
            email_distribution.PDF_HISTORY_DIR,
            email_distribution.GENERATED_PDF_DIR,
        ) = self._saved
        email_distribution._initialized_paths.discard(str(self.db_path.resolve()))
        self.tmp.cleanup()

    def _fake_send(self, **kwargs):
        email = kwargs["receiver_email"]
        if email in self.fail_once:
            self.fail_once.remove(email)
            raise RuntimeError("Simulated SMTP error")
        self.sent.append({
            "to": email,
            "name": kwargs["student_name"],
            "pdf": Path(kwargs["pdf_path"]).read_bytes(),
        })

    def _upload(self, filename, payload):
        return self.client.post(
            "/api/students/upload",
            data={"file": (BytesIO(payload), filename)},
            content_type="multipart/form-data",
        )

    def _run_job(self, response):
        self.assertEqual(response.status_code, 202, response.get_json())
        job_id = response.get_json()["job"]["id"]
        email_distribution.process_email_job(
            job_id,
            lambda: (DEFAULT_TEMPLATE_SETTINGS.copy(), DEFAULT_SIGNATORIES.copy()),
            self.db_path,
        )
        return self.client.get(f"/api/email/jobs/{job_id}").get_json()["job"]

    def test_multiple_excel_uploads_all_batches_and_persistence(self):
        file_a = build_xlsx(
            ["Student Name", "Student Email", "Course"],
            [(f"Student A{i}", f"a{i}@college.test", "Course A") for i in range(1, 11)],
        )
        file_b = build_xlsx(
            ["Student Name", "Student Email", "Course"],
            [(f"Student B{i}", f"b{i}@college.test", "Course B") for i in range(1, 16)],
        )
        file_c = build_xlsx(
            ["Student Name", "Student Email", "Course"],
            [(f"Student C{i}", f"c{i}@college.test", "Course C") for i in range(1, 6)],
        )

        res_a = self._upload("batch_a.xlsx", file_a)
        self.assertEqual(res_a.status_code, 200)
        self.assertEqual(res_a.get_json()["total_students"], 10)
        batch_a_id = res_a.get_json()["list"]["id"]

        res_b = self._upload("batch_b.xlsx", file_b)
        self.assertEqual(res_b.status_code, 200)
        self.assertEqual(res_b.get_json()["total_students"], 15)
        batch_b_id = res_b.get_json()["list"]["id"]

        # Verify all 25 students across A + B
        all_ab = self.client.get("/api/students?list_id=all").get_json()
        self.assertEqual(len(all_ab["students"]), 25)
        self.assertTrue(all(s["list_filename"] in {"batch_a.xlsx", "batch_b.xlsx"} for s in all_ab["students"]))

        # Upload batch C without restarting
        res_c = self._upload("batch_c.xlsx", file_c)
        self.assertEqual(res_c.status_code, 200)
        batch_c_id = res_c.get_json()["list"]["id"]
        self.assertEqual(len({batch_a_id, batch_b_id, batch_c_id}), 3)

        all_abc = self.client.get("/api/students?list_id=all").get_json()
        self.assertEqual(len(all_abc["students"]), 30)

        # Re-upload exact same file A -> duplicate handled without creating new batch
        res_dup = self._upload("batch_a_again.xlsx", file_a)
        self.assertEqual(res_dup.status_code, 200)
        self.assertTrue(res_dup.get_json()["reused_existing"])
        self.assertEqual(res_dup.get_json()["list"]["id"], batch_a_id)

        lists_payload = self.client.get("/api/student-lists").get_json()
        self.assertEqual(len(lists_payload["lists"]), 3)
        self.assertEqual(lists_payload["totals"]["students"], 30)

        # Simulate backend restart
        email_distribution._initialized_paths.discard(str(self.db_path.resolve()))
        reopened = self.client.get("/api/students?list_id=all").get_json()
        self.assertEqual(len(reopened["students"]), 30)

        # Remove batch B -> A and C remain intact (15 students)
        del_b = self.client.delete(f"/api/student-lists/{batch_b_id}")
        self.assertEqual(del_b.status_code, 200)
        after_del = self.client.get("/api/students?list_id=all").get_json()
        self.assertEqual(len(after_del["students"]), 15)

        # Re-upload batch B after deletion -> allowed as a new batch
        res_b2 = self._upload("batch_b.xlsx", file_b)
        self.assertEqual(res_b2.status_code, 200)
        self.assertFalse(res_b2.get_json()["reused_existing"])
        self.assertEqual(len(self.client.get("/api/students?list_id=all").get_json()["students"]), 30)

    def test_upload_edge_cases_and_same_name_different_identity(self):
        # Empty workbook (no headers)
        empty_no_header = build_xlsx(None, [])
        r1 = self._upload("empty.xlsx", empty_no_header)
        self.assertEqual(r1.status_code, 400)

        # Header-only workbook (0 student rows)
        header_only = build_xlsx(["Student Name", "Student Email"], [])
        r2 = self._upload("header_only.xlsx", header_only)
        self.assertEqual(r2.status_code, 400)
        self.assertIn("no student rows", r2.get_json()["error"].lower())

        # Invalid extension
        r3 = self._upload("students.txt", b"not excel")
        self.assertEqual(r3.status_code, 400)

        # Corrupt .xlsx bytes
        r4 = self._upload("corrupt.xlsx", b"corrupt zip bytes")
        self.assertEqual(r4.status_code, 400)

        # Missing required columns
        missing_cols = build_xlsx(["Student Name", "Course"], [["Alice", "AI"]])
        r5 = self._upload("missing_email_col.xlsx", missing_cols)
        self.assertEqual(r5.status_code, 400)

        # Same student name with DIFFERENT email identities must be allowed;
        # duplicate email in same workbook must be flagged as Skipped.
        mixed = build_xlsx(
            ["Student Name", "Student Email"],
            [
                ["Rahul Patil", "rahul.one@college.test"],
                ["Rahul Patil", "rahul.two@college.test"],
                ["Duplicate Email", "rahul.one@college.test"],
            ],
        )
        r6 = self._upload("same_names.xlsx", mixed)
        self.assertEqual(r6.status_code, 200)
        students = r6.get_json()["students"]
        self.assertEqual(students[0]["email_status"], "Pending")
        self.assertEqual(students[1]["email_status"], "Pending")
        self.assertNotEqual(students[0]["id"], students[1]["id"])
        self.assertEqual(students[2]["email_status"], "Skipped")
        self.assertEqual(r6.get_json()["validation"]["duplicate_emails"], 1)

        # Editing student email to match another active student in same batch is blocked (409)
        list_id = r6.get_json()["list"]["id"]
        clash = self.client.put(
            f"/api/student-lists/{list_id}/students/{students[1]['id']}",
            json={"email": "rahul.one@college.test"},
        )
        self.assertEqual(clash.status_code, 409)

    def test_cross_batch_certificates_and_failed_email_retry(self):
        fa = build_xlsx(
            ["Student Name", "Student Email", "Course"],
            [
                ["Ananya Rao", "ananya@college.test", "Python"],
                ["Kabir Shah", "kabir@college.test", "Python"],
            ],
        )
        fb = build_xlsx(
            ["Student Name", "Student Email", "Course"],
            [
                ["Meera Nair", "meera@college.test", "Cloud"],
                ["Vikram Das", "vikram@college.test", "Cloud"],
            ],
        )
        sa = self._upload("a.xlsx", fa).get_json()["students"]
        sb = self._upload("b.xlsx", fb).get_json()["students"]

        # Edit certificate details on one student and ensure student record remains
        edited = self.client.put(
            f"/api/student-lists/{sa[0]['list_id']}/students/{sa[0]['id']}",
            json={
                "certificate_details": {"event_name": "Tech Fest 2026"},
            },
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.get_json()["student"]["id"], sa[0]["id"])
        self.assertEqual(edited.get_json()["student"]["name"], "Ananya Rao")

        # Cross-batch bulk PDF ZIP download
        zip_res = self.client.post(
            "/api/certificates/bulk",
            json={"student_ids": [sa[0]["id"], sb[0]["id"]]},
        )
        self.assertEqual(zip_res.status_code, 200)
        self.assertEqual(zip_res.headers["X-Certificates-Generated"], "2")
        with ZipFile(BytesIO(zip_res.data)) as zf:
            self.assertEqual(
                set(zf.namelist()),
                {f"{sa[0]['certificate_id']}.pdf", f"{sb[0]['certificate_id']}.pdf"},
            )

        # Download individual PDF
        ind_pdf = self.client.get(
            f"/api/student-lists/{sb[1]['list_id']}/students/{sb[1]['id']}/certificate.pdf"
        )
        self.assertEqual(ind_pdf.status_code, 200)
        self.assertIn(b"Vikram Das", ind_pdf.data)
        ind_pdf.close()

        # Cross-batch bulk email send with 1 simulated failure
        self.fail_once.add("meera@college.test")
        job1 = self._run_job(
            self.client.post(
                "/api/email/bulk",
                json={
                    "mode": "selected",
                    "list_id": "all",
                    "student_ids": [sa[0]["id"], sb[0]["id"]],
                },
            )
        )
        self.assertEqual((job1["sent"], job1["failed"]), (1, 1))
        self.assertEqual([m["to"] for m in self.sent], ["ananya@college.test"])

        # Retry FAILED ONLY across all batches (should NOT re-send Ananya or send untouched students!)
        job2 = self._run_job(
            self.client.post(
                "/api/email/bulk",
                json={"mode": "failed", "list_id": "all"},
            )
        )
        self.assertEqual((job2["sent"], job2["failed"]), (1, 0))
        self.assertEqual(
            [m["to"] for m in self.sent],
            ["ananya@college.test", "meera@college.test"],
        )

        # Verify totals across all batches
        totals = self.client.get("/api/student-lists").get_json()["totals"]
        self.assertEqual(totals["batches"], 2)
        self.assertEqual(totals["students"], 4)
        self.assertEqual(totals["sent"], 2)
        self.assertEqual(totals["pending"], 2)
        self.assertEqual(totals["failed"], 0)


class SignatureUploadAndRenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.sig_dir = root / "signatures"
        self.sig_dir.mkdir(parents=True, exist_ok=True)
        self.sig_file = root / "signatories.json"

        self._orig_app_sig_dir = app_module.SIGNATURES_DIR
        self._orig_app_sig_file = app_module.SIGNATORIES_FILE
        app_module.SIGNATURES_DIR = self.sig_dir
        app_module.SIGNATORIES_FILE = self.sig_file
        self.client = app_module.app.test_client()

    def tearDown(self):
        app_module.SIGNATURES_DIR = self._orig_app_sig_dir
        app_module.SIGNATORIES_FILE = self._orig_app_sig_file
        self.tmp.cleanup()

    def _valid_png(self):
        # 1x1 transparent PNG
        return (
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
            b"\x00\x00\x00\x0bIDATx\x9cc`\x00\x02\x00\x00\x05\x00\x01\r\n-\xb4"
            b"\x00\x00\x00\x00IEND\xaeB`\x82"
        )

    def _valid_jpeg(self):
        # Real JPEG bytes copied from the existing logo asset (no hardcoded signature filename)
        logo = Path(__file__).resolve().parent.parent / "templates" / "assets" / "college_logo.jpg"
        return logo.read_bytes()

    def test_upload_replace_serve_render_pdf_and_delete_signature(self):
        from pypdf import PdfReader
        import certificate_service

        # Reject fake .jpg file
        bad = self.client.post(
            "/api/settings/signatories/1/signature",
            data={"signature": (BytesIO(b"not an image"), "fake.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad.status_code, 400)

        # Upload valid JPG
        jpg_bytes = self._valid_jpeg()
        up_jpg = self.client.post(
            "/api/settings/signatories/1/signature",
            data={"signature": (BytesIO(jpg_bytes), "sig.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(up_jpg.status_code, 200, up_jpg.get_json())
        jpg_url = up_jpg.get_json()["signature"]
        jpg_name = Path(jpg_url).name
        self.assertTrue((self.sig_dir / jpg_name).is_file())

        # Serve JPG with no-store cache header
        served = self.client.get(jpg_url)
        self.assertEqual(served.status_code, 200)
        self.assertIn("no-store", served.headers.get("Cache-Control", ""))
        self.assertEqual(served.data, jpg_bytes)
        served.close()

        # Block path traversal
        traversal = self.client.get("/api/signatures/../signatories.json")
        self.assertEqual(traversal.status_code, 404)

        # Replace JPG with PNG -> new unique filename, old JPG cleaned up
        png_bytes = self._valid_png()
        up_png = self.client.post(
            "/api/settings/signatories/1/signature",
            data={"signature": (BytesIO(png_bytes), "sig.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(up_png.status_code, 200, up_png.get_json())
        png_url = up_png.get_json()["signature"]
        self.assertNotEqual(png_url, jpg_url)
        self.assertFalse((self.sig_dir / jpg_name).exists())
        self.assertTrue((self.sig_dir / Path(png_url).name).is_file())

        # Persists across load_signatories()
        reloaded = app_module.load_signatories()
        self.assertEqual(reloaded[0]["signature"], png_url)
        self.assertIsNone(reloaded[1]["signature"])

        # Renders inside certificate HTML & PDF using resolved file:// URI
        with patch.object(certificate_service, "SIGNATURES_DIR", self.sig_dir):
            html = certificate_service.render_certificate_html(
                {"name": "Sig Test Student", "course": "Testing"},
                "CERT-SIG-01",
                DEFAULT_TEMPLATE_SETTINGS,
                reloaded,
            )
            self.assertIn('class="signature-image"', html)
            self.assertIn(Path(png_url).name, html)
            self.assertEqual(html.count('class="signature-image"'), 1)

            pdf_path = Path(self.tmp.name) / "with_sig.pdf"
            with certificate_service.CertificateRenderer() as renderer:
                renderer.render_pdf(
                    {"name": "Sig Test Student", "course": "Testing"},
                    "CERT-SIG-01",
                    DEFAULT_TEMPLATE_SETTINGS,
                    reloaded,
                    output_path=pdf_path,
                )
            reader = PdfReader(str(pdf_path))
            self.assertEqual(len(reader.pages), 1)
            self.assertGreaterEqual(len(reader.pages[0].images), 2)

        # Delete signature removes file and clears JSON
        deleted = self.client.delete("/api/settings/signatories/1/signature")
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNone(app_module.load_signatories()[0]["signature"])
        self.assertFalse((self.sig_dir / Path(png_url).name).exists())

    def test_existing_user_signature_renders_in_certificate_html_and_pdf(self):
        import certificate_service
        from pypdf import PdfReader

        signatories = app_module.app_config.load_signatories()
        if not signatories[0].get("signature"):
            self.skipTest("No pre-existing signature uploaded.")

        html = certificate_service.render_certificate_html(
            {"name": "Preview Check", "course": "Course"},
            "CERT-SIG-EXISTING",
            DEFAULT_TEMPLATE_SETTINGS,
            signatories,
        )
        self.assertIn('class="signature-image"', html)
        with tempfile.TemporaryDirectory() as out_dir:
            pdf_path = Path(out_dir) / "existing_sig.pdf"
            with certificate_service.CertificateRenderer() as renderer:
                renderer.render_pdf(
                    {"name": "Preview Check", "course": "Course"},
                    "CERT-SIG-EXISTING",
                    DEFAULT_TEMPLATE_SETTINGS,
                    signatories,
                    output_path=pdf_path,
                )
            reader = PdfReader(str(pdf_path))
            self.assertEqual(len(reader.pages), 1)
            self.assertGreaterEqual(len(reader.pages[0].images), 2)


if __name__ == "__main__":
    unittest.main()
