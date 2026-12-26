import base64
import json
import os
import re
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

from app_config import SMTP_HOST, SMTP_PORT, SMTP_TIMEOUT, load_json_settings, TEMPLATE_SETTINGS_FILE, DEFAULT_TEMPLATE_SETTINGS

_EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_RESEND_API_URL = "https://api.resend.com/emails"


def _resend_configured():
    return bool(
        (os.getenv("RESEND_API_KEY") or "").strip()
        and (os.getenv("RESEND_FROM_EMAIL") or "").strip()
    )


def _smtp_configured():
    return bool(
        (os.getenv("EMAIL_ADDRESS") or "").strip()
        and (os.getenv("EMAIL_APP_PASSWORD") or "").strip()
    )


def email_credentials_configured():
    return _resend_configured() or _smtp_configured()


def _default_body(student_name):
    settings = load_json_settings(
        TEMPLATE_SETTINGS_FILE,
        DEFAULT_TEMPLATE_SETTINGS,
    )
    college_name = settings.get("college_name", "Certificate Office")
    return f"""Dear {student_name},

Congratulations!

Please find attached your Certificate of Completion.

Thank you.

Regards,
{college_name}
"""


def _send_via_resend(receiver_email, student_name, pdf_path, subject, body):
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    from_email = (os.getenv("RESEND_FROM_EMAIL") or "").strip()

    with open(pdf_path, "rb") as file:
        pdf_b64 = base64.b64encode(file.read()).decode("ascii")

    payload = json.dumps({
        "from": from_email,
        "to": [receiver_email.strip()],
        "subject": subject.strip(),
        "text": body or _default_body(student_name),
        "attachments": [
            {
                "filename": os.path.basename(pdf_path),
                "content": pdf_b64,
            }
        ],
    }).encode("utf-8")

    req = urllib.request.Request(
        _RESEND_API_URL,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CollegeWorkspaceERP/1.0",
        },
    )
    timeout = int(os.getenv("SMTP_TIMEOUT", str(SMTP_TIMEOUT)))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            err_body = json.loads(exc.read().decode("utf-8"))
            detail = err_body.get("message") or err_body.get("name") or ""
        except Exception:
            detail = ""
        raise RuntimeError(
            f"Resend API failed (HTTP {exc.code}){': ' + detail if detail else ''}."
        ) from exc


def send_certificate(
    receiver_email,
    student_name,
    pdf_path,
    subject="Certificate of Completion",
    body=None,
):
    if (
        not isinstance(receiver_email, str)
        or not _EMAIL_PATTERN.fullmatch(receiver_email.strip())
    ):
        raise ValueError("The recipient email address is invalid.")

    if (
        not isinstance(subject, str)
        or not subject.strip()
        or "\n" in subject
        or "\r" in subject
    ):
        raise ValueError("The email subject is invalid.")

    # Prefer HTTPS email API (works on Render Free tier where SMTP ports are blocked)
    if _resend_configured():
        _send_via_resend(receiver_email, student_name, pdf_path, subject, body)
        return

    sender_address = (os.getenv("EMAIL_ADDRESS") or "").strip()
    app_password = (os.getenv("EMAIL_APP_PASSWORD") or "").strip()

    if not sender_address or not app_password:
        raise ValueError(
            "Email credentials are missing. Configure RESEND_API_KEY + RESEND_FROM_EMAIL "
            "(recommended for Render Free) or EMAIL_ADDRESS + EMAIL_APP_PASSWORD in .env."
        )

    message = EmailMessage()
    message["From"] = sender_address
    message["To"] = receiver_email.strip()
    message["Subject"] = subject.strip()
    message.set_content(body or _default_body(student_name))

    with open(pdf_path, "rb") as file:
        pdf_data = file.read()

    message.add_attachment(
        pdf_data,
        maintype="application",
        subtype="pdf",
        filename=os.path.basename(pdf_path),
    )

    smtp_host = os.getenv("SMTP_HOST", SMTP_HOST).strip() or SMTP_HOST
    smtp_port = int(os.getenv("SMTP_PORT", str(SMTP_PORT)))
    smtp_timeout = int(os.getenv("SMTP_TIMEOUT", str(SMTP_TIMEOUT)))

    with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=smtp_timeout) as server:
        server.login(sender_address, app_password)
        server.send_message(message)
