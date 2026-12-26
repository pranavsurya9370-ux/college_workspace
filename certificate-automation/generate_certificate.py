import csv
import os
import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from app_config import (
    BASE_DIR,
    DEFAULT_TEMPLATE_SETTINGS,
    REPORT_FILE,
    TEMPLATE_SETTINGS_FILE,
    load_json_settings,
    load_signatories,
)
from certificate_service import CertificateRenderer
from email_service import send_certificate

EXCEL_FILE = Path(
    os.getenv("CERTIFICATE_INPUT_EXCEL", str(BASE_DIR / "input" / "students.xlsx"))
)
PDF_FOLDER = BASE_DIR / "certificates" / "pdf"


def safe_filename(name):
    filename = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name)).strip("_")
    return filename or "student"


def get_value(row, column_index, column, default=""):
    index = column_index.get(column.lower())
    if index is None or index >= len(row):
        return default
    value = row[index]
    if value is None:
        return default
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value).strip()


def log_email_status(student_name, email, status, error=""):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    file_exists = REPORT_FILE.exists()
    with open(REPORT_FILE, "a", newline="", encoding="utf-8") as report:
        writer = csv.writer(report)
        if not file_exists:
            writer.writerow(["Student_Name", "Email", "Status", "Timestamp", "Error"])
        writer.writerow([student_name, email, status, timestamp, error])
    print(f"Email status recorded: {student_name} - {status}")


def main():
    if not EXCEL_FILE.is_file():
        raise FileNotFoundError(f"Student Excel file not found: {EXCEL_FILE}")

    PDF_FOLDER.mkdir(parents=True, exist_ok=True)
    signatories = load_signatories()
    template_settings = load_json_settings(
        TEMPLATE_SETTINGS_FILE,
        DEFAULT_TEMPLATE_SETTINGS,
    )

    workbook = load_workbook(EXCEL_FILE, data_only=True, read_only=True)
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, None)
        if not headers:
            raise ValueError("The student Excel file is empty.")

        column_index = {
            str(header).strip().lower(): index
            for index, header in enumerate(headers)
            if header is not None
        }
        if "student_name" not in column_index or "email" not in column_index:
            raise ValueError("Excel must contain Student_Name and Email columns.")

        with CertificateRenderer() as renderer:
            for row_number, row in enumerate(rows, start=2):
                student_name = get_value(row, column_index, "student_name")
                email = get_value(row, column_index, "email")
                if not student_name:
                    print(f"Skipping row {row_number}: student name is missing.")
                    continue
                if not email or "@" not in email:
                    reason = f"Invalid or missing email: {email}"
                    log_email_status(student_name, email, "SKIPPED", reason)
                    continue

                course = get_value(row, column_index, "course") or template_settings["default_course"]
                organization = get_value(row, column_index, "from") or template_settings["organization_name"]
                issue_date = get_value(row, column_index, "date") or template_settings["certificate_date"]
                certificate_id = f"CERT-{safe_filename(student_name).upper()}"
                pdf_file = PDF_FOLDER / f"{safe_filename(student_name)}.pdf"

                student = {
                    "name": student_name,
                    "email": email,
                    "course": course,
                    "certificate_details": {
                        "organization_name": organization,
                        "issue_date": issue_date,
                    },
                }
                renderer.render_pdf(
                    student,
                    certificate_id,
                    template_settings,
                    signatories,
                    output_path=pdf_file,
                )
                print(f"Created PDF: {pdf_file.name}")

                try:
                    send_certificate(
                        receiver_email=email,
                        student_name=student_name,
                        pdf_path=pdf_file,
                    )
                    log_email_status(student_name, email, "SENT")
                except Exception as error:
                    log_email_status(student_name, email, "FAILED", str(error))
    finally:
        workbook.close()

    print("Certificate processing completed.")


if __name__ == "__main__":
    main()
