# Coolify Deployment Handover — College Workspace ERP

This guide separates **Developer Laptop** tasks from **Group Leader (Coolify Server)** tasks and covers diagnostics for the `event-manager is unhealthy` startup error on commit `6e030c8`.

---

## 1. Why `event-manager` Becomes Unhealthy in ~5 Seconds

> **Important honesty note:** Remote Coolify container logs are not accessible from this laptop, so the exact line emitted on your server **must be confirmed** using the diagnostic commands in Section 2 below.

However, a container that fails within **~5 seconds** (far faster than the `start_period: 20s` + `3 × 30s` healthcheck retries) means **the Gunicorn/Python process crashed during startup**, before listening on port `5001`. Three real startup crash vectors were reproduced and hardened locally:

1. **Missing or short runtime secrets (most likely on Coolify):**  
   In commit `6e030c8`, `docker-compose.yml` uses `${VAR:-}` so builds succeed without runtime secrets, and `event-manager` strictly **fails closed** at startup (`RuntimeError`) if any of `SECRET_KEY`, `JWT_SECRET_KEY`, or `CERTIFICATE_API_KEY` is missing, empty, or shorter than 16 characters at **runtime**.
2. **Empty-string integer environment variables (`ValueError` crash — fixed):**  
   If Coolify injects an optional integer variable as an empty string (e.g., `JWT_EXPIRES_HOURS=` or `MAX_CONTENT_LENGTH_MB=`), `int(os.getenv(..., "12"))` crashed on import with `ValueError: invalid literal for int() with base 10: ''`. Added safe `_env_int()` parsing in **both** `Event_management/backend/config/settings.py` and `certificate-automation/app_config.py`.
3. **Multi-worker SQLite startup race (fixed):**  
   `Event_management/Dockerfile` previously ran `gunicorn --workers 2`, causing two workers to execute `db.create_all()` simultaneously on a fresh SQLite DB. Switched to `--workers 1 --worker-class gthread --threads 8 --timeout 120` in both `Event_management/Dockerfile` and `docker-compose.yml` (matches `certificate-automation`, handles concurrency cleanly on both SQLite and PostgreSQL, halves RAM).
4. **Additional hardening:**
   - `/api/health` in Event Manager now runs a real `SELECT 1` DB readiness probe (`200` with `{"status":"ok","service":"event-manager-api","database":"ok"}` or `503` if DB is unreachable — no secrets exposed).
   - Normalized `certificate-automation/Dockerfile` line endings from CRLF to LF.
   - No domain (including `xplain.in`) is hardcoded anywhere; everything is environment-driven.

---

## 2. Diagnostic Commands for the Group Leader (Run on Coolify Server)

If `event-manager` fails again, run these on the Coolify server (replace `<project-dir-or-name>` if needed) to read the **exact** startup error:

```bash
# Find the event-manager container name
docker ps -a --filter "name=event-manager" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

# Read the exact startup crash / Python traceback (safe: app never prints secret values)
docker logs --tail=200 <event-manager-container-name>

# Inspect Docker healthcheck status and last probe output
docker inspect --format '{{json .State.Health}}' <event-manager-container-name>

# Also check Compose-level logs if running directly via CLI
docker compose ps
docker compose logs --tail=200 event-manager
docker compose logs --tail=200 certificate-automation
docker compose logs --tail=200 gateway
```

What the log line means:
- `RuntimeError: Event Manager refused to start ... Missing required runtime secret(s): ...` → Set those exact variables as **Runtime** Environment Variables in Coolify (see Section 4).
- `OperationalError: could not connect to server` / `psycopg2` error → Check `DATABASE_URL` format and network reachability (or omit `DATABASE_URL` to use the persistent SQLite volume).
- `PermissionError` on `/app/backend/instance` or `/app/backend/uploads` → Check mounted volume permissions.

---

## 3. Architecture & Ports

| Service | Internal Port | Public Domain? | Purpose |
| :--- | :---: | :---: | :--- |
| `gateway` | `8080` | **Yes** (`https://<your-domain>`) | Nginx reverse proxy + unified native React 18 SPA |
| `event-manager` | `5001` | **No** (internal only) | Auth/SSO, events, registrations, attendance, users, reports |
| `certificate-automation` | `5002` | **No** (internal only) | Universal Excel/CSV import, templates, Playwright PDFs, emails |

Internal Docker DNS URLs (already set in `docker-compose.yml`):
- `gateway` → `http://event-manager:5001` and `http://certificate-automation:5002`
- `certificate-automation` → `http://event-manager:5001`
- `event-manager` → `http://certificate-automation:5002`

Persistent named volumes (auto-created by Compose):
- `event_manager_db` → `/app/backend/instance`
- `event_manager_uploads` → `/app/backend/uploads`
- `cert_data` → `/app/data` (SQLite DB, uploaded Excel lists, import staging, custom logos/backgrounds, CSV reports)
- `cert_files` → `/app/certificates`
- `cert_config` → `/app/config`
- `cert_signatures` → `/app/static/signatures`

---

## 4. Required Coolify Environment Variables (Runtime Only)

Leave **Available at Buildtime** **unchecked** for all backend secrets.

| Variable | Required | Value |
| :--- | :---: | :--- |
| `SECRET_KEY` | **Yes** | 64-char random hex (unique) |
| `JWT_SECRET_KEY` | **Yes** | 64-char random hex (shared identically by both services via Compose) |
| `CERTIFICATE_API_KEY` | **Yes** | 48-char random hex (shared identically by both services via Compose) |
| `CORS_ORIGINS` | **Yes** | Exact public HTTPS origin, e.g. `https://<your-confirmed-domain>` (no trailing slash) |
| `AUTH_COOKIE_SECURE` | **Yes** | `true` (when served over HTTPS) |
| `DATABASE_URL` | Optional | Leave unset for persistent SQLite volume, or set PostgreSQL URL |
| `EMAIL_ADDRESS` / `EMAIL_APP_PASSWORD` | Optional | SMTP SSL/TLS credentials (if outbound port `465`/`587` is open) |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL` | Optional | HTTPS email API (port `443`) if SMTP ports are blocked |

> When the production domain (e.g., under `xplain.in` or a subdomain) is confirmed, update **only**:
> 1. Coolify domain field on the **`gateway`** service (port **`8080`**).
> 2. `CORS_ORIGINS=https://<confirmed-domain>` (no trailing slash).
> 3. Redeploy — no code changes required.

---

## 5. Task Split

### Developer Laptop (You)
1. Push the updated files to GitHub `main` (see commands in final report).
2. Share the generated production secrets with your group leader over a **secure private channel** (never commit or post in public chat/GitHub).

### Group Leader (Coolify Server)
1. In Coolify → Resource → **Source**, confirm Repository is `https://github.com/pranavsurya9370-ux/college_workspace.git`, Branch is `main`, Commit is **blank** (latest `main`).
2. Confirm **Docker Compose Location** is `/docker-compose.yml` (do **not** use `docker-compose.local.yml`).
3. Add the **Runtime** Environment Variables from Section 4 (minimum 16 chars each; 48–64 hex chars recommended).
4. Assign the HTTPS domain **only** to the **`gateway`** service (internal port **`8080`**).
5. Click **Deploy** / **Force Rebuild**.
6. If any container fails, run the Section 2 `docker logs` command and share the traceback.

---

## 6. Verification Summary (Local)

| Check | Result |
| :--- | :--- |
| `docker compose -f docker-compose.yml --env-file NUL config --quiet` | **Passed (exit 0)** |
| `docker compose -f docker-compose.yml -f docker-compose.local.yml config --quiet` | **Passed (exit 0)** |
| Event Manager fresh-DB production boot with empty optional int env vars + DB `SELECT 1` `/api/health` | **Passed (`200`, `database: ok`)** |
| Certificate Automation production boot with empty optional int env vars + `/api/health` | **Passed (`200`)** |
| Event Manager fail-closed startup with missing secrets | **Passed (exit 1)** |
| Event Manager `pytest` suite | **Passed (3 / 3)** |
| `certificate-automation/Dockerfile` line endings | **Normalized to LF** |
| `docker compose build`, `docker compose up -d`, `docker compose ps`, container logs | **Not executed locally** — Docker Desktop daemon is not running on this Windows machine (`dockerDesktopLinuxEngine` pipe not found). |


---

## Post-Event Feedback & Payment Gateway Setup on Coolify

The integrated Event Manager now includes:
- **Post-Event Feedback (`/admin/feedback` + public `/feedback/<token>`):** Send 5-question feedback invitations with an optional genuine participant note via email (or click **Generate Links Only** to share links manually). Track delivery status, live rating averages, notes, and export `.xlsx` reports.
- **Payment Gateway (`/admin/payments` + Student Event Checkout):** Supports **Razorpay** instant online checkout (UPI/Cards/NetBanking with server-side HMAC-SHA256 verification) **and** **College UPI / Manual UTR Verification** (configurable in **Admin → Settings → Payment Gateway & College UPI Settings**).

### Optional Coolify Runtime Environment Variables (`event-manager`)

All variables below are optional at build time and safe with `:-` defaults in `docker-compose.yml`:

| Variable | Purpose |
| --- | --- |
| `PUBLIC_APP_URL` | Public HTTPS URL used inside feedback emails (e.g., `https://event.xplain.in`). |
| `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`, `SMTP_HOST`, `SMTP_PORT` | SMTP email delivery (shared automatically with `certificate-automation`). |
| `RESEND_API_KEY`, `RESEND_FROM_EMAIL` | Alternative HTTPS email delivery (port 443) if SMTP ports are blocked. |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Enables instant Razorpay Test/Live checkout on paid events (`registration_fee > 0`). Leave empty to use College UPI / Manual UTR verification. |
| `RAZORPAY_WEBHOOK_SECRET` | Optional webhook verification secret for `POST /api/payments/webhook`. |

### Database Compatibility
- New tables (`feedback_requests`, `feedback_responses`, `payments`) are created automatically by `db.create_all()` on startup — safe for both SQLite and PostgreSQL, with **zero changes to existing tables or data**.
