"""In-process APScheduler (only when ENABLE_SCHEDULER=true).

Use this on an always-on host. On Render's free tier the web service sleeps, so run
`python -m app.collector.cli sync` as a Render Cron Job instead.
"""

from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, select

from app.collector.runner import run_sync
from app.db import SessionLocal
from app.models import AppSettings, Tenant

logger = logging.getLogger(__name__)

JOB_ID = "accelq-sync"
DEFAULT_INTERVAL_MINUTES = 60


def scheduler_interval_minutes() -> int:
    """Shortest sync_interval_minutes across active non-demo tenants (one job syncs them all)."""
    with SessionLocal() as db:
        value = db.scalar(
            select(func.min(AppSettings.sync_interval_minutes))
            .join(Tenant, Tenant.id == AppSettings.tenant_id)
            .where(Tenant.is_active.is_(True), Tenant.is_demo.is_(False))
        )
    return max(1, value or DEFAULT_INTERVAL_MINUTES)


def _scheduled_sync() -> None:
    try:
        results = run_sync()
        logger.info("Scheduled sync finished: %d project syncs", len(results))
    except Exception:
        logger.exception("Scheduled sync crashed")


def start_scheduler() -> BackgroundScheduler:
    minutes = scheduler_interval_minutes()
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(_scheduled_sync, "interval", minutes=minutes, id=JOB_ID, max_instances=1, coalesce=True)
    scheduler.start()
    logger.info("Collector scheduler started: every %d minutes", minutes)
    return scheduler
