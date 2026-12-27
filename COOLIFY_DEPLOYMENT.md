# Coolify Deployment Guide — College Workspace ERP

This document covers the complete production deployment audit, root causes resolved, exact Coolify settings, required environment variables, verification results, and troubleshooting steps.

---

## 1. Root Causes Identified

1. **Build-time interpolation failure (`:?` in Compose):**  
   Coolify executes Docker Compose in two phases. During the build phase it runs:
   ```bash
   docker compose --env-file /artifacts/build-time.env build
   ```
   Because `/artifacts/build-time.env` excludes runtime-only secrets, the previous `${SECRET_KEY:?...}`, `${JWT_SECRET_KEY:?...}`, and `${CERTIFICATE_API_KEY:?...}` syntax caused Docker Compose to abort **before building images**.
2. **Coolify deploying an old commit (`95c8c56`):**  
   Commit `95c8c561aed5ce8ea9710e3d53a123fb63f37ff3` still had the build-blocking `:?` syntax. Even after commit `181657d` was pushed to `origin/main`, Coolify repeatedly redeployed the older commit `95c8c56` until explicitly switched/pulled to the latest `main` commit.
3. **Node.js engine mismatch in `portal-shell/Dockerfile`:**  
   `certificate-automation/frontend` uses Vite `8.3.0`, which requires Node `^20.19.0 || >=22.12.0`, while `portal-shell/Dockerfile` previously used `node:20-alpine`. Upgraded both builder stages to `node:22-alpine`.
4. **Ephemeral uploaded template assets (custom logo & background):**  
   `certificate-automation` previously saved uploaded custom logos and backgrounds in `/app/templates/assets` (not mounted as a volume). Moved to `UPLOADED_ASSETS_DIR` inside the persistent `/app/data` volume (`cert_data`).
5. **Chromium shared memory & SQLite concurrency:**  
   - Added `shm_size: "256m"` on `certificate-automation` so headless Playwright Chromium stays stable during PDF rendering.
   - Added SQLite `timeout=30` in Event Manager (`SQLALCHEMY_ENGINE_OPTIONS`) and `--timeout 120` + `HEALTHCHECK` in `Event_management/Dockerfile`.
6. **Random secret fallback in production:**  
   Event Manager previously fell back to `os.urandom(32).hex()` if secrets were unset. Disabled in `FLASK_ENV=production` in favor of strict fail-closed startup validation.

---

## 2. Corrections Implemented

- **[docker-compose.yml](docker-compose.yml):**
  - Replaced `:?` with `:-` on `SECRET_KEY`, `JWT_SECRET_KEY`, and `CERTIFICATE_API_KEY` so image builds succeed with an empty `build-time.env`.
  - Added `ENFORCE_RUNTIME_SECRETS: "true"` on both backends.
  - Internal-only networking (`http://event-manager:5001`, `http://certificate-automation:5002`), `expose`-only ports (no host port conflicts), `shm_size: "256m"` on `certificate-automation`, persistent named volumes, healthchecks, `init: true`, and `no-new-privileges:true`.
- **[docker-compose.local.yml](docker-compose.local.yml):** Localhost-only `127.0.0.1:${PORTAL_PORT:-8080}:8080` override (do **not** use on Coolify).
- **[.dockerignore](.dockerignore):** Blocks `.env`, backups, virtualenvs, `node_modules`, databases, generated PDFs, and signatures from the root Docker build context.
- **[.env.example](.env.example):** Complete documented template with safe placeholders (tracked in Git; real `.env` files are git-ignored).
- **[setup-env.py](setup-env.py):** Idempotent local secret generator (never overwrites existing valid keys, never prints values).
- **[Event_management/backend/config/settings.py](Event_management/backend/config/settings.py) & [app/__init__.py](Event_management/backend/app/__init__.py):** Fail-closed startup validation in production (`RuntimeError` if `SECRET_KEY`, `JWT_SECRET_KEY`, or `CERTIFICATE_API_KEY` is missing or `< 16` chars); SQLite `connect_args={"timeout": 30}`.
- **[Event_management/Dockerfile](Event_management/Dockerfile):** Added `EXPOSE 5000`, `HEALTHCHECK`, and Gunicorn `--timeout 120`.
- **[certificate-automation/app_config.py](certificate-automation/app_config.py), [app.py](certificate-automation/app.py), [certificate_service.py](certificate-automation/certificate_service.py), [universal_import.py](universal_import.py):** Fail-closed startup validation when `ENFORCE_RUNTIME_SECRETS=true`; persistent `UPLOADED_ASSETS_DIR` (`/app/data/template_assets`) and `STAGING_DIR` (`/app/data/import_staging`) inside the persistent `cert_data` volume.
- **[portal-shell/Dockerfile](portal-shell/Dockerfile):** Upgraded builder stages from `node:20-alpine` to `node:22-alpine` (matches Vite 8 requirement).

---

## 3. Required Coolify Environment Variables

Add these in **Coolify → Your Project → Compose Resource → Environment Variables**.

| Variable | Required | Build-time | Runtime | Value / Notes |
| :--- | :---: | :---: | :---: | :--- |
| `SECRET_KEY` | **Yes** | Unchecked | **Checked** | 64-char random hex (Event Manager Flask secret) |
| `JWT_SECRET_KEY` | **Yes** | Unchecked | **Checked** | 64-char random hex (shared identically across both services) |
| `CERTIFICATE_API_KEY` | **Yes** | Unchecked | **Checked** | 48-char random hex (shared identically across both services) |
| `CORS_ORIGINS` | **Yes** | Unchecked | **Checked** | `https://<your-coolify-domain>` (no trailing slash) |
| `AUTH_COOKIE_SECURE` | **Yes** | Unchecked | **Checked** | `true` (Coolify serves HTTPS) |
| `DATABASE_URL` | Optional | Unchecked | Checked | Omit for persistent SQLite volume, or set PostgreSQL URL |
| `EMAIL_ADDRESS` / `EMAIL_APP_PASSWORD` | Optional | Unchecked | Checked | Gmail SMTP (if outbound port `465`/`587` is open) |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL` | Optional | Unchecked | Checked | Resend HTTPS API (port `443`) |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_TIMEOUT` | Optional | Unchecked | Checked | Defaults: `smtp.gmail.com` / `465` / `30` |
| `MAX_UPLOAD_MB` / `MAX_SIGNATURE_MB` | Optional | Unchecked | Checked | Defaults: `32` / `2` |

Generate strong secrets locally (never commit or share):
```powershell
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))"
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_hex(32))"
python -c "import secrets; print('CERTIFICATE_API_KEY=' + secrets.token_hex(24))"
```

> **Important:** None of the backend secrets require **Available at Buildtime**. Do **not** expose secrets as Vite `VITE_*` variables or Docker `ARG`s.

---

## 4. Exact Coolify Configuration

- **Repository:** `https://github.com/pranavsurya9370-ux/college_workspace.git`
- **Branch:** `main` (make sure Coolify is **not** pinned to old commit `95c8c56`!)
- **Build Pack:** Docker Compose
- **Docker Compose Location:** `/docker-compose.yml` (do **not** include `docker-compose.local.yml`)
- **Domains:**
  - `gateway` service → **`https://<your-domain>`**, internal port **`8080`** (HTTP upstream)
  - `event-manager` service → **No public domain** (internal `5001`)
  - `certificate-automation` service → **No public domain** (internal `5002`)
- **Persistent Volumes (auto-managed by Compose):**
  - `event_manager_db` (`/app/backend/instance`)
  - `event_manager_uploads` (`/app/backend/uploads`)
  - `cert_data` (`/app/data` — SQLite DB, uploaded Excel lists, import staging, custom logos/backgrounds, CSV reports)
  - `cert_files` (`/app/certificates`)
  - `cert_config` (`/app/config`)
  - `cert_signatures` (`/app/static/signatures`)

---

## 5. Fixing the Stale Commit (`95c8c56`) in Coolify

If Coolify keeps deploying commit `95c8c561aed5ce8ea9710e3d53a123fb63f37ff3`:
1. In Coolify → your resource → **Source**, verify **Branch** is `main` and **Commit** is blank (not pinned to `95c8c56...`).
2. Save changes.
3. Click **Deploy** / **Force Rebuild** (do not re-run the old failed deployment card from the Deployments history).
4. Confirm in the build log that the checked-out commit SHA matches the latest `origin/main` commit.

---

## 6. Test Results (Executed Locally)

| Test | Result |
| :--- | :--- |
| `docker compose -f docker-compose.yml --env-file NUL config --quiet` (empty `build-time.env`) | **Passed (exit 0)** |
| `docker compose -f docker-compose.yml -f docker-compose.local.yml config --quiet` | **Passed (exit 0)** |
| Event Manager `production` fail-closed with missing secrets | **Passed (exit 1)** |
| Certificate Automation `ENFORCE_RUNTIME_SECRETS=true` fail-closed with missing secrets | **Passed (exit 1)** |
| Certificate Automation valid secrets + persistent `template_assets` + inline HTML preview | **Passed** |
| Event Manager `pytest` suite | **Passed (3 / 3)** |
| Certificate Automation `test_erp_auth_and_sync` | **Passed (6 / 6)** |
| Hardcoded Windows path & localhost audit | **Passed (no production issues)** |
| `docker compose build`, `docker compose up -d`, `docker compose ps` | **Not executed** — Docker Desktop engine daemon is not running on this Windows machine (`dockerDesktopLinuxEngine` pipe not found). |

---

## 7. Troubleshooting

- **`is missing a value` during build:** Coolify is still pulling old commit `95c8c56`. Clear any pinned commit and deploy latest `main`.
- **Container exits immediately with `RuntimeError: ... refused to start`:** Add the listed variable(s) (`SECRET_KEY`, `JWT_SECRET_KEY`, `CERTIFICATE_API_KEY`) as **Runtime** Environment Variables in Coolify (minimum 16 characters, 48–64 hex chars recommended).
- **Login cookie does not persist over HTTPS:** Confirm `AUTH_COOKIE_SECURE=true` and `CORS_ORIGINS=https://<your-domain>` match the exact browser URL.
- **Certificate email delivery fails:** Check whether your Coolify VPS allows outbound SMTP ports `465`/`587`, or switch to `RESEND_API_KEY` + `RESEND_FROM_EMAIL` (HTTPS port `443`).
