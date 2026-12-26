"""Server-to-server integration client for Event Manager's certificate APIs.

Reads eligible participants from Event Manager using X-API-Key (never exposed
to the browser) and maps them into Certificate Automation's student/certificate
schema with full source traceability for idempotent re-syncs.
"""

import json
import re
import urllib.error
import urllib.request

import app_config

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class BridgeError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _request_json(path: str, timeout: int = 15) -> dict:
    base_url = (app_config.EVENT_MANAGER_API_URL or "").strip().rstrip("/")
    api_key = (app_config.CERTIFICATE_API_KEY or "").strip()

    if not base_url:
        raise BridgeError(
            "Event Manager integration URL is not configured (EVENT_MANAGER_API_URL).",
            503,
        )
    if not api_key:
        raise BridgeError(
            "Event Manager API key is not configured (CERTIFICATE_API_KEY).",
            503,
        )

    url = f"{base_url}{path}"
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "X-API-Key": api_key,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("error"):
                detail = str(body["error"])
        except Exception:
            detail = ""

        if exc.code in (401, 403):
            raise BridgeError(
                detail or "Authentication with Event Manager failed. Verify CERTIFICATE_API_KEY matches on both services.",
                502,
            ) from exc
        if exc.code == 404:
            raise BridgeError(detail or "Event not found in Event Manager.", 404) from exc
        raise BridgeError(
            detail or f"Event Manager returned HTTP {exc.code}.",
            502,
        ) from exc
    except urllib.error.URLError as exc:
        raise BridgeError(
            "Unable to reach Event Manager service. Ensure it is running and EVENT_MANAGER_API_URL is correct.",
            502,
        ) from exc
    except (TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise BridgeError(
            "Failed to read a valid response from Event Manager.",
            502,
        ) from exc


def fetch_event_manager_events() -> dict:
    return _request_json("/api/certificate/events")


def fetch_eligible_participants(event_id: int, mode: str = "eligible") -> dict:
    if not isinstance(event_id, int) or event_id <= 0:
        raise BridgeError("A valid positive event ID is required.", 400)
    safe_mode = mode if mode in {"eligible", "approved", "all"} else "eligible"
    suffix = f"?mode={safe_mode}" if safe_mode != "eligible" else ""
    return _request_json(f"/api/certificate/events/{event_id}/eligible{suffix}")


def map_participants_for_certificate_batch(event_info: dict, participants: list) -> list[dict]:
    """Map Event Manager JSON participant payloads into CA student records."""
    event_id = event_info.get("id")
    event_name = str(event_info.get("event_name") or "").strip()
    event_date = str(event_info.get("event_date") or "").strip()
    organizer = str(event_info.get("organizer") or "").strip()
    venue = str(event_info.get("venue") or "").strip()

    mapped = []
    for index, row in enumerate(participants or [], start=1):
        if not isinstance(row, dict):
            continue
        name = str(row.get("student_name") or "").strip()
        email = str(row.get("student_email") or "").strip().lower()
        validation_error = ""
        if not name:
            validation_error = "Student name is required."
        elif not email or not _EMAIL_PATTERN.fullmatch(email):
            validation_error = "Invalid student email address."

        details = {
            "event_name": event_name,
            "issue_date": event_date,
            "organization_name": organizer,
            "source_system": "event_manager",
            "source_event_id": str(event_id or ""),
            "source_registration_id": str(row.get("registration_id") or ""),
            "prn": str(row.get("prn") or "").strip(),
            "department": str(row.get("department") or "").strip(),
            "academic_year": str(row.get("academic_year") or "").strip(),
            "venue": venue,
        }
        mapped.append({
            "name": name,
            "original_name": name,
            "email": email,
            "course": event_name,
            "certificate_details": details,
            "source_row": index,
            "validation_error": validation_error,
        })
    return mapped
