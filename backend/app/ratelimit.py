"""Login rate limiting with slowapi, backed by Postgres.

slowapi's default storage is per-process memory: with WEB_CONCURRENCY=2 gunicorn workers each
worker would allow its own 5 attempts. The counters live in the rate_limit_counters table instead,
so the limit is per client IP across every worker and instance. The IP comes from client_ip():
the X-Forwarded-For entry our own proxy added, never the client-controlled left end.

Every POST /auth/login counts as an attempt, successful or not: 5 per minute and 20 per hour per IP.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from limits.storage import Storage
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import SessionLocal
from app.models import RateLimitCounter

LOGIN_LIMIT = "5/minute;20/hour"

_UPSERT = text(
    """
    INSERT INTO rate_limit_counters (key, count, expires_at)
    VALUES (:key, :amount, now() + make_interval(secs => :expiry))
    ON CONFLICT (key) DO UPDATE SET
      count = CASE WHEN rate_limit_counters.expires_at <= now() THEN :amount
                   ELSE rate_limit_counters.count + :amount END,
      expires_at = CASE WHEN rate_limit_counters.expires_at <= now() THEN now() + make_interval(secs => :expiry)
                        ELSE rate_limit_counters.expires_at END
    RETURNING count
    """
)


class PostgresStorage(Storage):
    """limits storage for the fixed-window strategy: one row per (limit, key) window."""

    STORAGE_SCHEME = ["postgres-counters"]

    def __init__(self, uri: str | None = None, wrap_exceptions: bool = False, **options: Any) -> None:
        super().__init__(uri, wrap_exceptions=wrap_exceptions, **options)

    @property
    def base_exceptions(self) -> type[Exception] | tuple[type[Exception], ...]:
        return SQLAlchemyError

    def incr(self, key: str, expiry: int, amount: int = 1) -> int:
        with SessionLocal() as db, db.begin():
            count = db.execute(_UPSERT, {"key": key, "amount": amount, "expiry": float(expiry)}).scalar_one()
            if random.random() < 0.02:  # keep the table small
                db.execute(delete(RateLimitCounter).where(RateLimitCounter.expires_at < datetime.now(UTC) - timedelta(days=1)))
            return int(count)

    def get(self, key: str) -> int:
        with SessionLocal() as db:
            row = db.execute(
                select(RateLimitCounter.count).where(RateLimitCounter.key == key, RateLimitCounter.expires_at > datetime.now(UTC))
            ).scalar_one_or_none()
            return int(row or 0)

    def get_expiry(self, key: str) -> float:
        with SessionLocal() as db:
            expires = db.execute(select(RateLimitCounter.expires_at).where(RateLimitCounter.key == key)).scalar_one_or_none()
        return (expires or datetime.now(UTC)).timestamp()

    def check(self) -> bool:
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError:
            return False

    def reset(self) -> int | None:
        with SessionLocal() as db, db.begin():
            return db.execute(delete(RateLimitCounter)).rowcount

    def clear(self, key: str) -> None:
        with SessionLocal() as db, db.begin():
            db.execute(delete(RateLimitCounter).where(RateLimitCounter.key == key))


def client_ip(request: Request) -> str:
    """The client address the rate limit is keyed on.

    Behind a proxy the left of X-Forwarded-For is whatever the client sent, so it is never used: the
    entry FORWARDED_HOPS from the right is the one our own proxy appended (Render's load balancer,
    FORWARDED_HOPS=1). Without the header (local, tests) it is the TCP peer.
    """
    hops = get_settings().forwarded_hops
    header = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in header.split(",") if p.strip()]
    if hops > 0 and len(parts) >= hops:
        return parts[-hops]
    return request.client.host if request.client else "unknown"


limiter = Limiter(
    key_func=client_ip,
    storage_uri="postgres-counters://",
    strategy="fixed-window",
    headers_enabled=True,
    retry_after="delta-seconds",
)


def rate_limit_exceeded_handler(request: Request, exc: Exception) -> JSONResponse:
    """429 with Retry-After (seconds until the window that was hit resets)."""
    assert isinstance(exc, RateLimitExceeded)
    response = JSONResponse({"detail": f"Too many login attempts ({exc.detail}). Try again later."}, status_code=429)
    response = limiter._inject_headers(response, request.state.view_rate_limit)  # noqa: SLF001
    if "Retry-After" not in response.headers:
        reset = limiter.limiter.get_window_stats(*request.state.view_rate_limit).reset_time
        response.headers["Retry-After"] = str(max(1, math.ceil(reset - datetime.now(UTC).timestamp())))
    return response
