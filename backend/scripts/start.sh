#!/bin/sh
# Production entrypoint (Dockerfile CMD): migrate, then serve.
#   PORT               set by Render (default 8000)
#   WEB_CONCURRENCY    gunicorn workers (default 2)
#   FORWARDED_ALLOW_IPS  proxies whose X-Forwarded-* headers are trusted. Render's proxy addresses
#                      are not fixed and the container is only reachable through it, so "*" is the
#                      documented setting there; this makes request.client the real client IP
#                      (login rate limit, access logs).
# --preload imports the app once before forking the workers (faster cold start, less memory).
set -eu

alembic -c alembic.ini upgrade head

exec gunicorn app.main:app \
  --worker-class app.worker.ProxyUvicornWorker \
  --workers "${WEB_CONCURRENCY:-2}" \
  --bind "0.0.0.0:${PORT:-8000}" \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-*}" \
  --preload \
  --timeout 60 \
  --graceful-timeout 30 \
  --keep-alive 5
