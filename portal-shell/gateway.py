"""Unified College ERP Gateway & Reverse Proxy (Local Development).

Serves ONE unified origin (default http://127.0.0.1:8080):
  /                        -> portal-shell/static (Common Login, Dashboard, ERP Shell)
  /modules/events/*        -> Event_management/frontend/dist
  /modules/certificates/*  -> certificate-automation/frontend/dist
  /api/ca/*                -> Certificate Automation backend (strip /ca prefix -> :5002/api/*)
  /api/*                   -> Event Manager backend (:5001/api/*)

Because all modules share ONE origin, the HttpOnly SSO cookie set at login
works automatically across Event Manager, Certificate Automation, previews,
and file downloads with zero CORS friction and separate databases.
"""

import os
from pathlib import Path
import urllib.error
import urllib.request
from flask import Flask, Response, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = BASE_DIR.parent

SHELL_STATIC_DIR = BASE_DIR / "static"
EVENTS_DIST_DIR = WORKSPACE_ROOT / "Event_management" / "frontend" / "dist"
CERTS_DIST_DIR = WORKSPACE_ROOT / "certificate-automation" / "frontend" / "dist"

EVENT_MANAGER_ORIGIN = os.getenv("EVENT_MANAGER_ORIGIN", "http://127.0.0.1:5001").rstrip("/")
CERT_AUTOMATION_ORIGIN = os.getenv("CERT_AUTOMATION_ORIGIN", "http://127.0.0.1:5002").rstrip("/")

GATEWAY_HOST = os.getenv("GATEWAY_HOST", "127.0.0.1")
GATEWAY_PORT = int(os.getenv("GATEWAY_PORT", "8080"))

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024  # 40 MB for certificate Excel uploads


def _proxy_request(target_base: str, target_path: str) -> Response:
    query = request.query_string.decode("utf-8", errors="ignore")
    url = f"{target_base}{target_path}" + (f"?{query}" if query else "")

    fwd_headers = {}
    for key, value in request.headers.items():
        lk = key.lower()
        if lk in HOP_BY_HOP_HEADERS or lk == "host":
            continue
        fwd_headers[key] = value
    fwd_headers["X-Forwarded-For"] = request.remote_addr or "127.0.0.1"
    fwd_headers["X-Forwarded-Proto"] = request.scheme
    fwd_headers["X-Forwarded-Host"] = request.host

    body = request.get_data() if request.method in {"POST", "PUT", "PATCH", "DELETE"} else None
    req = urllib.request.Request(url, data=body, headers=fwd_headers, method=request.method)

    try:
        resp = urllib.request.urlopen(req, timeout=180)
        status = resp.status
        resp_body = resp.read()
        raw_headers = resp.headers
    except urllib.error.HTTPError as exc:
        status = exc.code
        resp_body = exc.read()
        raw_headers = exc.headers
    except urllib.error.URLError as exc:
        return Response(
            f'{{"error":"Upstream service unavailable: {exc.reason}"}}',
            status=502,
            mimetype="application/json",
        )

    out = Response(resp_body, status=status)
    for key, value in raw_headers.items():
        if key.lower() in HOP_BY_HOP_HEADERS:
            continue
        if key.lower() == "set-cookie":
            out.headers.add("Set-Cookie", value)
        else:
            out.headers[key] = value
    return out


@app.route("/api/ca", defaults={"subpath": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@app.route("/api/ca/<path:subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def proxy_certificate_automation(subpath: str):
    target_path = f"/api/{subpath}" if subpath else "/api"
    return _proxy_request(CERT_AUTOMATION_ORIGIN, target_path)


@app.route("/api", defaults={"subpath": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
@app.route("/api/<path:subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def proxy_event_manager(subpath: str):
    target_path = f"/api/{subpath}" if subpath else "/api"
    return _proxy_request(EVENT_MANAGER_ORIGIN, target_path)


def _serve_spa(dist_dir: Path, subpath: str, missing_msg: str):
    if not dist_dir.is_dir():
        return Response(missing_msg, status=503, mimetype="text/plain")
    if subpath:
        candidate = (dist_dir / subpath).resolve()
        if str(candidate).startswith(str(dist_dir.resolve())) and candidate.is_file():
            return send_from_directory(str(dist_dir), subpath)
    return send_from_directory(str(dist_dir), "index.html")


@app.route("/modules/events", defaults={"subpath": ""})
@app.route("/modules/events/", defaults={"subpath": ""})
@app.route("/modules/events/<path:subpath>")
def serve_events_module(subpath: str):
    return _serve_spa(
        EVENTS_DIST_DIR,
        subpath,
        "Event Manager frontend build not found. Run npm run build in Event_management/frontend.",
    )


@app.route("/modules/certificates", defaults={"subpath": ""})
@app.route("/modules/certificates/", defaults={"subpath": ""})
@app.route("/modules/certificates/<path:subpath>")
def serve_certificates_module(subpath: str):
    return _serve_spa(
        CERTS_DIST_DIR,
        subpath,
        "Certificate Automation frontend build not found. Run npm run build in certificate-automation/frontend.",
    )


@app.route("/", defaults={"subpath": ""})
@app.route("/<path:subpath>")
def serve_unified_app(subpath: str):
    # Serve the single unified native Event Manager + Certificate Automation React 18 SPA
    return _serve_spa(
        EVENTS_DIST_DIR,
        subpath,
        "Unified frontend build not found. Run npm run build in Event_management/frontend.",
    )


if __name__ == "__main__":
    print(f"College ERP Gateway running at http://{GATEWAY_HOST}:{GATEWAY_PORT}")
    print(f"  Event Manager proxy     : /api/*    -> {EVENT_MANAGER_ORIGIN}/api/*")
    print(f"  Certificate Auto. proxy : /api/ca/* -> {CERT_AUTOMATION_ORIGIN}/api/*")
    app.run(host=GATEWAY_HOST, port=GATEWAY_PORT, debug=False, threaded=True)
