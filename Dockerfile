# Production image: one service serves the API and the built SPA from the same origin.
#   docker build -t test-execution-insights .
# Render builds this file (render.yaml). Local development still uses docker-compose.yml, which
# builds backend/Dockerfile with live code and the Vite dev server.

# ---------------------------------------------------------------- 1. frontend build
FROM node:20-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend-contract /src/frontend-contract
COPY frontend/ ./
# Types are generated from the committed OpenAPI contract, then type-checked and bundled.
RUN npm run gen:api && npm run build

# ---------------------------------------------------------------- 2. runtime
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    STATIC_DIR=/app/static \
    WEB_CONCURRENCY=2

WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --retries 10 --timeout 120 -r requirements.txt

COPY backend/ ./
# Precompile the app's bytecode at build time (PYTHONDONTWRITEBYTECODE stops it at runtime).
RUN python -m compileall -q -j 0 /app/app /app/alembic /app/scripts
COPY --from=frontend /src/frontend/dist /app/static

RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

EXPOSE 8000
# Migrations, then gunicorn + uvicorn workers on $PORT (Render sets it; 8000 locally).
CMD ["sh", "scripts/start.sh"]
