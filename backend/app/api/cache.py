"""In-process TTL cache for the heaviest dashboard queries (flakiness/*, top-failing-tests,
failure-categories).

Key = (endpoint, tenant, normalized filters, endpoint params, latest successful sync_runs.id).
A finished sync creates a new successful sync_runs row, so the key changes and stale entries are
never served; old entries age out after the 10-minute TTL. Settings that change a result (e.g.
flakiness thresholds) are part of the endpoint params, so editing them also changes the key.

Per process: with several uvicorn workers each keeps its own cache. Demo tenants have no sync
runs, so after re-seeding them entries live until the TTL expires.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Hashable
from typing import Any, TypeVar

from cachetools import TTLCache
from sqlalchemy import func, select

from app.models import SyncRun, SyncStatus

T = TypeVar("T")
TTL_SECONDS = 600

_cache: TTLCache[Hashable, Any] = TTLCache(maxsize=1024, ttl=TTL_SECONDS)
_lock = threading.Lock()


def cache_clear() -> None:
    with _lock:
        _cache.clear()


def cached(ctx: Any, endpoint: str, params: Hashable, compute: Callable[[], T]) -> tuple[T, bool]:
    """Return (value, was_cached). `ctx` is an app.api.common.Ctx with filters."""
    sync_version = ctx.db.scalar(
        select(func.max(SyncRun.id)).where(SyncRun.tenant_id == ctx.tenant.id, SyncRun.status == SyncStatus.SUCCESS)
    )
    key = (endpoint, ctx.tenant.id, ctx.f, params, sync_version)
    with _lock:
        if key in _cache:
            return _cache[key], True
    value = compute()  # outside the lock: concurrent misses may compute twice, which is harmless
    with _lock:
        _cache[key] = value
    return value, False
