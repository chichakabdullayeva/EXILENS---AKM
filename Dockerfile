# EXILENS React + FastAPI image. The API serves the built SPA from the same origin.
# Build: docker build -t exilens:local .     (context = product/)

FROM node:22-alpine AS web
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN cd frontend && npm ci --no-audit --no-fund
COPY backend/app/translations.tsv ./backend/app/translations.tsv
COPY frontend/ ./frontend/
RUN cd frontend && npm run build

FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EXILENS_FRONTEND_DIST=/srv/exilens/web \
    EXILENS_SECURE_COOKIES=1
WORKDIR /srv/exilens
COPY backend/requirements.txt ./
# tor: only started by the worker when DARKWEB_TOR_ENABLED is on (SOCKS on 127.0.0.1, never published).
RUN apt-get update && apt-get install -y --no-install-recommends tor \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 exilens \
    && install -d -o exilens -g exilens -m 700 .sessions
COPY --chown=exilens:exilens backend/app/ app/
COPY --chown=exilens:exilens backend/api/ api/
COPY --chown=exilens:exilens backend/branding/ branding/
COPY --chown=exilens:exilens backend/monitor.py ./
COPY --from=web --chown=exilens:exilens /build/frontend/dist/ web/
USER exilens
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
