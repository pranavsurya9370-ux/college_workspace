from datetime import date
import json
import logging
import os
from pathlib import Path
import tempfile

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Load project-root .env before reading environment settings.
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)

# --------------------------------------------------
# DIRECTORY & FILE PATHS
# --------------------------------------------------

TEMPLATE_DIR = BASE_DIR / "templates"
TEMPLATE_FILE = TEMPLATE_DIR / "certificate.html"
ASSETS_DIR = TEMPLATE_DIR / "assets"
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"

SIGNATURES_DIR = BASE_DIR / "static" / "signatures"
SIGNATORIES_FILE = CONFIG_DIR / "signatories.json"
TEMPLATE_SETTINGS_FILE = CONFIG_DIR / "template_settings.json"

STUDENT_LIST_FILES_DIR = Path(
    os.getenv(
        "STUDENT_LIST_FILES_DIR",
        str(DATA_DIR / "student_lists"),
    )
)
HTML_DIR = BASE_DIR / "certificates" / "html"
PDF_DIR = BASE_DIR / "certificates" / "distribution"
PDF_HISTORY_DIR = PDF_DIR / "history"
GENERATED_PDF_DIR = BASE_DIR / "certificates" / "generated"

DISTRIBUTION_DB_PATH = Path(
    os.getenv(
        "CERTIFICATE_DISTRIBUTION_DB",
        str(DATA_DIR / "distribution.sqlite3"),
    )
)
# Store user-uploaded template assets (custom logo, background) inside the
# persistent data directory so they survive Docker/Coolify redeploys.
UPLOADED_ASSETS_DIR = Path(
    os.getenv(
        "CERTIFICATE_UPLOADED_ASSETS_DIR",
        str(DISTRIBUTION_DB_PATH.parent / "template_assets"),
    )
)
REPORT_FILE = Path(
    os.getenv(
        "CERTIFICATE_REPORT_FILE",
        str(BASE_DIR / "email_report.csv"),
    )
)

def _env_int(name, default):
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    return int(str(raw).strip())


# --------------------------------------------------
# RUNTIME & SECURITY SETTINGS
# --------------------------------------------------

FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
FLASK_PORT = _env_int("FLASK_PORT", 5000)
FLASK_DEBUG = os.getenv("FLASK_DEBUG", "false").strip().lower() in {
    "1",
    "true",
    "yes",
}

_raw_cors = os.getenv("CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080,http://localhost:5173,http://127.0.0.1:5173").strip()
CORS_ORIGINS = (
    "*"
    if _raw_cors == "*" or not _raw_cors
    else [origin.strip() for origin in _raw_cors.split(",") if origin.strip()]
)

# Common ERP authentication & Event Manager integration settings
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
AUTH_COOKIE_NAME = os.getenv("AUTH_COOKIE_NAME", "college_erp_token").strip() or "college_erp_token"
EVENT_MANAGER_API_URL = os.getenv("EVENT_MANAGER_API_URL", "").strip()
CERTIFICATE_API_KEY = os.getenv("CERTIFICATE_API_KEY", "").strip()
ENFORCE_RUNTIME_SECRETS = (
    os.getenv("ENFORCE_RUNTIME_SECRETS", "").strip().lower() in {"1", "true", "yes"}
    or os.getenv("FLASK_ENV", "").strip().lower() == "production"
)

ALLOWED_EXCEL_EXTENSIONS = {".xlsx"}
MAX_UPLOAD_MB = max(1, _env_int("MAX_UPLOAD_MB", 32))
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_MB * 1024 * 1024

ALLOWED_SIGNATURE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
MAX_SIGNATURE_SIZE_BYTES = (
    max(1, _env_int("MAX_SIGNATURE_MB", 2)) * 1024 * 1024
)

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
SMTP_PORT = _env_int("SMTP_PORT", 465)
SMTP_TIMEOUT = _env_int("SMTP_TIMEOUT", 30)

# --------------------------------------------------
# DEFAULT CERTIFICATE & SIGNATORY SETTINGS
# (Single source of truth; persisted values live in config/*.json)
# --------------------------------------------------

DEFAULT_SIGNATORIES = [
    {
        "name": "Event Coordinator",
        "role": "Event Coordinator",
        "signature": None,
    },
    {
        "name": "Academic Dean",
        "role": "Academic Dean",
        "signature": None,
    },
    {
        "name": "Principal",
        "role": "Principal",
        "signature": None,
    },
]

DEFAULT_TEMPLATE_SETTINGS = {
    "foundation_name": "Guru Gobind Singh Foundation's",
    "college_name": (
        "Guru Gobind Singh College Of Engineering "
        "And Research Centre, Nashik"
    ),
    "established_year": "2013",
    "certificate_heading": "CERTIFICATE OF COMPLETION",
    "certificate_subheading": "PROUDLY PRESENTED TO",
    "certificate_description": (
        "This certificate is presented in recognition of successful "
        "completion of the course."
    ),
    "organization_name": "GCOERC, Nashik",
    "default_course": "Course",
    "certificate_date": date.today().isoformat(),
    # Visual styling customization (persisted in config/template_settings.json)
    "primary_color": "#1b557f",
    "border_color": "#1f5d91",
    "text_color": "#222222",
    "bg_color": "#ffffff",
    "font_family": 'Georgia, "Times New Roman", serif',
    "heading_size": "11mm",
    "name_size": "8mm",
    "text_align": "center",
    "border_style": "solid",
    "logo_filename": "college_logo.jpg",
    "background_filename": "",
}


# --------------------------------------------------
# ATOMIC JSON SETTINGS HELPERS
# --------------------------------------------------

def load_json_settings(file_path, defaults):
    file_path = Path(file_path)
    result = defaults.copy()
    if not file_path.is_file():
        return result

    try:
        saved_data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(saved_data, dict):
            return result
        for key in defaults:
            value = saved_data.get(key)
            if isinstance(value, str) and value.strip():
                result[key] = value.strip()
        return result
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read settings: %s", file_path)
        return result


def save_json_settings(file_path, data):
    file_path = Path(file_path).resolve()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(data, indent=2, ensure_ascii=False)

    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{file_path.name}.",
        suffix=".tmp",
        dir=file_path.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(encoded)
        os.replace(temp_path, file_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    saved_data = json.loads(file_path.read_text(encoding="utf-8"))
    if saved_data != data:
        raise OSError("Saved settings verification failed.")


def load_signatories(file_path=SIGNATORIES_FILE):
    file_path = Path(file_path)
    if not file_path.is_file():
        return [person.copy() for person in DEFAULT_SIGNATORIES]

    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if (
            isinstance(data, list)
            and len(data) == 3
            and all(
                isinstance(person, dict)
                and isinstance(person.get("name"), str)
                and isinstance(person.get("role"), str)
                and person["name"].strip()
                and person["role"].strip()
                for person in data
            )
        ):
            return [
                {
                    "name": person["name"].strip(),
                    "role": person["role"].strip(),
                    "signature": (
                        person.get("signature")
                        if isinstance(person.get("signature"), str)
                        else None
                    ),
                }
                for person in data
            ]
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read signatory settings: %s", file_path)

    return [person.copy() for person in DEFAULT_SIGNATORIES]


def save_signatories(signatories, file_path=SIGNATORIES_FILE):
    save_json_settings(file_path, signatories)
