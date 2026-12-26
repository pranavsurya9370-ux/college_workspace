"""Lightweight JWT (HS256) authentication & RBAC guard for Certificate Automation.

Uses only the Python standard library (hmac, hashlib, base64, json, time) so no
additional runtime package installation is required. Validates tokens issued by
Event Manager's common auth service via Authorization: Bearer <jwt> OR the
shared HttpOnly SSO cookie (default: college_erp_token).
"""

import base64
import hashlib
import hmac
import json
import time
from flask import current_app, g, jsonify, request

import app_config

VALID_ROLES = {"admin", "coordinator", "student"}
STAFF_ROLES = {"admin", "coordinator"}

PUBLIC_EXACT_PATHS = {
    "/",
    "/api/health",
}
PUBLIC_PREFIXES = (
    "/api/certificate-assets/",
)
STUDENT_ALLOWED_EXACT = {
    "/api/my-certificates",
}
STUDENT_ALLOWED_PREFIX = "/api/my-certificates/"

ADMIN_ONLY_RULES = (
    ("PUT", "/api/settings/template"),
    ("PUT", "/api/settings/signatories"),
)


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def verify_hs256_jwt(token: str, secret: str) -> dict:
    """Strictly verify an HS256 JWT (rejects alg != HS256, expired, or forged tokens)."""
    if not token or not secret:
        raise ValueError("Missing token or signing key.")

    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed JWT token.")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JWT encoding.") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise ValueError("Unsupported JWT signing algorithm.")
    if not isinstance(payload, dict):
        raise ValueError("Invalid JWT payload.")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    expected_b64 = _b64url_encode(expected_sig)
    if not hmac.compare_digest(sig_b64, expected_b64):
        raise ValueError("Invalid JWT signature.")

    now = time.time()
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)):
        raise ValueError("JWT is missing expiration.")
    if now >= float(exp):
        raise ValueError("Token has expired.")

    iat = payload.get("iat")
    if isinstance(iat, (int, float)) and float(iat) > now + 60:
        raise ValueError("JWT issued-at timestamp is invalid.")

    sub = str(payload.get("sub") or "").strip()
    role = str(payload.get("role") or "").strip().lower()
    email = str(payload.get("email") or "").strip().lower()
    if not sub or role not in VALID_ROLES or not email:
        raise ValueError("JWT is missing required identity claims.")

    return {"id": sub, "role": role, "email": email}


def extract_token() -> str:
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_name = current_app.config.get("AUTH_COOKIE_NAME", app_config.AUTH_COOKIE_NAME)
    return (request.cookies.get(cookie_name) or "").strip()


def _is_public_request(path: str) -> bool:
    if request.method == "OPTIONS":
        return True
    if path in PUBLIC_EXACT_PATHS:
        return True
    return any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES)


def _is_student_allowed_route(path: str) -> bool:
    if request.method != "GET":
        return False
    return path in STUDENT_ALLOWED_EXACT or path.startswith(STUDENT_ALLOWED_PREFIX)


def _is_admin_only_route(method: str, path: str) -> bool:
    if (method, path) in ADMIN_ONLY_RULES:
        return True
    if method in {"POST", "DELETE"} and path.startswith("/api/settings/signatories/") and path.endswith("/signature"):
        return True
    if method in {"POST", "DELETE"} and path in {"/api/settings/logo", "/api/settings/background"}:
        return True
    return False


def install_auth_guard(app) -> None:
    """Protect all Certificate Automation API endpoints by default (fail-closed)."""

    @app.before_request
    def _enforce_common_auth():
        g.current_user = None
        path = request.path or "/"

        # Only enforce auth when enabled (defaults to True in app_config).
        auth_required = bool(app.config.get("AUTH_REQUIRED", app_config.AUTH_REQUIRED))
        if not auth_required:
            return None

        if not path.startswith("/api/") or _is_public_request(path):
            return None

        secret = (app.config.get("JWT_SECRET_KEY") or app_config.JWT_SECRET_KEY or "").strip()
        if not secret:
            return jsonify({
                "error": "Certificate Automation authentication is not configured (missing JWT_SECRET_KEY)."
            }), 503

        token = extract_token()
        if not token:
            return jsonify({"error": "Authentication required. Please log in through the College Portal."}), 401

        try:
            user = verify_hs256_jwt(token, secret)
        except ValueError as exc:
            msg = str(exc)
            if "expired" in msg.lower():
                return jsonify({"error": "Session expired. Please log in again."}), 401
            return jsonify({"error": "Invalid authentication token."}), 401

        g.current_user = user
        role = user["role"]

        # Students are restricted strictly to read-only access to their own certificates.
        if _is_student_allowed_route(path):
            return None

        if role not in STAFF_ROLES:
            return jsonify({"error": "Staff permission (Admin or Coordinator) is required."}), 403

        if _is_admin_only_route(request.method, path) and role != "admin":
            return jsonify({"error": "Administrator permission is required to modify certificate settings."}), 403

        return None
