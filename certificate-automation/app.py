
from pathlib import Path
from datetime import date, datetime
from io import BytesIO
import hashlib
import os
import re
import threading
import uuid
import zipfile

from flask import Flask, g, jsonify, request, send_file, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
from openpyxl import Workbook, load_workbook

import app_config
import auth_middleware
import certificate_service
import email_distribution
import event_manager_bridge
import universal_import
from email_service import email_credentials_configured

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = app_config.MAX_UPLOAD_SIZE_BYTES
app.config["AUTH_REQUIRED"] = app_config.AUTH_REQUIRED
app.config["JWT_SECRET_KEY"] = app_config.JWT_SECRET_KEY
app.config["AUTH_COOKIE_NAME"] = app_config.AUTH_COOKIE_NAME
CORS(
    app,
    origins=app_config.CORS_ORIGINS,
    supports_credentials=(app_config.CORS_ORIGINS != "*"),
    expose_headers=[
        "Content-Disposition",
        "X-Certificates-Generated",
        "X-Certificates-Skipped",
    ],
)

def _validate_runtime_secrets() -> None:
    """Fail closed at startup in production when required runtime secrets are missing."""
    if not app_config.ENFORCE_RUNTIME_SECRETS:
        return

    missing = []
    too_short = []
    if app_config.AUTH_REQUIRED:
        jwt_secret = (app_config.JWT_SECRET_KEY or "").strip()
        if not jwt_secret:
            missing.append("JWT_SECRET_KEY")
        elif len(jwt_secret) < 16:
            too_short.append("JWT_SECRET_KEY")
    if app_config.EVENT_MANAGER_API_URL:
        api_key = (app_config.CERTIFICATE_API_KEY or "").strip()
        if not api_key:
            missing.append("CERTIFICATE_API_KEY")
        elif len(api_key) < 16:
            too_short.append("CERTIFICATE_API_KEY")

    if missing or too_short:
        parts = []
        if missing:
            parts.append(f"Missing required runtime secret(s): {', '.join(missing)}")
        if too_short:
            parts.append(f"Secret(s) must be at least 16 characters: {', '.join(too_short)}")
        raise RuntimeError(
            "Certificate Automation refused to start due to insecure runtime configuration. "
            + "; ".join(parts)
            + ". Set these as Runtime Environment Variables in Coolify or your root .env."
        )


_validate_runtime_secrets()
auth_middleware.install_auth_guard(app)


@app.errorhandler(413)
def handle_file_too_large(_error):
    return jsonify({
        "error": f"Uploaded file is too large. Maximum size is {app_config.MAX_UPLOAD_MB} MB."
    }), 413


@app.before_request
def initialize_distribution_storage():
    email_distribution.initialize_database(DISTRIBUTION_DB_PATH)


BASE_DIR = app_config.BASE_DIR
TEMPLATE_DIR = app_config.TEMPLATE_DIR
ASSETS_DIR = app_config.ASSETS_DIR
CONFIG_DIR = app_config.CONFIG_DIR
SIGNATURES_DIR = app_config.SIGNATURES_DIR
SIGNATORIES_FILE = app_config.SIGNATORIES_FILE
TEMPLATE_SETTINGS_FILE = app_config.TEMPLATE_SETTINGS_FILE
STUDENT_LIST_FILES_DIR = app_config.STUDENT_LIST_FILES_DIR
GENERATED_CERTIFICATE_DIRECTORY = app_config.GENERATED_PDF_DIR
DISTRIBUTION_DB_PATH = app_config.DISTRIBUTION_DB_PATH

ALLOWED_SIGNATURE_EXTENSIONS = app_config.ALLOWED_SIGNATURE_EXTENSIONS
ALLOWED_EXCEL_EXTENSIONS = app_config.ALLOWED_EXCEL_EXTENSIONS
MAX_SIGNATURE_SIZE = app_config.MAX_SIGNATURE_SIZE_BYTES

DEFAULT_SIGNATORIES = app_config.DEFAULT_SIGNATORIES
DEFAULT_TEMPLATE_SETTINGS = app_config.DEFAULT_TEMPLATE_SETTINGS

CONFIG_DIR.mkdir(parents=True, exist_ok=True)
SIGNATURES_DIR.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------
# JSON SETTINGS HELPERS
# --------------------------------------------------

def load_json_settings(file_path, defaults):
    return app_config.load_json_settings(file_path, defaults)


def save_json_settings(file_path, data):
    app_config.save_json_settings(file_path, data)
    app.logger.info("Settings saved to: %s", file_path)


# --------------------------------------------------
# SIGNATORY HELPERS
# --------------------------------------------------

def load_signatories():
    return app_config.load_signatories(SIGNATORIES_FILE)


def save_signatory_data(signatories):
    app_config.save_signatories(signatories, SIGNATORIES_FILE)
    app.logger.info("Signatories saved to: %s", SIGNATORIES_FILE)


def get_signature_extension(filename):
    return Path(secure_filename(filename)).suffix.lower()


# --------------------------------------------------
# HOME AND HEALTH
# --------------------------------------------------

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "message": "Certificate Automation API is running!"
    })


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "success",
        "message": "Backend connected successfully",
    })


# --------------------------------------------------
# SIGNATORY SETTINGS
# --------------------------------------------------

@app.route("/api/settings/signatories", methods=["GET"])
def get_signatories():
    return jsonify({
        "signatories": load_signatories()
    })


@app.route("/api/settings/signatories", methods=["PUT"])
def save_signatories():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid settings data"}), 400

    signatories = data.get("signatories")

    if not isinstance(signatories, list) or len(signatories) != 3:
        return jsonify({
            "error": "Please provide exactly three signatories."
        }), 400

    existing_signatories = load_signatories()
    cleaned = []

    for index, person in enumerate(signatories):
        if not isinstance(person, dict):
            return jsonify({"error": "Invalid signatory entry."}), 400

        name = person.get("name")
        role = person.get("role")

        if not isinstance(name, str) or not isinstance(role, str):
            return jsonify({
                "error": "Names and roles must be text."
            }), 400

        name = name.strip()
        role = role.strip()

        if not name or not role:
            return jsonify({
                "error": "Every name and role must be filled in."
            }), 400

        if len(name) > 120 or len(role) > 120:
            return jsonify({
                "error": "Names and roles must be under 120 characters."
            }), 400

        # Preserve the existing signature when names and roles are edited.
        existing_signature = existing_signatories[index].get("signature")

        cleaned.append({
            "name": name,
            "role": role,
            "signature": existing_signature,
        })

    try:
        save_signatory_data(cleaned)

    except OSError:
        app.logger.exception("Could not save signatory settings")
        return jsonify({"error": "Could not save settings."}), 500

    return jsonify({
        "message": "Signatory settings saved successfully.",
        "signatories": cleaned,
    })


# --------------------------------------------------
# SIGNATURE IMAGE UPLOAD
# --------------------------------------------------

@app.route(
    "/api/settings/signatories/<int:signatory_id>/signature",
    methods=["POST"],
)
def upload_signature(signatory_id):

    if signatory_id not in (1, 2, 3):
        return jsonify({
            "error": "Invalid signatory ID."
        }), 400

    if "signature" not in request.files:
        return jsonify({
            "error": "Please select a signature image."
        }), 400

    file = request.files["signature"]

    if not file.filename:
        return jsonify({
            "error": "No file selected."
        }), 400

    extension = get_signature_extension(file.filename)

    if extension not in ALLOWED_SIGNATURE_EXTENSIONS:
        return jsonify({
            "error": "Only PNG, JPG and JPEG images are allowed."
        }), 400

    # Read at most 2 MB + 1 byte to enforce the size limit.
    image_data = file.stream.read(MAX_SIGNATURE_SIZE + 1)

    if not image_data:
        return jsonify({
            "error": "The uploaded image is empty."
        }), 400

    if len(image_data) > MAX_SIGNATURE_SIZE:
        return jsonify({
            "error": "Signature image must be 2 MB or smaller."
        }), 400

    # Check the actual image file format, not just its extension.
    valid_png = (
        extension == ".png"
        and image_data.startswith(b"\x89PNG\r\n\x1a\n")
    )

    valid_jpeg = (
        extension in {".jpg", ".jpeg"}
        and image_data.startswith(b"\xff\xd8\xff")
    )

    if not (valid_png or valid_jpeg):
        return jsonify({
            "error": "The file content does not match its image extension."
        }), 400

    signatories = load_signatories()
    old_signature_url = signatories[signatory_id - 1].get("signature")
    old_filename = (
        Path(old_signature_url.split("?", 1)[0]).name
        if isinstance(old_signature_url, str) and old_signature_url.strip()
        else ""
    )

    # Use a unique dynamic filename per upload so replacements never serve stale cache.
    filename = f"signatory_{signatory_id}_{uuid.uuid4().hex[:10]}{extension}"
    file_path = SIGNATURES_DIR / filename
    temp_path = SIGNATURES_DIR / f".{filename}.uploading"

    try:
        SIGNATURES_DIR.mkdir(parents=True, exist_ok=True)
        temp_path.write_bytes(image_data)
        os.replace(temp_path, file_path)

        if not file_path.is_file() or file_path.stat().st_size != len(image_data):
            raise OSError("Saved signature image verification failed.")

        signature_url = f"/api/signatures/{filename}"
        signatories[signatory_id - 1]["signature"] = signature_url
        save_signatory_data(signatories)

    except OSError:
        app.logger.exception("Signature upload failed")
        temp_path.unlink(missing_ok=True)
        file_path.unlink(missing_ok=True)
        return jsonify({
            "error": "Could not save the signature image."
        }), 500

    # Remove the previously referenced file only after the new image and settings are saved.
    if old_filename and old_filename != filename:
        old_path = (SIGNATURES_DIR / old_filename).resolve()
        if old_path.parent == SIGNATURES_DIR.resolve() and old_path.is_file():
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                app.logger.warning("Could not remove old signature file: %s", old_path)

    return jsonify({
        "message": "Signature uploaded successfully.",
        "signatory_id": signatory_id,
        "signature": signature_url,
        "signatories": signatories,
    })


# --------------------------------------------------
# REMOVE SIGNATORY SIGNATURE IMAGE
# --------------------------------------------------

@app.route(
    "/api/settings/signatories/<int:signatory_id>/signature",
    methods=["DELETE"],
)
def delete_signature(signatory_id):
    if signatory_id not in (1, 2, 3):
        return jsonify({"error": "Invalid signatory ID."}), 400

    signatories = load_signatories()
    old_signature_url = signatories[signatory_id - 1].get("signature")
    old_filename = (
        Path(old_signature_url.split("?", 1)[0]).name
        if isinstance(old_signature_url, str) and old_signature_url.strip()
        else ""
    )

    signatories[signatory_id - 1]["signature"] = None
    try:
        save_signatory_data(signatories)
    except OSError:
        app.logger.exception("Could not clear signature setting")
        return jsonify({"error": "Could not remove the signature."}), 500

    if old_filename:
        old_path = (SIGNATURES_DIR / old_filename).resolve()
        if old_path.parent == SIGNATURES_DIR.resolve() and old_path.is_file():
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                app.logger.warning("Could not delete signature file: %s", old_path)

    return jsonify({
        "message": "Signature removed.",
        "signatory_id": signatory_id,
        "signatories": signatories,
    })


# --------------------------------------------------
# SERVE UPLOADED SIGNATURE IMAGES
# --------------------------------------------------

@app.route("/api/signatures/<path:filename>", methods=["GET"])
def get_signature(filename):
    if Path(filename).name != filename or not filename:
        return jsonify({"error": "Signature image not found."}), 404
    resolved_path = (SIGNATURES_DIR / filename).resolve()
    if resolved_path.parent != SIGNATURES_DIR.resolve() or not resolved_path.is_file():
        return jsonify({"error": "Signature image not found."}), 404
    response = send_from_directory(
        str(SIGNATURES_DIR.resolve()),
        filename,
        max_age=0,
    )
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response


# --------------------------------------------------
# CERTIFICATE TEMPLATE SETTINGS
# --------------------------------------------------

@app.route("/api/settings/template", methods=["GET"])
def get_template_settings():
    return jsonify({
        "settings": load_json_settings(
            TEMPLATE_SETTINGS_FILE,
            DEFAULT_TEMPLATE_SETTINGS,
        )
    })


@app.route("/api/settings/template", methods=["PUT"])
def save_template_settings():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid template settings."}), 400

    submitted = data.get("settings")

    if not isinstance(submitted, dict):
        return jsonify({
            "error": "Please provide template settings."
        }), 400

    existing = load_json_settings(
        TEMPLATE_SETTINGS_FILE,
        DEFAULT_TEMPLATE_SETTINGS,
    )
    optional_keys = {
        "foundation_name",
        "established_year",
        "primary_color",
        "border_color",
        "text_color",
        "bg_color",
        "font_family",
        "heading_size",
        "name_size",
        "text_align",
        "border_style",
        "logo_filename",
        "background_filename",
    }
    cleaned = {}

    for key in DEFAULT_TEMPLATE_SETTINGS:
        if key in optional_keys and key not in submitted:
            cleaned[key] = existing[key]
            continue

        value = submitted.get(key)

        if not isinstance(value, str):
            return jsonify({
                "error": f"Invalid value for {key}."
            }), 400

        value = value.strip()

        if not value and key != "background_filename":
            return jsonify({
                "error": f"{key.replace('_', ' ').title()} cannot be empty."
            }), 400

        if len(value) > 500:
            return jsonify({
                "error": f"{key.replace('_', ' ').title()} is too long."
            }), 400

        cleaned[key] = value

    try:
        save_json_settings(TEMPLATE_SETTINGS_FILE, cleaned)

    except OSError:
        app.logger.exception("Could not save template settings")
        return jsonify({
            "error": "Could not save template settings."
        }), 500

    return jsonify({
        "message": "Template settings saved successfully.",
        "settings": cleaned,
    })


# --------------------------------------------------
# ORIGINAL CERTIFICATE HTML
# --------------------------------------------------

@app.route("/api/certificate-template", methods=["GET"])
def certificate_template():
    template_file = TEMPLATE_DIR / "certificate.html"

    if not template_file.is_file():
        return jsonify({
            "error": "templates/certificate.html was not found"
        }), 404

    return send_from_directory(
        str(TEMPLATE_DIR),
        "certificate.html",
        mimetype="text/html",
    )


# --------------------------------------------------
# CERTIFICATE IMAGES AND ASSETS
# --------------------------------------------------

@app.route("/api/certificate-assets/<path:filename>", methods=["GET"])
def certificate_assets(filename):
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        return jsonify({"error": "Asset not found."}), 404
    uploaded_dir = app_config.UPLOADED_ASSETS_DIR.resolve()
    uploaded_candidate = (uploaded_dir / safe_name).resolve()
    if uploaded_candidate.parent == uploaded_dir and uploaded_candidate.is_file():
        return send_from_directory(str(uploaded_dir), safe_name)
    return send_from_directory(str(ASSETS_DIR), safe_name)


# --------------------------------------------------
# EXCEL STUDENT UPLOAD
# --------------------------------------------------

_STUDENT_COLUMN_ALIASES = {
    "name": ("student_name", "name", "full_name", "participant_name"),
    "email": ("student_email", "email", "email_address", "college_email", "student_mail"),
    "course": ("course", "course_name", "course_title"),
    "event_name": ("event_name", "event", "event_title"),
    "certificate_heading": ("certificate_heading", "heading"),
    "certificate_subheading": ("certificate_subheading", "subheading"),
    "certificate_description": ("certificate_description", "description"),
    "organization_name": ("organization_name", "organization", "organizer", "organiser"),
    "college_name": ("college_name", "institution_name"),
    "issue_date": ("issue_date", "certificate_date", "event_date", "date"),
    "prn": ("prn", "prn_student_id", "student_id", "roll_no"),
    "department": ("department", "dept"),
    "academic_year": ("academic_year", "academic_year_class", "year", "class"),
    "venue": ("venue", "location"),
}
_CANONICAL_STUDENT_HEADERS = {
    "name": "Student Name",
    "email": "Student Email",
    "course": "Course Name",
    "event_name": "Event Name",
    "certificate_heading": "Certificate Heading",
    "certificate_subheading": "Certificate Subheading",
    "certificate_description": "Certificate Description",
    "organization_name": "Organization Name",
    "college_name": "College Name",
    "issue_date": "Issue Date",
    "prn": "PRN",
    "department": "Department",
    "academic_year": "Academic Year",
    "venue": "Venue",
}
_EMAIL_ADDRESS_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _analyze_student_workbook(file_bytes):
    workbook = load_workbook(
        BytesIO(file_bytes),
        read_only=True,
        data_only=True,
    )
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)

        # Auto-detect the header row within the first 10 rows so Event Manager
        # participant exports (which place a title banner on rows 1-3 and
        # headers on row 5) upload seamlessly alongside standard workbooks.
        def _build_column_map(candidate_row):
            cmap = {}
            for idx, val in enumerate(candidate_row):
                if val is not None:
                    norm_key = re.sub(
                        r"[^a-z0-9]+",
                        "_",
                        str(val).strip().lower(),
                    ).strip("_")
                    cmap.setdefault(norm_key, idx)
            return cmap

        def _select_columns(cmap):
            return {
                field: next(
                    (cmap[alias] for alias in aliases if alias in cmap),
                    None,
                )
                for field, aliases in _STUDENT_COLUMN_ALIASES.items()
            }

        first_row = next(rows, None)
        if not first_row:
            raise ValueError("The Excel file is empty.")

        headers = first_row
        column_map = _build_column_map(headers)
        selected_columns = _select_columns(column_map)
        data_start_row = 2

        if selected_columns["name"] is None or selected_columns["email"] is None:
            scanned = 1
            for candidate in rows:
                scanned += 1
                cand_map = _build_column_map(candidate)
                cand_selected = _select_columns(cand_map)
                if cand_selected["name"] is not None and cand_selected["email"] is not None:
                    headers = candidate
                    column_map = cand_map
                    selected_columns = cand_selected
                    data_start_row = scanned + 1
                    break
                if scanned >= 10:
                    break

        if selected_columns["name"] is None or selected_columns["email"] is None:
            raise ValueError(
                "Excel must contain Student Name and Student Email columns."
            )

        output_headers = []
        for index, value in enumerate(headers):
            if value is None or not str(value).strip():
                label = f"Column {index + 1}"
            else:
                normalized = re.sub(
                    r"[\s_-]+",
                    " ",
                    str(value).strip(),
                )
                matched_field = next(
                    (
                        field
                        for field, aliases in _STUDENT_COLUMN_ALIASES.items()
                        if re.sub(
                            r"[^a-z0-9]+", "_", str(value).strip().lower()
                        ).strip("_") in aliases
                    ),
                    None,
                )
                label = (
                    _CANONICAL_STUDENT_HEADERS[matched_field]
                    if matched_field
                    else normalized.title()
                )
            if label in output_headers:
                label = f"{label} {index + 1}"
            output_headers.append(label)

        def cell_text(row, index, date_value=False):
            if index is None or index >= len(row) or row[index] is None:
                return ""
            value = row[index]
            if date_value and isinstance(value, datetime):
                return value.date().isoformat()
            if date_value and isinstance(value, date):
                return value.isoformat()
            return str(value).strip()

        students = []
        formatted_rows = [output_headers]
        seen_emails = set()
        validation = {
            "empty_rows": 0,
            "invalid_rows": [],
            "duplicate_emails": 0,
            "invalid_emails": 0,
            "missing_names": 0,
            "missing_emails": 0,
        }
        preview_rows = []
        for source_row, row in enumerate(rows, start=data_start_row):
            cleaned_row = [
                value.strip() if isinstance(value, str) else value
                for value in row
            ]
            if all(
                value is None or (isinstance(value, str) and not value.strip())
                for value in row
            ):
                validation["empty_rows"] += 1
                continue
            if len(cleaned_row) < len(headers):
                cleaned_row.extend([None] * (len(headers) - len(cleaned_row)))
            formatted_rows.append(cleaned_row)

            name = cell_text(row, selected_columns["name"])
            email = cell_text(row, selected_columns["email"])
            normalized_email = email.casefold()
            issues = []
            if not name:
                validation["missing_names"] += 1
                issues.append("Student name is required.")
            if not email:
                validation["missing_emails"] += 1
                issues.append("Student email address is required.")
            elif not _EMAIL_ADDRESS_PATTERN.fullmatch(email):
                validation["invalid_emails"] += 1
                issues.append("Invalid student email address.")
            duplicate = bool(normalized_email and normalized_email in seen_emails)
            if normalized_email:
                if duplicate:
                    validation["duplicate_emails"] += 1
                    issues.append("Duplicate email address in this workbook.")
                seen_emails.add(normalized_email)

            details = {
                field: cell_text(row, index, field == "issue_date")
                for field, index in selected_columns.items()
                if field not in {"name", "email", "course"} and index is not None
            }
            blocking_issue = next(
                (
                    issue
                    for issue in issues
                    if issue != "Invalid student email address."
                ),
                "",
            )
            students.append({
                "name": name,
                "original_name": str(
                    row[selected_columns["name"]]
                    if selected_columns["name"] < len(row)
                    and row[selected_columns["name"]] is not None
                    else ""
                ),
                "email": email,
                "course": cell_text(row, selected_columns["course"]),
                "certificate_details": details,
                "source_row": source_row,
                "validation_error": blocking_issue,
            })
            if issues:
                validation["invalid_rows"].append({
                    "row": source_row,
                    "name": name,
                    "email": email,
                    "issues": issues,
                })
            if len(preview_rows) < 30:
                preview_rows.append({
                    "row": source_row,
                    "name": name,
                    "email": email,
                    "issues": issues,
                })

        if not students:
            raise ValueError(
                "The Excel file contains no student rows."
            )

        formatted_workbook = Workbook(write_only=True)
        formatted_sheet = formatted_workbook.create_sheet(title="Students")
        for row in formatted_rows:
            formatted_sheet.append(row)
        formatted_bytes = BytesIO()
        formatted_workbook.save(formatted_bytes)
        formatted_workbook.close()
        return {
            "students": students,
            "validation": validation,
            "formatted_workbook": formatted_bytes.getvalue(),
            "preview_rows": preview_rows,
        }
    finally:
        workbook.close()


@app.route("/api/students/upload", methods=["POST"])
def upload_students():
    if "file" not in request.files:
        return jsonify({"error": "Please select an Excel file"}), 400

    file = request.files["file"]

    if not file.filename:
        return jsonify({"error": "No file selected"}), 400

    if Path(file.filename).suffix.lower() not in ALLOWED_EXCEL_EXTENSIONS:
        return jsonify({"error": "Please upload an .xlsx file"}), 400

    source_path = None

    try:
        file_bytes = file.read()
        analysis = _analyze_student_workbook(file_bytes)
        students = analysis["students"]

        filename = secure_filename(file.filename) or "student-workbook.xlsx"
        list_id = uuid.uuid4().hex
        source_hash = hashlib.sha256(file_bytes).hexdigest()
        STUDENT_LIST_FILES_DIR.mkdir(parents=True, exist_ok=True)
        source_path = STUDENT_LIST_FILES_DIR / f"{list_id}.xlsx"
        temporary_path = STUDENT_LIST_FILES_DIR / f"{list_id}.uploading"
        temporary_path.write_bytes(file_bytes)
        os.replace(temporary_path, source_path)
        try:
            saved = email_distribution.create_student_list(
                students,
                filename,
                str(source_path),
                DISTRIBUTION_DB_PATH,
                list_id,
                source_hash,
            )
        except Exception:
            source_path.unlink(missing_ok=True)
            raise

        if saved["reused_existing"]:
            source_path.unlink(missing_ok=True)

        return jsonify({
            "message": "Excel file read successfully",
            "total_students": len(saved["students"]),
            "students": saved["students"],
            "filename": saved["filename"],
            "list": saved["list"],
            "validation": analysis["validation"],
            "reused_existing": saved["reused_existing"],
        })

    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except Exception:
        app.logger.exception("Excel upload failed")

        return jsonify({
            "error": "Could not read the Excel file. Check its format."
        }), 400


def _student_list_workbook_path(list_id):
    source_path = email_distribution.get_student_list_source_path(
        list_id,
        DISTRIBUTION_DB_PATH,
    )
    if not source_path:
        raise email_distribution.DistributionError(
            "The original workbook is not available.", 404
        )
    resolved_path = Path(source_path).resolve()
    if (
        resolved_path.parent != STUDENT_LIST_FILES_DIR.resolve()
        or not resolved_path.is_file()
    ):
        raise email_distribution.DistributionError(
            "The original workbook is not available.", 404
        )
    return resolved_path


@app.route("/api/student-lists/<list_id>/format-preview", methods=["GET"])
def preview_student_list_format(list_id):
    try:
        source_path = _student_list_workbook_path(list_id)
        analysis = _analyze_student_workbook(source_path.read_bytes())
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    except Exception:
        app.logger.exception("Could not preview workbook formatting for %s", list_id)
        return jsonify({"error": "Could not preview this workbook."}), 400
    return jsonify({
        "rows": analysis["preview_rows"],
        "total_rows": len(analysis["students"]),
        "validation": analysis["validation"],
    })


@app.route("/api/student-lists/<list_id>/formatted-workbook", methods=["GET"])
def download_formatted_student_list(list_id):
    try:
        source_path = _student_list_workbook_path(list_id)
        analysis = _analyze_student_workbook(source_path.read_bytes())
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    except Exception:
        app.logger.exception("Could not format workbook for %s", list_id)
        return jsonify({"error": "Could not format this workbook."}), 400

    formatted_name = f"formatted-{source_path.stem}.xlsx"
    return send_file(
        BytesIO(analysis["formatted_workbook"]),
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        as_attachment=True,
        download_name=formatted_name,
    )


# --------------------------------------------------
# STUDENT ROSTER AND EMAIL DISTRIBUTION
# --------------------------------------------------

@app.route("/api/students", methods=["GET"])
def get_students():
    try:
        include_inactive = request.args.get(
            "include_inactive", ""
        ).casefold() in {"1", "true", "yes"}
        return jsonify(
            email_distribution.get_students(
                DISTRIBUTION_DB_PATH,
                request.args.get("list_id"),
                include_inactive,
            )
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code


@app.route("/api/student-lists", methods=["GET"])
def get_student_lists():
    return jsonify(email_distribution.get_student_lists(DISTRIBUTION_DB_PATH))


@app.route("/api/student-lists/active", methods=["PUT"])
def select_active_student_list():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("list_id"), str):
        return jsonify({"error": "A student list must be selected."}), 400
    try:
        selected = email_distribution.set_active_student_list(
            data["list_id"],
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    return jsonify(selected)


@app.route("/api/student-lists/<list_id>", methods=["DELETE"])
def remove_student_list(list_id):
    try:
        result = email_distribution.delete_student_list(
            list_id,
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    source_path = Path(result["source_path"]).resolve() if result["source_path"] else None
    upload_directory = STUDENT_LIST_FILES_DIR.resolve()
    if source_path and source_path.parent == upload_directory:
        try:
            source_path.unlink(missing_ok=True)
        except OSError:
            app.logger.exception("Could not remove source workbook for list %s", list_id)
            return jsonify({
                "error": "The list was removed, but its source workbook could not be deleted."
            }), 500
    return jsonify({
        "message": "Student list deleted.",
        "active_list_id": result["active_list_id"],
    })


@app.route("/api/student-lists/<list_id>/students/<student_id>", methods=["PUT"])
def edit_student(list_id, student_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid student update."}), 400
    try:
        student = email_distribution.update_student(
            student_id,
            list_id,
            data,
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    return jsonify({"student": student})


@app.route("/api/student-lists/<list_id>/students/remove", methods=["POST"])
def remove_students_from_active_list(list_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid student removal request."}), 400
    try:
        roster = email_distribution.remove_students(
            list_id,
            data.get("student_ids"),
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    return jsonify(roster)


@app.route("/api/student-lists/<list_id>/details", methods=["PUT"])
def apply_list_certificate_details(list_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid certificate details update."}), 400
    try:
        roster = email_distribution.update_student_list_details(
            list_id,
            data.get("fields"),
            data.get("student_ids"),
            data.get("apply_to_all", False),
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    return jsonify(roster)


@app.route("/api/email/status", methods=["GET"])
def get_email_status():
    configured = email_credentials_configured()
    return jsonify({
        "configured": configured,
        "configuration_message": (
            ""
            if configured
            else (
                "Configure EMAIL_ADDRESS and EMAIL_APP_PASSWORD in the "
                "project-root .env file, then restart Flask."
            )
        ),
    })


@app.route("/api/email/template", methods=["GET"])
def get_email_template():
    return jsonify({
        "template": email_distribution.get_email_template(
            DISTRIBUTION_DB_PATH
        ),
        "email_configured": email_credentials_configured(),
    })


@app.route("/api/email/template", methods=["PUT"])
def save_email_template():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid email template data."}), 400

    try:
        template = email_distribution.save_email_template(
            data.get("subject"),
            data.get("body"),
            DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    return jsonify({"template": template})


@app.route("/api/email/history", methods=["GET"])
def get_email_history():
    try:
        limit = int(request.args.get("limit", "100"))
    except ValueError:
        return jsonify({"error": "History limit must be a number."}), 400

    return jsonify({
        "history": email_distribution.get_email_history(
            limit,
            DISTRIBUTION_DB_PATH,
            request.args.get("list_id"),
        )
    })


@app.route("/api/email/history/<int:history_id>/certificate", methods=["GET"])
def download_history_certificate(history_id):
    history = email_distribution.get_email_history_item(
        history_id,
        DISTRIBUTION_DB_PATH,
    )
    if not history or not history["pdf_filename"]:
        return jsonify({"error": "The certificate PDF is not available."}), 404
    filename = history["pdf_filename"]
    if Path(filename).name != filename or not re.fullmatch(
        r"history-\d+\.pdf", filename
    ):
        app.logger.error("Invalid certificate PDF reference for history %s", history_id)
        return jsonify({"error": "The certificate PDF is not available."}), 404
    pdf_path = (email_distribution.PDF_HISTORY_DIR / filename).resolve()
    if (
        pdf_path.parent != email_distribution.PDF_HISTORY_DIR.resolve()
        or not pdf_path.is_file()
    ):
        return jsonify({"error": "The certificate PDF is not available."}), 404
    return send_from_directory(
        str(pdf_path.parent),
        pdf_path.name,
        as_attachment=True,
        mimetype="application/pdf",
    )


def get_certificate_configuration():
    return (
        load_json_settings(
            TEMPLATE_SETTINGS_FILE,
            DEFAULT_TEMPLATE_SETTINGS,
        ),
        load_signatories(),
    )


def _generate_certificate_pdf(student, renderer, settings, signatories):
    GENERATED_CERTIFICATE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    filename = f"{student['id']}.pdf"
    output_path = GENERATED_CERTIFICATE_DIRECTORY / filename
    renderer.render_pdf(
        student,
        student["certificate_id"],
        settings,
        signatories,
        output_path=output_path,
    )
    email_distribution.mark_certificate_generated(
        student["id"],
        student["list_id"],
        filename,
        DISTRIBUTION_DB_PATH,
    )
    return output_path


@app.route(
    "/api/student-lists/<list_id>/students/<student_id>/certificate.pdf",
    methods=["GET"],
)
def download_student_certificate(list_id, student_id):
    try:
        roster = email_distribution.get_students(
            DISTRIBUTION_DB_PATH,
            list_id,
            include_inactive=True,
        )
        student = next(
            (
                record
                for record in roster["students"]
                if record["id"] == student_id and record["is_active"]
            ),
            None,
        )
        if not student:
            raise email_distribution.DistributionError(
                "Student not found in this list.",
                404,
            )
        if not student["name"].strip():
            raise email_distribution.DistributionError(
                "A student name is required to generate a certificate."
            )

        output_path = (
            GENERATED_CERTIFICATE_DIRECTORY
            / f"{student['id']}.pdf"
        )
        if (
            student["certificate_status"] != "Generated"
            or student["certificate_pdf"] != output_path.name
            or not output_path.is_file()
        ):
            settings, signatories = get_certificate_configuration()
            with email_distribution.CertificateRenderer() as renderer:
                output_path = _generate_certificate_pdf(
                    student,
                    renderer,
                    settings,
                    signatories,
                )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    except Exception:
        app.logger.exception(
            "Certificate PDF generation failed for student %s",
            student_id,
        )
        return jsonify({"error": "Could not generate this certificate PDF."}), 500

    return send_file(
        output_path,
        as_attachment=True,
        download_name=f"{student['certificate_id']}.pdf",
        mimetype="application/pdf",
    )


def _build_certificate_zip_response(students, archive_label):
    valid_students = [student for student in students if student["name"].strip()]
    skipped_count = len(students) - len(valid_students)
    if not valid_students:
        raise email_distribution.DistributionError(
            "No selected students have a name to print on the certificate."
        )

    settings, signatories = get_certificate_configuration()
    archive = BytesIO()
    with email_distribution.CertificateRenderer() as renderer:
        with zipfile.ZipFile(
            archive,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
        ) as bundle:
            for student in valid_students:
                output_path = _generate_certificate_pdf(
                    student,
                    renderer,
                    settings,
                    signatories,
                )
                bundle.write(
                    output_path,
                    arcname=f"{student['certificate_id']}.pdf",
                )
    archive.seek(0)
    response = send_file(
        archive,
        as_attachment=True,
        download_name=f"certificates-{archive_label}.zip",
        mimetype="application/zip",
    )
    response.headers["X-Certificates-Generated"] = str(len(valid_students))
    response.headers["X-Certificates-Skipped"] = str(skipped_count)
    return response


@app.route("/api/certificates/bulk", methods=["POST"])
def download_bulk_certificates_across_batches():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid certificate generation request."}), 400
    all_students = data.get("all", False)
    student_ids = data.get("student_ids")
    if not isinstance(all_students, bool):
        return jsonify({"error": "The all-students option must be a boolean."}), 400
    if all_students and student_ids is not None:
        return jsonify({"error": "Choose selected students or all students."}), 400

    try:
        if all_students:
            students = email_distribution.get_students(
                DISTRIBUTION_DB_PATH,
                list_id="all",
                include_inactive=False,
            )["students"]
            if not students:
                raise email_distribution.DistributionError(
                    "There are no active students to generate certificates for."
                )
        else:
            students = email_distribution.get_students_by_ids(
                student_ids,
                DISTRIBUTION_DB_PATH,
                include_inactive=False,
            )
        return _build_certificate_zip_response(students, "all-batches" if all_students else "selected")
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    except Exception:
        app.logger.exception("Cross-batch bulk certificate generation failed")
        return jsonify({"error": "Could not generate the selected certificate PDFs."}), 500


@app.route(
    "/api/student-lists/<list_id>/certificates",
    methods=["POST"],
)
def download_student_certificates(list_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid certificate generation request."}), 400
    all_students = data.get("all", False)
    student_ids = data.get("student_ids")
    if not isinstance(all_students, bool):
        return jsonify({"error": "The all-students option must be a boolean."}), 400
    if all_students and student_ids is not None:
        return jsonify({"error": "Choose selected students or all students."}), 400
    if not all_students and (
        not isinstance(student_ids, list)
        or not student_ids
        or any(not isinstance(student_id, str) or not student_id for student_id in student_ids)
    ):
        return jsonify({"error": "Select at least one student."}), 400

    try:
        roster = email_distribution.get_students(
            DISTRIBUTION_DB_PATH,
            list_id,
            include_inactive=not all_students,
        )
        if all_students:
            students = roster["students"]
        else:
            unique_ids = list(dict.fromkeys(student_ids))
            selected = {
                student["id"]: student
                for student in roster["students"]
                if student["is_active"]
            }
            if any(student_id not in selected for student_id in unique_ids):
                raise email_distribution.DistributionError(
                    "One or more selected students are no longer in this list."
                )
            students = [selected[student_id] for student_id in unique_ids]
        return _build_certificate_zip_response(students, list_id[:8])
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code
    except Exception:
        app.logger.exception("Bulk certificate generation failed for list %s", list_id)
        return jsonify({"error": "Could not generate the selected certificate PDFs."}), 500


def start_email_job(job_id):
    worker = threading.Thread(
        target=email_distribution.process_email_job,
        kwargs={
            "job_id": job_id,
            "get_certificate_settings": get_certificate_configuration,
            "database_path": DISTRIBUTION_DB_PATH,
        },
        name=f"certificate-email-{job_id[:8]}",
        daemon=True,
    )
    worker.start()


def create_email_job_response(
    mode,
    student_ids=None,
    resend_sent=False,
    list_id=None,
):
    if not email_credentials_configured():
        return jsonify({
            "error": (
                "Email sending is not configured. Set EMAIL_ADDRESS and "
                "EMAIL_APP_PASSWORD in the project-root .env file, then "
                "restart Flask."
            )
        }), 503

    try:
        job = email_distribution.create_email_job(
            mode,
            student_ids,
            resend_sent,
            DISTRIBUTION_DB_PATH,
            list_id,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    try:
        start_email_job(job["id"])
    except RuntimeError:
        app.logger.exception("Could not start email job %s", job["id"])
        return jsonify({
            "error": "Could not start the email job. Please retry."
        }), 500

    return jsonify({"job": job}), 202


@app.route("/api/email/send", methods=["POST"])
def send_individual_certificate():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid email request."}), 400

    student_id = data.get("student_id")
    if not isinstance(student_id, str) or not student_id:
        return jsonify({"error": "A student must be selected."}), 400
    list_id = data.get("list_id")
    if list_id is not None and not isinstance(list_id, str):
        return jsonify({"error": "Invalid student list."}), 400
    resend = data.get("resend", False)
    if not isinstance(resend, bool):
        return jsonify({"error": "The resend option must be a boolean."}), 400

    return create_email_job_response(
        "single",
        [student_id],
        resend,
        list_id,
    )


@app.route("/api/email/bulk", methods=["POST"])
def send_bulk_certificates():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid bulk email request."}), 400

    mode = data.get("mode")
    if mode not in {"selected", "all", "pending", "failed"}:
        return jsonify({"error": "Invalid bulk sending mode."}), 400

    student_ids = data.get("student_ids") if mode == "selected" else None
    list_id = data.get("list_id")
    if list_id is not None and not isinstance(list_id, str):
        return jsonify({"error": "Invalid student list."}), 400
    resend_sent = data.get("resend_sent", False)
    if not isinstance(resend_sent, bool):
        return jsonify({"error": "The resend option must be a boolean."}), 400
    return create_email_job_response(
        mode,
        student_ids,
        resend_sent,
        list_id,
    )


@app.route("/api/email/jobs/<job_id>", methods=["GET"])
def get_email_job(job_id):
    job = email_distribution.get_email_job(
        job_id,
        DISTRIBUTION_DB_PATH,
    )
    if not job:
        return jsonify({"error": "Email job not found."}), 404
    return jsonify({"job": job})


# --------------------------------------------------
# CENTRALIZED COLLEGE ERP: STATS, STUDENT PORTAL & EVENT MANAGER SYNC
# --------------------------------------------------

@app.route("/api/stats", methods=["GET"])
def get_portal_stats():
    stats = email_distribution.get_dashboard_stats(DISTRIBUTION_DB_PATH)
    stats["email_configured"] = email_credentials_configured()
    stats["event_manager_configured"] = bool(
        app_config.EVENT_MANAGER_API_URL and app_config.CERTIFICATE_API_KEY
    )
    return jsonify(stats)


@app.route("/api/my-certificates", methods=["GET"])
def get_my_certificates():
    current_user = getattr(g, "current_user", None)
    if not current_user or not current_user.get("email"):
        return jsonify({"error": "Authentication required."}), 401
    certificates = email_distribution.get_student_certificates_by_email(
        current_user["email"],
        DISTRIBUTION_DB_PATH,
    )
    return jsonify({"certificates": certificates, "total": len(certificates)})


@app.route("/api/my-certificates/<student_id>/pdf", methods=["GET"])
def download_my_certificate_pdf(student_id):
    current_user = getattr(g, "current_user", None)
    if not current_user or not current_user.get("email"):
        return jsonify({"error": "Authentication required."}), 401

    record = email_distribution.get_student_certificate_pdf_record(
        student_id,
        current_user["email"],
        DISTRIBUTION_DB_PATH,
    )
    if not record:
        return jsonify({"error": "Certificate not found or not available for your account."}), 404

    pdf_path = None
    gen_name = record.get("generated_pdf") or ""
    if gen_name and Path(gen_name).name == gen_name:
        candidate = (GENERATED_CERTIFICATE_DIRECTORY / gen_name).resolve()
        if candidate.parent == GENERATED_CERTIFICATE_DIRECTORY.resolve() and candidate.is_file():
            pdf_path = candidate

    if pdf_path is None:
        hist_name = record.get("history_pdf") or ""
        if hist_name and Path(hist_name).name == hist_name and re.fullmatch(r"history-\d+\.pdf", hist_name):
            candidate = (email_distribution.PDF_HISTORY_DIR / hist_name).resolve()
            if candidate.parent == email_distribution.PDF_HISTORY_DIR.resolve() and candidate.is_file():
                pdf_path = candidate

    if pdf_path is None:
        return jsonify({"error": "The certificate PDF file is not yet available."}), 404

    safe_cert_id = re.sub(r"[^A-Za-z0-9_-]", "_", record.get("certificate_id") or "certificate")
    return send_file(
        pdf_path,
        as_attachment=True,
        download_name=f"{safe_cert_id}.pdf",
        mimetype="application/pdf",
    )


@app.route("/api/integrations/event-manager/events", methods=["GET"])
def list_event_manager_events():
    try:
        payload = event_manager_bridge.fetch_event_manager_events()
        return jsonify(payload)
    except event_manager_bridge.BridgeError as error:
        return jsonify({"error": str(error)}), error.status_code


@app.route("/api/integrations/event-manager/events/<int:event_id>/batch", methods=["GET"])
def get_event_manager_batch_status(event_id):
    return jsonify(email_distribution.get_event_manager_batch(event_id, DISTRIBUTION_DB_PATH))


@app.route("/api/integrations/event-manager/import", methods=["POST"])
def import_from_event_manager():
    data = request.get_json(silent=True) or {}
    try:
        event_id = int(data.get("event_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "A valid numeric event_id is required."}), 400

    eligibility_mode = str(data.get("eligibility_mode") or "eligible").strip().lower()
    if eligibility_mode not in {"eligible", "approved", "all"}:
        eligibility_mode = "eligible"
    selected_reg_ids = data.get("registration_ids")
    selected_reg_set = None
    if isinstance(selected_reg_ids, list) and selected_reg_ids:
        selected_reg_set = {str(x) for x in selected_reg_ids}

    try:
        payload = event_manager_bridge.fetch_eligible_participants(event_id, mode=eligibility_mode)
    except event_manager_bridge.BridgeError as error:
        return jsonify({"error": str(error)}), error.status_code

    event_info = payload.get("event") or {}
    participants = payload.get("participants") or []
    if selected_reg_set is not None:
        participants = [p for p in participants if str(p.get("registration_id")) in selected_reg_set]
    if not participants:
        return jsonify({"error": "No matching participants selected or eligible for import."}), 400

    mapped_students = event_manager_bridge.map_participants_for_certificate_batch(
        event_info,
        participants,
    )
    current_user = getattr(g, "current_user", None) or {}
    synced_by = str(current_user.get("email") or "system")

    try:
        result = email_distribution.sync_event_manager_batch(
            event_id=event_id,
            event_name=event_info.get("event_name") or f"Event {event_id}",
            students=mapped_students,
            synced_by=synced_by,
            database_path=DISTRIBUTION_DB_PATH,
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    batch_state = email_distribution.get_event_manager_batch(event_id, DISTRIBUTION_DB_PATH)
    result["students"] = batch_state["students"]

    app.logger.info(
        "Event Manager sync completed: event_id=%s imported=%s skipped=%s invalid=%s by=%s",
        event_id,
        result["imported_count"],
        result["skipped_existing_count"],
        result["invalid_count"],
        synced_by,
    )
    return jsonify({
        "message": (
            f"Imported {result['imported_count']} new participant(s)"
            + (
                f", skipped {result['skipped_existing_count']} existing record(s)"
                if result["skipped_existing_count"]
                else ""
            )
            + "."
        ),
        **result,
    })


# --------------------------------------------------
# UNIVERSAL EXCEL / CSV IMPORT WIZARD (MULTI-FILE, MAPPING, VALIDATION)
# --------------------------------------------------

@app.route("/api/import/stage", methods=["POST"])
def stage_import_files():
    files = request.files.getlist("files") or request.files.getlist("file")
    if not files:
        return jsonify({"error": "Please select one or more .xlsx or .csv files."}), 400

    staged = []
    errors = []
    for file in files:
        try:
            info = universal_import.stage_uploaded_file(file.filename, file.read())
            staged.append(info)
        except universal_import.ImportErrorBase as exc:
            errors.append({"filename": file.filename or "file", "error": str(exc)})

    if not staged:
        return jsonify({
            "error": errors[0]["error"] if errors else "No valid files uploaded.",
            "file_errors": errors,
        }), 400

    return jsonify({"files": staged, "file_errors": errors})


@app.route("/api/import/inspect", methods=["POST"])
def inspect_import_sheet():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    sheet_name = data.get("sheet_name") or None
    header_row = data.get("header_row_number")
    hdr_idx = int(header_row) - 1 if header_row not in (None, "") else None
    try:
        result = universal_import.inspect_sheet(token, sheet_name=sheet_name, header_row_index=hdr_idx)
        return jsonify(result)
    except universal_import.ImportErrorBase as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@app.route("/api/import/validate", methods=["POST"])
def validate_import_records():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    sheet_name = data.get("sheet_name") or None
    header_row_number = int(data.get("header_row_number") or 1)
    mapping = data.get("mapping") or {}
    custom_placeholders = data.get("custom_placeholders") or []
    try:
        result = universal_import.extract_and_validate_records(
            token=token,
            sheet_name=sheet_name,
            header_row_number=header_row_number,
            mapping=mapping,
            custom_placeholders=custom_placeholders,
        )
        return jsonify(result)
    except universal_import.ImportErrorBase as exc:
        return jsonify({"error": str(exc)}), exc.status_code


@app.route("/api/import/commit", methods=["POST"])
def commit_import_batch():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    batch_name = str(data.get("batch_name") or "").strip() or "Imported Batch"
    records = data.get("records") or []
    if not isinstance(records, list) or not records:
        return jsonify({"error": "No records provided to import."}), 400

    cleaned_students = []
    for idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            continue
        name = str(rec.get("name") or "").strip()
        email = str(rec.get("email") or "").strip()
        course = str(rec.get("course") or "").strip()
        details = rec.get("certificate_details") if isinstance(rec.get("certificate_details"), dict) else {}
        validation_error = ""
        if not name:
            validation_error = "Student name is required."
        elif email and not _EMAIL_ADDRESS_PATTERN.fullmatch(email):
            validation_error = "Invalid student email address."
        # Keep only allowed keys in certificate_details
        safe_details = {
            k: str(v or "").strip()
            for k, v in details.items()
            if k in email_distribution._CERTIFICATE_DETAIL_KEYS and str(v or "").strip()
        }
        cleaned_students.append({
            "name": name,
            "original_name": name,
            "email": email,
            "course": course,
            "certificate_details": safe_details,
            "source_row": int(rec.get("source_row") or idx),
            "validation_error": validation_error,
        })

    if not cleaned_students:
        return jsonify({"error": "No valid participant rows to save."}), 400

    try:
        saved = email_distribution.create_student_list(
            cleaned_students,
            batch_name,
            "",
            DISTRIBUTION_DB_PATH,
            list_id=uuid.uuid4().hex,
            source_hash="",  # Always create a new unique batch ID (never overwrite!)
        )
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code

    if token:
        universal_import.delete_staged(token)

    return jsonify({
        "message": f"Saved batch '{batch_name}' with {len(saved['students'])} participant(s).",
        "total_students": len(saved["students"]),
        "list": saved["list"],
        "students": saved["students"],
    }), 201


# --------------------------------------------------
# BATCH RENAME, LIVE PREVIEW & LOGO/BACKGROUND ASSETS
# --------------------------------------------------

@app.route("/api/student-lists/<list_id>/rename", methods=["PUT"])
def rename_student_list_endpoint(list_id):
    data = request.get_json(silent=True) or {}
    try:
        result = email_distribution.rename_student_list(
            list_id,
            data.get("name"),
            DISTRIBUTION_DB_PATH,
        )
        return jsonify({"message": "Batch renamed.", **result})
    except email_distribution.DistributionError as error:
        return jsonify({"error": str(error)}), error.status_code


@app.route("/api/student-lists/<list_id>/students/<student_id>/preview", methods=["GET"])
def preview_student_certificate_html(list_id, student_id):
    try:
        roster = email_distribution.get_students(DISTRIBUTION_DB_PATH, list_id, include_inactive=True)
        student = next((s for s in roster["students"] if s["id"] == student_id), None)
        if not student:
            return jsonify({"error": "Student not found in this batch."}), 404
        settings, signatories = get_certificate_configuration()
        html = certificate_service.render_certificate_html(
            student,
            student["certificate_id"],
            settings,
            signatories,
            inline_assets=True,
        )
        return jsonify({"html": html, "certificate_id": student["certificate_id"]})
    except Exception as exc:
        app.logger.exception("Preview render failed")
        return jsonify({"error": str(exc) or "Could not render certificate preview."}), 500


@app.route("/api/settings/template/preview", methods=["POST"])
def preview_template_draft_html():
    data = request.get_json(silent=True) or {}
    settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
    signatories = data.get("signatories") if isinstance(data.get("signatories"), list) else load_signatories()
    sample_student = data.get("student") if isinstance(data.get("student"), dict) else {
        "name": "Sample Participant",
        "course": settings.get("default_course") or "Sample Course",
        "certificate_details": {"event_name": "Annual Technical Workshop"},
    }
    try:
        html = certificate_service.render_certificate_html(
            sample_student,
            "CERT-PREVIEW",
            settings,
            signatories,
            inline_assets=True,
        )
        return jsonify({"html": html})
    except Exception as exc:
        return jsonify({"error": str(exc) or "Preview failed."}), 500


def _save_template_image(file_key: str, prefix: str, setting_key: str):
    if file_key not in request.files:
        return jsonify({"error": "Please select an image file."}), 400
    file = request.files[file_key]
    if not file.filename:
        return jsonify({"error": "No file selected."}), 400
    ext = Path(secure_filename(file.filename)).suffix.lower()
    if ext not in ALLOWED_SIGNATURE_EXTENSIONS:
        return jsonify({"error": "Only PNG, JPG, and JPEG images are allowed."}), 400
    image_data = file.stream.read(MAX_SIGNATURE_SIZE * 2 + 1)
    if not image_data or len(image_data) > MAX_SIGNATURE_SIZE * 2:
        return jsonify({"error": "Image must be between 1 byte and 4 MB."}), 400
    valid_png = ext == ".png" and image_data.startswith(b"\x89PNG\r\n\x1a\n")
    valid_jpeg = ext in {".jpg", ".jpeg"} and image_data.startswith(b"\xff\xd8\xff")
    if not (valid_png or valid_jpeg):
        return jsonify({"error": "File content does not match its image extension."}), 400

    filename = f"{prefix}_{uuid.uuid4().hex[:10]}{ext}"
    target_dir = app_config.UPLOADED_ASSETS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / filename
    target.write_bytes(image_data)

    settings = load_json_settings(TEMPLATE_SETTINGS_FILE, DEFAULT_TEMPLATE_SETTINGS)
    settings[setting_key] = filename
    save_json_settings(TEMPLATE_SETTINGS_FILE, settings)
    return jsonify({"message": "Image uploaded.", "filename": filename, "settings": settings})


@app.route("/api/settings/logo", methods=["POST"])
def upload_college_logo():
    return _save_template_image("logo", "logo", "logo_filename")


@app.route("/api/settings/background", methods=["POST"])
def upload_template_background():
    return _save_template_image("background", "bg", "background_filename")


@app.route("/api/settings/background", methods=["DELETE"])
def delete_template_background():
    settings = load_json_settings(TEMPLATE_SETTINGS_FILE, DEFAULT_TEMPLATE_SETTINGS)
    old_name = Path(str(settings.get("background_filename") or "")).name
    settings["background_filename"] = ""
    save_json_settings(TEMPLATE_SETTINGS_FILE, settings)
    if old_name and old_name.startswith("bg_"):
        (app_config.UPLOADED_ASSETS_DIR / old_name).unlink(missing_ok=True)
        (ASSETS_DIR / old_name).unlink(missing_ok=True)
    return jsonify({"message": "Background image removed.", "settings": settings})


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":
    app.run(
        host=app_config.FLASK_HOST,
        port=app_config.FLASK_PORT,
        debug=app_config.FLASK_DEBUG,
    )
