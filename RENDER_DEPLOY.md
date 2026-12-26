# Deploying Centralized College Workspace ERP on Render (Free Tier)

Everything is pre-configured in [render.yaml](render.yaml), [certificate-automation/Dockerfile](certificate-automation/Dockerfile), and [portal-shell/nginx.conf.template](portal-shell/nginx.conf.template) to run on **Render Free**.

---

## Step 1 — Push One Root Git Repository to GitHub

Currently `Event_management/.git` and `certificate-automation/.git` exist as nested Git repos, while the root folder is not yet a Git repo. Before pushing:

1. Move both nested `.git` folders to a backup location outside `college_workspace/` so Git does not treat those folders as empty submodules.
2. Verify `.gitignore` excludes `.env`, `**/.env`, `backups/`, `node_modules/`, and `venv/`.
3. From `college_workspace/`:

```powershell
git init
git add .
git status   # Confirm NO .env files or backups/ are staged!
git commit -m "Initial unified College Workspace ERP"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

---

## Step 2 — Deploy the Blueprint on Render

1. Go to **Render Dashboard** → **New** → **Blueprint**.
2. Select your GitHub repository. Render will automatically detect `render.yaml` and create:
   - `event-manager-db` (PostgreSQL, Free)
   - `college-event-manager` (Docker Web Service, Free)
   - `college-certificate-automation` (Docker Web Service, Free)
   - `college-erp-gateway` (Docker Web Service, Free — **your one public URL**)

3. Generate two strong random secrets locally (do **not** commit or share them):
   - `JWT_SECRET_KEY` (same value for **both** `college-event-manager` and `college-certificate-automation`)
   - `CERTIFICATE_API_KEY` (same value for **both** `college-event-manager` and `college-certificate-automation`)

4. During Blueprint creation (or right after, once Render displays the exact assigned `.onrender.com` URLs), fill in:

| Service | Variable | Value |
| :--- | :--- | :--- |
| `college-event-manager` | `JWT_SECRET_KEY` | Strong random secret (shared with CA) |
| `college-event-manager` | `CERTIFICATE_API_KEY` | Strong random key (shared with CA) |
| `college-event-manager` | `CORS_ORIGINS` | `https://<gateway-name>.onrender.com` |
| `college-certificate-automation` | `JWT_SECRET_KEY` | **Exact same** value as Event Manager |
| `college-certificate-automation` | `CERTIFICATE_API_KEY` | **Exact same** value as Event Manager |
| `college-certificate-automation` | `EVENT_MANAGER_API_URL` | `https://<event-manager-name>.onrender.com` |
| `college-certificate-automation` | `CORS_ORIGINS` | `https://<gateway-name>.onrender.com` |
| `college-certificate-automation` | `RESEND_API_KEY` | Optional — Resend API key (HTTPS port 443) |
| `college-certificate-automation` | `RESEND_FROM_EMAIL` | Optional — verified sender (e.g. `onboarding@resend.dev` for testing) |
| `college-erp-gateway` | `EVENT_MANAGER_ORIGIN` | `https://<event-manager-name>.onrender.com` (no trailing slash) |
| `college-erp-gateway` | `CERT_AUTOMATION_ORIGIN` | `https://<cert-automation-name>.onrender.com` (no trailing slash) |

5. Trigger a manual redeploy if you updated any `sync: false` URLs after the first build.

---

## Step 3 — First-Run Setup & Verification

1. Open **`https://<gateway-name>.onrender.com`**.
   - Note: Free services sleep after 15 minutes of inactivity. The very first request after idle can take **30–60 seconds** while backends wake up.
2. Complete **Initial Administrator Setup** (the fresh Render PostgreSQL DB starts empty).
3. Test:
   - Sign in once → verify Unified Dashboard loads KPIs from both services.
   - Create an event, register a test student, mark attendance **Present**.
   - Open **Certificate Automation → Import & Batches → Import from Event Manager** and sync the event.
   - Generate a single certificate PDF.

---

## Free-Tier Limitations to Keep in Mind

- **Ephemeral filesystem:** On Render Free, `certificate-automation`'s SQLite database (`distribution.sqlite3`), generated PDFs, uploaded signatures, JSON config edits, and Event Manager poster images **reset on every redeploy or spin-down**. (Event Manager's users/events/registrations/attendance persist in Render Postgres!)
- **Free Postgres expiry:** Render Free PostgreSQL databases expire after **30 days** unless upgraded or recreated.
- **Playwright RAM (512 MB limit):** Render Free gives 512 MB RAM per service. Generate **single certificates or small batches** rather than huge bulk ZIPs to avoid out-of-memory restarts.
- **Email delivery:** Render Free blocks outbound SMTP ports (`25`, `465`, `587`), so Gmail App Password SMTP will time out. This repo now includes optional **Resend HTTPS API** support (`RESEND_API_KEY` + `RESEND_FROM_EMAIL` over port `443`) in `certificate-automation/email_service.py` — no extra Python packages needed. Local Windows still uses Gmail SMTP automatically when `RESEND_API_KEY` is unset.
