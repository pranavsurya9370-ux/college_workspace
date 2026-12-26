# Centralized College Workspace ERP

A unified college portal integrating **Event Manager** and **Certificate Automation** with **one common login**, **one common role-based dashboard**, **secure server-to-server synchronization**, and **completely separate databases**.

## Architecture

```
Browser (Admin / Coordinator / Student)
   └── http://127.0.0.1:8080  (Unified ERP Gateway — portal-shell/gateway.py or Nginx)
         ├── /                      -> Unified ERP Shell (Login, Dashboard, RBAC Sidebar, My Certificates)
         ├── /modules/events/*      -> Event Manager UI (React 18 + Vite 6)
         ├── /modules/certificates/*-> Certificate Automation UI (React 19 + Vite 8)
         ├── /api/*                 -> Event Manager API (Flask :5001 -> event_manager.db)
         └── /api/ca/*              -> Certificate Automation API (Flask :5002 -> distribution.sqlite3)
                                           └── Server-to-server pull via X-API-Key -> Event Manager /api/certificate/*
```

### Key Architectural Guarantees
- **Separate Databases:** `Event_management/backend/instance/event_manager.db` and `certificate-automation/data/distribution.sqlite3` remain completely isolated.
- **Single Sign-On (SSO):** Event Manager acts as the Identity Provider, issuing HS256 JWTs stored in an `HttpOnly; SameSite=Lax` cookie (`college_erp_token`) while also supporting `Authorization: Bearer` tokens for API clients.
- **Fail-Closed RBAC:** Certificate Automation protects all non-public `/api/*` routes by default via `auth_middleware.py`:
  - **Admin:** Full access to both modules, template/signatory settings, portal settings, and coordinator deletion.
  - **Coordinator:** Manages events, registrations, attendance, eligible-participant sync, certificate generation, and email distribution (read-only on template/signatory/portal settings).
  - **Student:** Browse/register for events, view registrations, and view/download **only their own** issued PDF certificates matched by verified email.
- **Secure Event Manager → Certificate Automation Sync:** Uses server-side pull (`GET /api/integrations/event-manager/events`, `POST /api/integrations/event-manager/import`) authenticated with `X-API-Key` (`CERTIFICATE_API_KEY`). Credentials are never sent to the browser. Re-syncing is **idempotent** — existing certificate IDs and `Sent` statuses are preserved.

## Quick Start (Local Windows)

```powershell
.\start-workspace.ps1
```

Pass `-BuildFrontends` after editing either React frontend:

```powershell
.\start-workspace.ps1 -BuildFrontends
```

Open **http://127.0.0.1:8080** in your browser.

## Docker Compose Deployment

Create a root `.env` (git-ignored) defining `SECRET_KEY`, `JWT_SECRET_KEY`, `CERTIFICATE_API_KEY`, and optionally `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`, `CORS_ORIGINS`, `AUTH_COOKIE_SECURE=true`. Then run:

```powershell
docker compose up --build -d
```

## Backups

Pre-integration backups of both SQLite databases and `certificate-automation/config/` were saved under `backups/` (git-ignored).
