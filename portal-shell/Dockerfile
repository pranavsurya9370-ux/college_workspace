# Multi-stage build for the Unified Native College Event Manager + Certificate Automation app
# Uses Node 22 (required by Vite 8 in certificate-automation/frontend and supported by Vite 6)
FROM node:22-alpine AS events-builder
WORKDIR /build
COPY Event_management/frontend/package*.json ./
RUN npm ci
COPY Event_management/frontend/ ./
ENV VITE_BASE_PATH=/
ENV VITE_API_BASE_URL=/api
ENV VITE_CERT_API_BASE_URL=/api/ca
RUN npm run build

FROM node:22-alpine AS certs-builder
WORKDIR /build
COPY certificate-automation/frontend/package*.json ./
RUN npm ci
COPY certificate-automation/frontend/ ./
ENV VITE_BASE_PATH=/modules/certificates/
ENV VITE_API_BASE=/api/ca
RUN npm run build

FROM nginx:1.27-alpine
# Only substitute our three upstream/port vars so Nginx keeps $host, $uri, $proxy_host, etc.
ENV PORT=8080 \
    EVENT_MANAGER_ORIGIN=http://event-manager:5001 \
    CERT_AUTOMATION_ORIGIN=http://certificate-automation:5002 \
    NGINX_ENVSUBST_FILTER="^(PORT|EVENT_MANAGER_ORIGIN|CERT_AUTOMATION_ORIGIN)$"
COPY portal-shell/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY portal-shell/static/ /usr/share/nginx/shell/
COPY --from=events-builder /build/dist/ /usr/share/nginx/events/
COPY --from=certs-builder /build/dist/ /usr/share/nginx/certificates/
EXPOSE 8080
# Strip accidental trailing slashes on upstream origins (prevents //api/* 404s on Render)
CMD ["sh", "-c", "EVENT_MANAGER_ORIGIN=${EVENT_MANAGER_ORIGIN%/} CERT_AUTOMATION_ORIGIN=${CERT_AUTOMATION_ORIGIN%/} exec /docker-entrypoint.sh nginx -g 'daemon off;'"]

