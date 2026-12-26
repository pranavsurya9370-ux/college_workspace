# Docker and Coolify deployment

## Coolify

Deploy `docker-compose.yml` without the local override. In Coolify, configure
the public domain on the `frontend` service, using the domain
`https://<your-domain>` and the service/container port `8080` with HTTP as the
upstream protocol. Nginx listens on port `8080` inside the frontend container;
Compose does not publish that port on the server host.

Do not assign a public domain to the `backend` service. The frontend and
backend share Compose's internal network, and Nginx forwards `/api/` requests
to `http://backend:5000`. The backend listens on port `5000` and is not
published to the host.

Keep Coolify's existing `EMAIL_ADDRESS` and `EMAIL_APP_PASSWORD` environment
variables configured as secrets. The Compose-managed volumes continue to
store application data, certificates, configuration, signatures, and input
files.

## Local Compose deployment

To keep the frontend available at `http://localhost:8080` during local testing,
use the local-only override explicitly:

```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build -d
Invoke-RestMethod http://localhost:8080/api/health
docker compose -f docker-compose.yml -f docker-compose.local.yml exec -T frontend wget -q -O - http://backend:5000/api/health
```

The first request checks the frontend's Nginx API proxy; the second checks
backend reachability from the frontend container over Compose's internal
network. The override binds only to localhost. If port `8080` is busy locally,
set `$env:FRONTEND_HOST_PORT = "18080"` before starting and use
`http://localhost:18080/api/health` for the first request. The override is not
included in the Coolify deployment unless explicitly selected.

Stop the local deployment without deleting its persistent volumes:

```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml down
```
