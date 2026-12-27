"""Universal Excel (.xlsx) & CSV import engine for Certificate Automation.

Features:
- Supports multiple uploaded .xlsx and .csv files (never executes macros/formulas;
  openpyxl runs with read_only=True, data_only=True).
- Gives clear validation errors for unsupported legacy .xls, corrupted, encrypted,
  or empty files.
- Detects all worksheets, auto-detects header row within the first 10 rows,
  previews sample rows, and suggests column mappings automatically.
- Supports manual column mapping + custom placeholder columns.
- Validates rows (missing name, invalid email, duplicates, empty rows) and
  supports inline user corrections before committing under a unique batch ID.
"""

import csv
import io
import json
import os
import re
import time
import uuid
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

import app_config

STAGING_DIR = app_config.DISTRIBUTION_DB_PATH.parent / "import_staging"
STAGING_TTL_SECONDS = 3600  # 1 hour

SUPPORTED_EXTENSIONS = {".xlsx", ".csv"}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Canonical target fields and flexible automatic matching aliases
FIELD_ALIASES = {
    "name": (
        "student_name", "name", "full_name", "candidate_name",
        "participant_name", "recipient_name", "attendee_name",
        "learner_name", "member_name",
    ),
    "email": (
        "student_email", "email", "email_id", "email_address",
        "college_email", "mail", "mail_id", "e_mail", "participant_email",
        "student_mail",
    ),
    "course": (
        "course", "course_name", "course_title", "program", "programme",
        "training", "subject", "track", "module",
    ),
    "event_name": (
        "event_name", "event", "event_title", "workshop", "workshop_name",
        "seminar", "webinar", "hackathon", "activity", "session",
    ),
    "issue_date": (
        "issue_date", "certificate_date", "event_date", "date",
        "completion_date", "awarded_date", "issued_on",
    ),
    "organization_name": (
        "organization_name", "organization", "organizer", "organiser",
        "org", "department_organizer", "conducted_by", "hosted_by",
    ),
    "college_name": (
        "college_name", "institution_name", "institution", "college",
        "institute", "university",
    ),
    "certificate_heading": ("certificate_heading", "heading", "title"),
    "certificate_subheading": ("certificate_subheading", "subheading", "subtitle"),
    "certificate_description": ("certificate_description", "description", "remarks"),
    "prn": (
        "prn", "prn_student_id", "student_id", "roll_no", "roll_number",
        "registration_no", "reg_no", "enrollment_no", "enrolment_no", "id_no",
    ),
    "department": ("department", "dept", "branch", "stream"),
    "academic_year": (
        "academic_year", "academic_year_class", "year", "class",
        "semester", "batch", "division",
    ),
    "venue": ("venue", "location", "hall", "place"),
}

TARGET_FIELDS = [
    {"key": "name", "label": "Participant / Student Name", "required": True},
    {"key": "email", "label": "Email Address (for sending)", "required": False},
    {"key": "event_name", "label": "Event / Workshop Name", "required": False},
    {"key": "course", "label": "Course / Program Name", "required": False},
    {"key": "issue_date", "label": "Issue / Event Date", "required": False},
    {"key": "organization_name", "label": "Organization / Organizer", "required": False},
    {"key": "college_name", "label": "College / Institution Name", "required": False},
    {"key": "prn", "label": "PRN / Student ID", "required": False},
    {"key": "department", "label": "Department / Branch", "required": False},
    {"key": "academic_year", "label": "Academic Year / Class", "required": False},
    {"key": "venue", "label": "Venue / Location", "required": False},
    {"key": "certificate_heading", "label": "Certificate Heading", "required": False},
    {"key": "certificate_subheading", "label": "Certificate Subheading", "required": False},
    {"key": "certificate_description", "label": "Certificate Description", "required": False},
]


class ImportErrorBase(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _normalize_header(text) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")


def _cell_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _cleanup_old_staging() -> None:
    if not STAGING_DIR.is_dir():
        return
    cutoff = time.time() - STAGING_TTL_SECONDS
    for entry in STAGING_DIR.iterdir():
        try:
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink(missing_ok=True)
        except OSError:
            pass


def stage_uploaded_file(filename: str, file_bytes: bytes) -> dict:
    """Save an uploaded spreadsheet temporarily and return worksheet metadata."""
    _cleanup_old_staging()
    if not filename:
        raise ImportErrorBase("No file selected.")
    ext = Path(filename).suffix.lower()
    if ext == ".xls":
        raise ImportErrorBase(
            "Legacy binary .xls files are not supported by this server. "
            "Please save the file as .xlsx or .csv and upload it again."
        )
    if ext not in SUPPORTED_EXTENSIONS:
        raise ImportErrorBase("Only .xlsx and .csv files are supported.")
    if not file_bytes:
        raise ImportErrorBase("The uploaded file is empty.")
    if len(file_bytes) > app_config.MAX_UPLOAD_SIZE_BYTES:
        raise ImportErrorBase(
            f"File exceeds the {app_config.MAX_UPLOAD_MB} MB limit.",
            413,
        )

    # Validate workbook structure early (reject corrupted/encrypted files clearly)
    if ext == ".xlsx":
        try:
            wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
            sheets = list(wb.sheetnames)
            wb.close()
        except Exception as exc:
            msg = str(exc).lower()
            if "encrypt" in msg or "password" in msg:
                raise ImportErrorBase(
                    "This Excel file is password-protected or encrypted. "
                    "Remove password protection and upload again."
                ) from exc
            raise ImportErrorBase(
                "Could not read the Excel file. It may be corrupted or not a valid .xlsx workbook."
            ) from exc
        if not sheets:
            raise ImportErrorBase("This Excel workbook contains no worksheets.")
    else:
        try:
            file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                file_bytes.decode("latin-1")
            except UnicodeDecodeError as exc:
                raise ImportErrorBase("Could not decode CSV text encoding.") from exc
        sheets = ["CSV Data"]

    STAGING_DIR.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    data_path = STAGING_DIR / f"{token}{ext}"
    meta_path = STAGING_DIR / f"{token}.json"
    data_path.write_bytes(file_bytes)
    meta_path.write_text(
        json.dumps({"filename": Path(filename).name, "ext": ext, "sheets": sheets}),
        encoding="utf-8",
    )

    return {
        "token": token,
        "filename": Path(filename).name,
        "ext": ext,
        "sheets": sheets,
    }


def _load_staged(token: str) -> tuple[dict, bytes]:
    if not token or not re.fullmatch(r"[a-f0-9]{32}", token):
        raise ImportErrorBase("Invalid or expired upload session token.", 404)
    meta_path = STAGING_DIR / f"{token}.json"
    if not meta_path.is_file():
        raise ImportErrorBase("Upload session expired. Please upload the file again.", 404)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    data_path = STAGING_DIR / f"{token}{meta['ext']}"
    if not data_path.is_file():
        raise ImportErrorBase("Uploaded file is no longer available. Please upload again.", 404)
    return meta, data_path.read_bytes()


def delete_staged(token: str) -> None:
    if not token or not re.fullmatch(r"[a-f0-9]{32}", token):
        return
    meta_path = STAGING_DIR / f"{token}.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            (STAGING_DIR / f"{token}{meta['ext']}").unlink(missing_ok=True)
        except Exception:
            pass
        meta_path.unlink(missing_ok=True)


def _read_sheet_rows(meta: dict, file_bytes: bytes, sheet_name: str | None) -> list[list[str]]:
    if meta["ext"] == ".xlsx":
        wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        try:
            target = sheet_name if sheet_name and sheet_name in wb.sheetnames else wb.sheetnames[0]
            ws = wb[target]
            rows = []
            for row in ws.iter_rows(values_only=True):
                rows.append([_cell_to_text(v) for v in row])
            return rows
        finally:
            wb.close()
    else:
        try:
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = file_bytes.decode("latin-1")
        reader = csv.reader(io.StringIO(text))
        return [[_cell_to_text(v) for v in row] for row in reader]


def suggest_mapping(headers: list[str]) -> dict[str, int | None]:
    """Return best-guess column index for each target field."""
    normalized = [_normalize_header(h) for h in headers]
    mapping = {}
    used_indices = set()
    for field, aliases in FIELD_ALIASES.items():
        match_idx = None
        # First pass: exact normalized match
        for alias in aliases:
            for idx, norm in enumerate(normalized):
                if idx in used_indices:
                    continue
                if norm == alias:
                    match_idx = idx
                    break
            if match_idx is not None:
                break
        # Second pass: gentle substring match for name/email/event if exact missed
        if match_idx is None and field in ("name", "email", "event_name", "course"):
            for alias in aliases:
                if len(alias) < 4:
                    continue
                for idx, norm in enumerate(normalized):
                    if idx in used_indices:
                        continue
                    if alias in norm:
                        match_idx = idx
                        break
                if match_idx is not None:
                    break
        mapping[field] = match_idx
        if match_idx is not None:
            used_indices.add(match_idx)
    return mapping


def _detect_header_row(rows: list[list[str]]) -> int:
    """Return 0-based index of the most likely header row within first 10 rows."""
    best_idx = 0
    best_score = -1
    limit = min(len(rows), 10)
    for idx in range(limit):
        row = rows[idx]
        non_empty = [c for c in row if c]
        if len(non_empty) < 2:
            continue
        suggested = suggest_mapping(row)
        score = sum(1 for v in suggested.values() if v is not None) * 3
        if suggested.get("name") is not None:
            score += 5
        if suggested.get("email") is not None:
            score += 5
        score += min(len(non_empty), 10)
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def inspect_sheet(token: str, sheet_name: str | None = None, header_row_index: int | None = None) -> dict:
    """Return headers, preview rows, total rows, and auto-suggested column mapping."""
    meta, file_bytes = _load_staged(token)
    rows = _read_sheet_rows(meta, file_bytes, sheet_name)
    if not rows:
        raise ImportErrorBase("The selected worksheet is empty.")

    active_sheet = sheet_name if sheet_name and sheet_name in meta["sheets"] else meta["sheets"][0]
    if header_row_index is None:
        hdr_idx = _detect_header_row(rows)
    else:
        hdr_idx = max(0, min(int(header_row_index), len(rows) - 1))

    raw_headers = rows[hdr_idx]
    max_cols = max((len(r) for r in rows[hdr_idx:hdr_idx + 20]), default=len(raw_headers))
    headers = [
        raw_headers[i] if i < len(raw_headers) and raw_headers[i] else f"Column {i + 1}"
        for i in range(max_cols)
    ]

    data_rows = [r for r in rows[hdr_idx + 1:] if any(c for c in r)]
    preview = [
        [r[i] if i < len(r) else "" for i in range(max_cols)]
        for r in data_rows[:12]
    ]

    return {
        "token": token,
        "filename": meta["filename"],
        "sheets": meta["sheets"],
        "active_sheet": active_sheet,
        "header_row_number": hdr_idx + 1,  # 1-indexed for UI display
        "headers": headers,
        "preview_rows": preview,
        "total_data_rows": len(data_rows),
        "suggested_mapping": suggest_mapping(headers),
        "target_fields": TARGET_FIELDS,
    }


def extract_and_validate_records(
    token: str,
    sheet_name: str | None,
    header_row_number: int,
    mapping: dict,
    custom_placeholders: list | None = None,
) -> dict:
    """Apply manual mapping + custom placeholder columns and return validated rows."""
    meta, file_bytes = _load_staged(token)
    rows = _read_sheet_rows(meta, file_bytes, sheet_name)
    if not rows:
        raise ImportErrorBase("The selected worksheet is empty.")

    hdr_idx = max(0, min(int(header_row_number) - 1, len(rows) - 1))
    headers = rows[hdr_idx]
    data_rows = rows[hdr_idx + 1:]

    name_col = mapping.get("name")
    if name_col is None or name_col == "":
        raise ImportErrorBase("Please map a column to Participant / Student Name before continuing.")

    def _get_col(row, key):
        idx = mapping.get(key)
        if idx is None or idx == "":
            return ""
        idx = int(idx)
        return row[idx].strip() if idx < len(row) and row[idx] else ""

    custom_defs = []
    for item in custom_placeholders or []:
        if isinstance(item, dict) and item.get("placeholder") and item.get("column_index") not in (None, ""):
            ph = re.sub(r"[^A-Za-z0-9_]+", "_", str(item["placeholder"]).strip().upper()).strip("_")
            if ph:
                custom_defs.append((ph, int(item["column_index"])))

    records = []
    seen_emails = set()
    empty_rows = 0
    missing_names = 0
    invalid_emails = 0
    duplicate_emails = 0

    for offset, row in enumerate(data_rows):
        source_row = hdr_idx + 2 + offset
        if not any(c for c in row):
            empty_rows += 1
            continue

        name = _get_col(row, "name")
        email = _get_col(row, "email")
        course = _get_col(row, "course")
        event_name = _get_col(row, "event_name")

        issues = []
        if not name:
            missing_names += 1
            issues.append("Participant name is required.")
        if email:
            if not EMAIL_PATTERN.fullmatch(email):
                invalid_emails += 1
                issues.append("Invalid email format.")
            key = email.casefold()
            if key in seen_emails:
                duplicate_emails += 1
                issues.append("Duplicate email in this file.")
            seen_emails.add(key)

        details = {}
        for field in (
            "event_name", "issue_date", "organization_name", "college_name",
            "prn", "department", "academic_year", "venue",
            "certificate_heading", "certificate_subheading", "certificate_description",
        ):
            val = _get_col(row, field)
            if val:
                details[field] = val

        custom_values = {}
        for ph, c_idx in custom_defs:
            custom_values[ph] = row[c_idx].strip() if c_idx < len(row) and row[c_idx] else ""
        if custom_values:
            details["custom_fields_json"] = json.dumps(custom_values, ensure_ascii=False)

        records.append({
            "source_row": source_row,
            "name": name,
            "email": email,
            "course": course or event_name,
            "certificate_details": details,
            "custom_fields": custom_values,
            "issues": issues,
        })

    if not records:
        raise ImportErrorBase("No non-empty data rows were found below the selected header row.")

    return {
        "filename": meta["filename"],
        "active_sheet": sheet_name or meta["sheets"][0],
        "headers": headers,
        "records": records,
        "summary": {
            "total_rows": len(records),
            "empty_rows": empty_rows,
            "missing_names": missing_names,
            "invalid_emails": invalid_emails,
            "duplicate_emails": duplicate_emails,
            "rows_with_issues": sum(1 for r in records if r["issues"]),
        },
    }
