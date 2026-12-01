from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import SessionUser, optional_user, require_user
from app.collector.runner import TenantNotSyncableError, eligible_tenants, run_sync
from app.collector.scheduler import DEFAULT_INTERVAL_MINUTES, JOB_ID
from app.config import get_settings
from app.db import get_db
from app.models import AppSettings, Project, SyncEntity, SyncRun, SyncStatus, Tenant

router = APIRouter()


class ProjectSyncStatus(BaseModel):
    project_id: int | None
    project_code: str | None
    status: SyncStatus
    started_at: datetime
    finished_at: datetime | None
    records_upserted: int
    error_message: str | None


class TenantSyncStatus(BaseModel):
    tenant_id: int
    tenant_name: str
    last_synced_at: datetime | None
    last_status: SyncStatus | None
    records_upserted: int
    next_sync_at: datetime | None
    last_error: str | None
    projects: list[ProjectSyncStatus]


class SyncAccepted(BaseModel):
    status: str
    tenant_id: int | None


def _require_admin(user: SessionUser | None, x_admin_token: str | None) -> None:
    """A logged-in session, or X-Admin-Token == ADMIN_TOKEN for machine callers."""
    if user is not None:
        return
    expected = get_settings().admin_token
    if x_admin_token and expected and secrets.compare_digest(x_admin_token, expected):
        return
    if x_admin_token:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid admin token")
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")


@router.post("/admin/sync", status_code=status.HTTP_202_ACCEPTED, response_model=SyncAccepted)
def trigger_sync(
    background: BackgroundTasks,
    tenant_id: int | None = None,
    x_admin_token: str | None = Header(default=None),
    user: SessionUser | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> SyncAccepted:
    _require_admin(user, x_admin_token)
    try:
        eligible_tenants(db, tenant_id)  # validate now so the caller gets a useful error
    except TenantNotSyncableError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    background.add_task(run_sync, tenant_id)
    return SyncAccepted(status="accepted", tenant_id=tenant_id)


def _scheduler_next_run(request: Request) -> datetime | None:
    scheduler = getattr(request.app.state, "scheduler", None)
    job = scheduler.get_job(JOB_ID) if scheduler else None
    return job.next_run_time if job else None


@router.get("/sync/status", response_model=list[TenantSyncStatus], dependencies=[Depends(require_user)])
def sync_status(request: Request, db: Session = Depends(get_db)) -> list[TenantSyncStatus]:
    """Per non-demo tenant: drives "Last synced 12 min ago" in the UI."""
    scheduled_next = _scheduler_next_run(request)
    out: list[TenantSyncStatus] = []
    tenants = db.scalars(select(Tenant).where(Tenant.is_active.is_(True), Tenant.is_demo.is_(False)).order_by(Tenant.id))
    for tenant in tenants:
        latest_rows = db.execute(
            select(SyncRun, Project.project_code)
            .outerjoin(Project, Project.id == SyncRun.project_id)
            .where(SyncRun.tenant_id == tenant.id, SyncRun.entity == SyncEntity.RUNS)
            .order_by(SyncRun.project_id, SyncRun.started_at.desc(), SyncRun.id.desc())
            .distinct(SyncRun.project_id)
        ).all()
        projects = [
            ProjectSyncStatus(
                project_id=run.project_id,
                project_code=code,
                status=run.status,
                started_at=run.started_at,
                finished_at=run.finished_at,
                records_upserted=run.records_upserted,
                error_message=run.error_message,
            )
            for run, code in latest_rows
        ]
        last_synced_at = db.scalar(
            select(func.max(SyncRun.finished_at)).where(
                SyncRun.tenant_id == tenant.id, SyncRun.status == SyncStatus.SUCCESS
            )
        )
        statuses = {p.status for p in projects}
        last_status = next((s for s in (SyncStatus.RUNNING, SyncStatus.FAILED, SyncStatus.SUCCESS) if s in statuses), None)
        failures = sorted((p for p in projects if p.error_message), key=lambda p: p.started_at, reverse=True)
        interval = db.scalar(select(AppSettings.sync_interval_minutes).where(AppSettings.tenant_id == tenant.id))
        next_sync_at = scheduled_next or (
            last_synced_at + timedelta(minutes=interval or DEFAULT_INTERVAL_MINUTES) if last_synced_at else None
        )
        out.append(
            TenantSyncStatus(
                tenant_id=tenant.id,
                tenant_name=tenant.name,
                last_synced_at=last_synced_at,
                last_status=last_status,
                records_upserted=sum(p.records_upserted for p in projects),
                next_sync_at=next_sync_at,
                last_error=failures[0].error_message if failures else None,
                projects=projects,
            )
        )
    return out
