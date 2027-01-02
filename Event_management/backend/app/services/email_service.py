import html
import json
import os
import re
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RESEND_API_URL = "https://api.resend.com/emails"


def _resend_configured() -> bool:
    return bool(
        (os.getenv("RESEND_API_KEY") or "").strip()
        and (os.getenv("RESEND_FROM_EMAIL") or "").strip()
    )


def _smtp_configured() -> bool:
    return bool(
        (os.getenv("EMAIL_ADDRESS") or "").strip()
        and (os.getenv("EMAIL_APP_PASSWORD") or "").strip()
    )


def get_email_status() -> dict:
    if _resend_configured():
        return {"configured": True, "provider": "resend"}
    if _smtp_configured():
        return {"configured": True, "provider": "smtp"}
    return {"configured": False, "provider": None}


def send_email(
    recipient_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> None:
    to_addr = (recipient_email or "").strip()
    if not _EMAIL_PATTERN.fullmatch(to_addr):
        raise ValueError("Invalid recipient email address.")

    clean_subject = (subject or "").strip()
    if not clean_subject or "\n" in clean_subject or "\r" in clean_subject:
        raise ValueError("Invalid email subject.")

    if _resend_configured():
        _send_via_resend(to_addr, clean_subject, text_body, html_body)
        return

    if _smtp_configured():
        _send_via_smtp(to_addr, clean_subject, text_body, html_body)
        return

    raise RuntimeError(
        "Email service is not configured. Set RESEND_API_KEY + RESEND_FROM_EMAIL "
        "or EMAIL_ADDRESS + EMAIL_APP_PASSWORD in your environment variables."
    )


def _send_via_resend(
    to_addr: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> None:
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    from_email = (os.getenv("RESEND_FROM_EMAIL") or "").strip()
    timeout = int((os.getenv("SMTP_TIMEOUT") or "30").strip() or "30")

    payload_dict = {
        "from": from_email,
        "to": [to_addr],
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload_dict["html"] = html_body

    req = urllib.request.Request(
        _RESEND_API_URL,
        data=json.dumps(payload_dict).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CollegeWorkspaceERP/1.0",
        },
    )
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


def _send_via_smtp(
    to_addr: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> None:
    sender = (os.getenv("EMAIL_ADDRESS") or "").strip()
    password = (os.getenv("EMAIL_APP_PASSWORD") or "").strip()
    host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip() or "smtp.gmail.com"
    port = int((os.getenv("SMTP_PORT") or "465").strip() or "465")
    timeout = int((os.getenv("SMTP_TIMEOUT") or "30").strip() or "30")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    if port == 587:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(sender, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP_SSL(host, port, timeout=timeout) as server:
            server.login(sender, password)
            server.send_message(msg)


def send_feedback_invitation(
    recipient_email: str,
    recipient_name: str,
    event_title: str,
    institution_name: str,
    feedback_url: str,
    subject: str | None = None,
    custom_message: str | None = None,
) -> None:
    final_subject = (subject or f"We value your feedback — {event_title}").strip()
    intro = (
        custom_message.strip()
        if custom_message and custom_message.strip()
        else (
            f"Thank you for participating in {event_title}! "
            "Please take 1 minute to answer 5 quick questions and share an honest note "
            "to help us make future events even better."
        )
    )

    text_body = (
        f"Dear {recipient_name},\n\n"
        f"{intro}\n\n"
        f"Submit your feedback here:\n{feedback_url}\n\n"
        "It only takes a minute (5 quick ratings + an optional note).\n\n"
        f"Warm regards,\n{institution_name}\n"
    )

    safe_name = html.escape(recipient_name)
    safe_event = html.escape(event_title)
    safe_inst = html.escape(institution_name)
    safe_intro = html.escape(intro).replace("\n", "<br>")
    safe_url = html.escape(feedback_url, quote=True)

    html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#f4f6f9;font-family:Arial,Helvetica,sans-serif;color:#1f2937;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:6px;overflow:hidden;">
    <tr>
      <td style="background:#1b365d;padding:20px 24px;color:#ffffff;">
        <div style="font-size:12px;opacity:0.85;letter-spacing:0.4px;">{safe_inst}</div>
        <div style="font-size:18px;font-weight:700;margin-top:4px;">Event Feedback Request</div>
      </td>
    </tr>
    <tr>
      <td style="padding:24px;font-size:14px;line-height:1.6;">
        <p style="margin:0 0 12px;">Dear <strong>{safe_name}</strong>,</p>
        <p style="margin:0 0 16px;">{safe_intro}</p>
        <p style="margin:0 0 20px;padding:12px 14px;background:#f8fafc;border-left:3px solid #1b365d;font-size:13px;">
          <strong>Event:</strong> {safe_event}<br>
          <strong>Takes:</strong> Under 1 minute (5 simple questions + 1 optional note)
        </p>
        <p style="margin:0 0 20px;text-align:center;">
          <a href="{safe_url}" style="display:inline-block;background:#1b365d;color:#ffffff;text-decoration:none;font-weight:600;padding:11px 24px;border-radius:4px;">
            Share Your Feedback
          </a>
        </p>
        <p style="margin:0;font-size:12px;color:#64748b;">
          If the button does not work, copy and open this link in your browser:<br>
          <a href="{safe_url}" style="color:#1b365d;word-break:break-all;">{safe_url}</a>
        </p>
        <p style="margin:20px 0 0;font-size:13px;color:#334155;">
          Warm regards,<br><strong>{safe_inst}</strong>
        </p>
      </td>
    </tr>
  </table>
</body>
</html>"""

    send_email(recipient_email, final_subject, text_body, html_body)
