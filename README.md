# College Event Management System (with Integrated Certificate Automation)

A unified, role-based college ERP web application where **Event Manager** is the primary application and **Certificate Automation** operates as a **native inbuilt module** — **one login, one dashboard, one sidebar, zero iframes, and zero external redirects**.

Both modular backends and their databases remain cleanly separated and communicate securely server-to-server using `X-API-Key` plus shared `HS256` JWT / `HttpOnly` SSO cookies.

---

## Architecture

```
Browser (Admin / Coordinator / Student)
   └── http://127.0.0.1:8080  (Single Unified URL — Gateway / Nginx)
         ├── /*           -> Unified Native React 18 SPA (Event_management/frontend/dist)
         │                     ├── Dashboard (live combined Event + Certificate KPIs)
         │                     ├── Events (+ inbuilt Certificates section inside each Event!)
         │                     ├── Participants, Registrations & Attendance
         │                     ├── Certificates (Manage + Event Sync + Universal Excel/CSV Import Wizard)
         │                     ├── Certificate Templates (Content, Styling, Logo, Background & Signatories)
         │                     ├── Email History (Pending Queue, Message Editor & Persistent Logs)
         │                     ├── Reports & User Management (Admin + Coordinator Directory)
         │                     └── Student Portal (Browse Events, My Registrations, My Certificates)
         ├── /api/*       -> Event Manager API (Flask :5001 -> event_manager.db / PostgreSQL)
         └── /api/ca/*    -> Certificate Automation API (Flask :5002 -> distribution.sqlite3)
                               └── Server-to-server X-API-Key sync -> Event Manager /api/certificate/*
```

### Preserved Standalone Assets & Databases
- **Event Manager DB:** `Event_management/backend/instance/event_manager.db` (PostgreSQL-ready via `DATABASE_URL`).
- **Certificate Automation DB:** `certificate-automation/data/distribution.sqlite3` (all existing batches, certificates, templates, signatures, and email logs preserved).
- **Standalone legacy Certificate Automation UI:** Still preserved untouched under `certificate-automation/frontend/` (optional fallback).

---

## Key Features Integrated

1. **Common Authentication & RBAC** (`Admin`, `Coordinator`, `Student`)
   - Single login via Event Manager `/api/auth/*` setting an `HttpOnly; SameSite=Lax` SSO cookie (`college_erp_token`) while still supporting `Authorization: Bearer` headers.
   - Fail-closed JWT + RBAC enforcement on **all** backend APIs (Admin-only for user management, portal settings, certificate templates, logo/background, and signatory signatures; Students can only view/download their own issued PDF certificates matched by verified email).
2. **Event Management + Inbuilt Certificates Section**
   - Full Event CRUD, posters, shareable registration links, capacity & duplicate checks, approval/rejection, individual & bulk attendance, coordinator directory, department/category config, reports, and Excel exports.
   - Inside every **Event Detail page**: filter `Eligible (Attended)` / `Approved` / `All Registered`, select individual or all participants, **sync directly to Certificate Automation** (no Excel download/re-upload!), view live `Certificate ID` / `PDF` / `Email` status, preview HTML, download PDF/ZIP, and send emails.
3. **Universal Excel / CSV Import Wizard**
   - Supports `.xlsx` and `.csv` (macros/formulas are **never** executed; clear error messages for legacy `.xls`, encrypted, or corrupted files).
   - Multi-file upload → worksheet selector → header row detection & data preview → smart automatic column mapping → manual override dropdowns → custom template placeholders → row validation & **inline editing** → save under a unique batch ID (never overwrites existing batches).
4. **Certificate Template & Signatory Editor**
   - Editable college name, foundation, established year, heading, subheading, description, organization label, default course, date.
   - Dynamic **font family, heading/name sizes, alignment, border style, primary/border/text/background colors**.
   - **College logo upload**, optional **background image upload/remove**, and **3 signatory slots** with JPG/JPEG/PNG signature uploads.
   - Live server-rendered preview matching the final Playwright PDF 100%.
5. **Email Distribution & Persistent History**
   - Pending queue automatically excludes `Sent` records (while preserving participants in their original batch/event) and displays them in **Delivery History**.
   - Supports individual, selected, pending-all, retry-failed, customizable message template with live preview, explicit resend confirmation, job progress polling, and both **Gmail SMTP** (local/paid) and **Resend HTTPS API** (Render Free tier).
6. **Unified User Management (Admin)**
   - List/search/filter users, create accounts, change roles safely (prevents self-demotion/last-admin lockout), activate/deactivate accounts, plus Coordinator Directory & event assignment.
7. **Unified Live Dashboard**
   - Real backend KPIs: Total Events, Upcoming, Completed, Registrations, Attended Participants, Certificates Generated, Certificates Sent, Pending Certificates, Failed Emails, plus Recent Events, Recent Registrations, and Recent Certificate Activity.

---

## Local Startup (Windows)

```powershell
.\start-workspace.ps1
```

Rebuild the unified frontend after edits:

```powershell
.\start-workspace.ps1 -BuildFrontends
```

Open **http://127.0.0.1:8080** in your browser.

---

## Environment Configuration

See `Event_management/.env.example` and `certificate-automation/.env.example` (never commit real `.env` files):

- **Shared between both services:** `JWT_SECRET_KEY`, `CERTIFICATE_API_KEY`, `AUTH_COOKIE_NAME=college_erp_token`
- **Event Manager:** `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `AUTH_COOKIE_SECURE`
- **Certificate Automation:** `AUTH_REQUIRED=true`, `EVENT_MANAGER_API_URL`, `CERTIFICATE_DISTRIBUTION_DB`, `EMAIL_ADDRESS` + `EMAIL_APP_PASSWORD` (SMTP) **or** `RESEND_API_KEY` + `RESEND_FROM_EMAIL` (HTTPS port 443)

---

## Docker Compose & Render Deployment

- **Docker Compose:** `docker compose up --build -d` (uses root `docker-compose.yml` with persistent volumes for both separate databases).
- **Render (Free Tier):** Follow [RENDER_DEPLOY.md](RENDER_DEPLOY.md) with root [render.yaml](render.yaml).
