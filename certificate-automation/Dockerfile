FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    CERTIFICATE_DISTRIBUTION_DB=/app/data/distribution.sqlite3 \
    PORT=5000

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system certificate \
    && useradd --system --gid certificate --home-dir /app certificate \
    && mkdir -p \
        /app/config \
        /app/data/student_lists \
        /app/certificates/html \
        /app/certificates/pdf \
        /app/certificates/distribution \
        /app/static/signatures \
        /app/input \
        /app/logs \
        /ms-playwright \
    && chown -R certificate:certificate /app /ms-playwright

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache/pip

COPY --chown=certificate:certificate . .

USER certificate

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '5000') + '/api/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --worker-class gthread --threads 8 --timeout 120 --access-logfile - --error-logfile - app:app"]
