import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from app.models.settings import AppSetting

_RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"


def get_razorpay_credentials() -> tuple[str, str, str]:
    key_id = (os.getenv("RAZORPAY_KEY_ID") or "").strip()
    key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or "").strip()
    webhook_secret = (os.getenv("RAZORPAY_WEBHOOK_SECRET") or "").strip()
    return key_id, key_secret, webhook_secret


def is_razorpay_configured() -> bool:
    key_id, key_secret, _ = get_razorpay_credentials()
    return bool(key_id and key_secret)


def get_college_upi_settings() -> dict:
    raw = AppSetting.get_value("payment_settings", {}) or {}
    return {
        "upi_id": str(raw.get("upi_id") or "").strip(),
        "upi_payee_name": str(raw.get("upi_payee_name") or "").strip(),
        "payment_instructions": str(raw.get("payment_instructions") or "").strip(),
    }


def get_public_payment_config() -> dict:
    key_id, _, webhook_secret = get_razorpay_credentials()
    rp_enabled = is_razorpay_configured()
    upi = get_college_upi_settings()
    return {
        "razorpay_enabled": rp_enabled,
        "razorpay_mode": ("live" if key_id.startswith("rzp_live_") else "test") if rp_enabled else None,
        "webhook_configured": bool(webhook_secret),
        "upi_configured": bool(upi["upi_id"]),
        "upi_id": upi["upi_id"],
        "upi_payee_name": upi["upi_payee_name"],
        "payment_instructions": upi["payment_instructions"],
        "currency": "INR",
    }


def create_razorpay_order(amount_paise: int, receipt: str, notes: dict | None = None) -> dict:
    key_id, key_secret, _ = get_razorpay_credentials()
    if not key_id or not key_secret:
        raise RuntimeError(
            "Razorpay is not configured. Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in environment variables."
        )

    auth_token = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    payload = {
        "amount": int(amount_paise),
        "currency": "INR",
        "receipt": str(receipt)[:40],
        "notes": {k: str(v)[:100] for k, v in (notes or {}).items()},
    }

    req = urllib.request.Request(
        _RAZORPAY_ORDERS_URL,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Basic {auth_token}",
            "Content-Type": "application/json",
            "User-Agent": "CollegeWorkspaceERP/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            detail = (body.get("error") or {}).get("description") or ""
        except Exception:
            detail = ""
        raise RuntimeError(
            f"Razorpay order creation failed (HTTP {exc.code}){': ' + detail if detail else ''}."
        ) from exc


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    _, key_secret, _ = get_razorpay_credentials()
    if not key_secret or not order_id or not payment_id or not signature:
        return False
    message = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(key_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    _, _, webhook_secret = get_razorpay_credentials()
    if not webhook_secret or not signature:
        return False
    expected = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())
