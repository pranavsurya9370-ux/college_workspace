from datetime import date, datetime
import base64
import json
import mimetypes
import os
from pathlib import Path
import re
import tempfile

from jinja2 import Template
from markupsafe import Markup, escape as html_escape
from playwright.sync_api import sync_playwright

from app_config import (
    ASSETS_DIR,
    DEFAULT_SIGNATORIES,
    DEFAULT_TEMPLATE_SETTINGS,
    GENERATED_PDF_DIR,
    HTML_DIR,
    PDF_DIR,
    PDF_HISTORY_DIR,
    SIGNATURES_DIR,
    TEMPLATE_FILE,
    UPLOADED_ASSETS_DIR,
)


def _resolve_template_asset(filename: str) -> Path | None:
    safe_name = Path(str(filename or "")).name
    if not safe_name or safe_name in {".", ".."}:
        return None
    for base in (UPLOADED_ASSETS_DIR, ASSETS_DIR):
        candidate = (base / safe_name).resolve()
        if candidate.parent == base.resolve() and candidate.is_file():
            return candidate
    return None

FOUNDATION_NAME = DEFAULT_TEMPLATE_SETTINGS["foundation_name"]
ESTABLISHED_YEAR = DEFAULT_TEMPLATE_SETTINGS["established_year"]


def resolve_signature_file(signature_ref, signatures_dir=None):
    if not isinstance(signature_ref, str) or not signature_ref.strip():
        return None
    cleaned = signature_ref.strip().split("?", 1)[0].split("#", 1)[0]
    filename = Path(cleaned.replace("\\", "/")).name
    if not filename or filename in {".", ".."}:
        return None
    base_dir = Path(SIGNATURES_DIR if signatures_dir is None else signatures_dir).resolve()
    candidate = (base_dir / filename).resolve()
    if candidate.parent != base_dir or not candidate.is_file():
        return None
    return candidate


def format_certificate_date(value):
    if not value:
        return ""

    if isinstance(value, (datetime, date)):
        return value.strftime("%d %B %Y")

    text = str(value).strip()
    for date_format in (
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d %B %Y",
        "%d %b %Y",
    ):
        try:
            return datetime.strptime(text, date_format).strftime("%d %B %Y")
        except ValueError:
            continue

    return text


def _file_to_data_uri(file_path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(file_path))
    if not mime:
        mime = "image/png" if file_path.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_certificate_html(student, certificate_id, settings, signatories, inline_assets=False):
    if not TEMPLATE_FILE.is_file():
        raise FileNotFoundError("The certificate HTML template is missing.")

    merged_settings = DEFAULT_TEMPLATE_SETTINGS.copy()
    merged_settings.update(settings or {})
    certificate_details = student.get("certificate_details") or {}
    if not isinstance(certificate_details, dict):
        raise ValueError("Student certificate details must be an object.")
    for key in (
        "foundation_name",
        "established_year",
        "certificate_heading",
        "certificate_subheading",
        "certificate_description",
        "organization_name",
        "college_name",
    ):
        value = certificate_details.get(key)
        if isinstance(value, str) and value.strip():
            merged_settings[key] = value.strip()
    issue_date = certificate_details.get("issue_date")
    if isinstance(issue_date, str) and issue_date.strip():
        merged_settings["certificate_date"] = issue_date.strip()

    people = signatories or DEFAULT_SIGNATORIES
    course_name = (
        student.get("course")
        or certificate_details.get("event_name")
        or merged_settings["default_course"]
    )
    event_name = certificate_details.get("event_name", "")
    if (
        isinstance(event_name, str)
        and event_name.strip()
        and event_name.strip().casefold() != str(course_name).casefold()
    ):
        course_name = (
            f"{course_name} — {event_name.strip()}"
            if course_name
            else event_name.strip()
        )

    data = {
        "FOUNDATION_NAME": merged_settings.get("foundation_name", FOUNDATION_NAME),
        "ESTABLISHED_YEAR": merged_settings.get("established_year", ESTABLISHED_YEAR),
        "COLLEGE_NAME": merged_settings["college_name"],
        "CERTIFICATE_HEADING": merged_settings["certificate_heading"],
        "CERTIFICATE_SUBHEADING": merged_settings["certificate_subheading"],
        "CERTIFICATE_DESCRIPTION": merged_settings["certificate_description"],
        "STUDENT_NAME": student.get("name") or "Student Name",
        "FROM_ORGANIZATION": merged_settings["organization_name"],
        "COURSE_NAME": course_name,
        "DATE": format_certificate_date(merged_settings["certificate_date"]),
        "CERTIFICATE_ID": certificate_id,
        "DETAILS_PREFIX": (
            "This certificate is awarded in recognition of successful "
            "completion of"
        ),
        "DETAILS_DATE_PREFIX": "on",
    }

    for index in range(3):
        person = people[index] if index < len(people) else {}
        sig_name = person.get("name", f"Signatory {index + 1}")
        sig_role = person.get("role", "Designation")
        data[f"SIGNATORY_{index + 1}_NAME"] = sig_name
        data[f"SIGNATORY_{index + 1}_ROLE"] = sig_role

        sig_file = resolve_signature_file(person.get("signature"))
        if sig_file is not None:
            sig_uri = _file_to_data_uri(sig_file) if inline_assets else sig_file.as_uri()
            data[f"SIGNATORY_{index + 1}_SIGNATURE"] = Markup(
                f'<img class="signature-image" src="{html_escape(sig_uri)}" '
                f'alt="{html_escape(sig_name)} signature">'
            )
        else:
            data[f"SIGNATORY_{index + 1}_SIGNATURE"] = ""

    # Expose standard optional metadata + custom placeholders for templates
    custom_raw = certificate_details.get("custom_fields_json") or ""
    if custom_raw:
        try:
            custom_map = json.loads(custom_raw)
            if isinstance(custom_map, dict):
                for ck, cv in custom_map.items():
                    safe_key = re.sub(r"[^A-Za-z0-9_]+", "_", str(ck).upper()).strip("_")
                    if safe_key and safe_key not in data:
                        data[safe_key] = str(cv or "")
        except (TypeError, json.JSONDecodeError):
            pass
    for meta_key in ("prn", "department", "academic_year", "venue"):
        data.setdefault(meta_key.upper(), str(certificate_details.get(meta_key) or ""))

    template_text = TEMPLATE_FILE.read_text(encoding="utf-8")
    logo_name = Path(str(merged_settings.get("logo_filename") or "college_logo.jpg")).name
    logo_file = _resolve_template_asset(logo_name) or _resolve_template_asset("college_logo.jpg")
    if logo_file is None or not logo_file.is_file():
        raise FileNotFoundError(
            "The college logo required by the certificate is missing."
        )

    logo_uri = _file_to_data_uri(logo_file) if inline_assets else logo_file.resolve().as_uri()
    template_text = re.sub(
        r"""src=(["'])(?:/api/(?:ca/)?certificate-assets/)?(?:assets/)?college_logo\.jpg\1""",
        lambda match: f'src="{logo_uri}"',
        template_text,
        flags=re.IGNORECASE,
    )

    # Inject dynamic visual styling overrides (colors, fonts, sizes, alignment, border, background)
    safe_color = lambda val, fallback: val if re.fullmatch(r"#[0-9a-fA-F]{3,8}", str(val or "").strip()) else fallback
    safe_size = lambda val, fallback: val if re.fullmatch(r"\d+(?:\.\d+)?(?:mm|px|pt|em|rem)", str(val or "").strip()) else fallback
    primary_color = safe_color(merged_settings.get("primary_color"), "#1b557f")
    border_color = safe_color(merged_settings.get("border_color"), "#1f5d91")
    text_color = safe_color(merged_settings.get("text_color"), "#222222")
    bg_color = safe_color(merged_settings.get("bg_color"), "#ffffff")
    border_style = str(merged_settings.get("border_style") or "solid").strip().lower()
    if border_style not in {"solid", "double", "dashed", "dotted"}:
        border_style = "solid"
    text_align = str(merged_settings.get("text_align") or "center").strip().lower()
    if text_align not in {"left", "center", "right"}:
        text_align = "center"
    font_family = str(merged_settings.get("font_family") or 'Georgia, "Times New Roman", serif').strip()
    if any(ch in font_family for ch in (";", "{", "}", "<", ">")):
        font_family = 'Georgia, "Times New Roman", serif'
    heading_size = safe_size(merged_settings.get("heading_size"), "11mm")
    name_size = safe_size(merged_settings.get("name_size"), "8mm")

    bg_css = ""
    bg_name = Path(str(merged_settings.get("background_filename") or "")).name
    if bg_name:
        bg_file = _resolve_template_asset(bg_name)
        if bg_file is not None and bg_file.is_file():
            bg_uri = _file_to_data_uri(bg_file) if inline_assets else bg_file.as_uri()
            bg_css = f"background-image: url('{bg_uri}'); background-size: cover; background-position: center;"

    style_override = (
        f"<style id='erp-dynamic-theme'>"
        f"body {{ font-family: {font_family}; color: {text_color}; }}"
        f".certificate {{ border-color: {border_color}; border-style: {border_style}; background-color: {bg_color}; {bg_css} }}"
        f".certificate::before {{ border-color: {border_color}; opacity: 0.65; }}"
        f".content {{ text-align: {text_align}; }}"
        f".title {{ color: {primary_color}; font-size: {heading_size}; }}"
        f".college, .course, .signature-name {{ color: {primary_color}; }}"
        f".student-name {{ font-size: {name_size}; color: {text_color}; }}"
        f"</style>"
    )
    if "</head>" in template_text:
        template_text = template_text.replace("</head>", f"{style_override}\n</head>", 1)

    return Template(template_text, autoescape=True).render(**data)


class CertificateRenderer:
    def __enter__(self):
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch()
        except Exception:
            self._playwright.stop()
            raise
        return self

    def __exit__(self, exception_type, exception, traceback):
        self._browser.close()
        self._playwright.stop()

    def render_pdf(
        self,
        student,
        certificate_id,
        settings,
        signatories,
        output_path=None,
    ):
        html = render_certificate_html(
            student,
            certificate_id,
            settings,
            signatories,
        )
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", certificate_id)
        if not safe_id:
            raise ValueError("Invalid certificate ID.")

        PDF_DIR.mkdir(parents=True, exist_ok=True)
        HTML_DIR.mkdir(parents=True, exist_ok=True)
        pdf_path = Path(output_path) if output_path else PDF_DIR / f"{safe_id}.pdf"
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

        descriptor, temporary_html = tempfile.mkstemp(
            suffix=".html",
            dir=HTML_DIR,
        )
        page = None
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(html)

            page = self._browser.new_page()
            page.goto(
                Path(temporary_html).resolve().as_uri(),
                wait_until="networkidle",
            )
            page.pdf(
                path=str(pdf_path),
                format="A4",
                landscape=True,
                print_background=True,
                margin={
                    "top": "0mm",
                    "right": "0mm",
                    "bottom": "0mm",
                    "left": "0mm",
                },
            )
        finally:
            if page is not None:
                page.close()
            Path(temporary_html).unlink(missing_ok=True)

        return pdf_path
