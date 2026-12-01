"""Session-owning entry points shared by the CLI, the scheduler and POST /admin/sync."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.sync import ProjectSyncResult, SyncAlreadyRunningError, backfill, sync_tenant
from app.db import SessionLocal
from app.models import Tenant

logger = logging.getLogger(__name__)


class TenantNotSyncableError(ValueError):
    pass


def eligible_tenants(db: Session, tenant_id: int | None = None) -> list[Tenant]:
    """Active, non-demo tenants. Demo tenants hold seed data and are never synced."""
    if tenant_id is not None:
        tenant = db.get(Tenant, tenant_id)
        if tenant is None:
            raise TenantNotSyncableError(f"Tenant {tenant_id} does not exist")
        if tenant.is_demo:
            raise TenantNotSyncableError(f"Tenant {tenant_id} is a demo tenant (seed data only) and is never synced")
        if not tenant.is_active:
            raise TenantNotSyncableError(f"Tenant {tenant_id} is inactive")
        return [tenant]
    return list(
        db.scalars(select(Tenant).where(Tenant.is_active.is_(True), Tenant.is_demo.is_(False)).order_by(Tenant.id))
    )


def run_sync(tenant_id: int | None = None) -> list[ProjectSyncResult]:
    results: list[ProjectSyncResult] = []
    with SessionLocal() as db:
        for tenant in eligible_tenants(db, tenant_id):
            try:
                results.extend(sync_tenant(db, tenant))
            except SyncAlreadyRunningError as exc:
                logger.warning("%s; skipping", exc)
            except Exception:
                db.rollback()
                logger.exception("Sync could not start for tenant %s", tenant.id)
    return results


def run_backfill(from_date: date, to_date: date, tenant_id: int | None = None) -> list[ProjectSyncResult]:
    results: list[ProjectSyncResult] = []
    with SessionLocal() as db:
        for tenant in eligible_tenants(db, tenant_id):
            try:
                results.extend(backfill(db, tenant, from_date, to_date))
            except SyncAlreadyRunningError as exc:
                logger.warning("%s; skipping", exc)
            except Exception:
                db.rollback()
                logger.exception("Backfill could not start for tenant %s", tenant.id)
    return results
