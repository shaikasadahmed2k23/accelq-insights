"""Incremental sync and backfill of ACCELQ run summaries into Postgres.

- Every project sync writes one sync_runs row: running -> success | failed.
- Incremental window: (last successful cursor - 2h overlap) .. now; the first sync looks back 7
  days. The overlap re-reads runs that were still executing at the previous sync.
- Backfill walks a date range in 1-day chunks (ACCELQ pages are capped at 100). Backfill rows
  store no cursor, so they never move the incremental cursor.
- All writes are INSERT ... ON CONFLICT DO UPDATE, so re-reading a window never duplicates.
- A per-tenant Postgres advisory lock prevents two syncs for one tenant from overlapping.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.collector.client import MAX_PAGE_SIZE, AccelqClient, build_client
from app.collector.mapper import RunUpsert, map_run
from app.models import AppSettings, Job, Project, Run, SyncEntity, SyncRun, SyncStatus, Tenant
from app.upsert import upsert_rows

logger = logging.getLogger(__name__)

OVERLAP = timedelta(hours=2)
FIRST_SYNC_LOOKBACK = timedelta(days=7)
MAX_PAGES_PER_WINDOW = 10_000  # guard against an API that never returns a short page
LOCK_NAMESPACE = 7301  # first key of pg_advisory_lock(int, int); second key is the tenant id


class SyncAlreadyRunningError(RuntimeError):
    pass


@dataclass(frozen=True)
class ProjectSyncResult:
    tenant_id: int
    project_code: str
    status: SyncStatus
    records_upserted: int
    error: str | None
    sync_run_id: int


# --------------------------------------------------------------------------- locking / cursor


@contextmanager
def tenant_sync_lock(engine: Engine, tenant_id: int) -> Iterator[None]:
    """Session-level advisory lock held on a dedicated autocommit connection for the whole sync
    (the ORM session commits per page and may switch pooled connections)."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        acquired = conn.execute(
            text("SELECT pg_try_advisory_lock(CAST(:ns AS integer), CAST(:tid AS integer))"),
            {"ns": LOCK_NAMESPACE, "tid": tenant_id},
        ).scalar_one()
        if not acquired:
            raise SyncAlreadyRunningError(f"A sync for tenant {tenant_id} is already running")
        try:
            yield
        finally:
            conn.execute(
                text("SELECT pg_advisory_unlock(CAST(:ns AS integer), CAST(:tid AS integer))"),
                {"ns": LOCK_NAMESPACE, "tid": tenant_id},
            )


def last_cursor(db: Session, tenant_id: int, project_id: int) -> datetime | None:
    value = db.scalar(
        select(SyncRun.cursor_value)
        .where(
            SyncRun.tenant_id == tenant_id,
            SyncRun.project_id == project_id,
            SyncRun.entity == SyncEntity.RUNS,
            SyncRun.status == SyncStatus.SUCCESS,
            SyncRun.cursor_value.is_not(None),
        )
        .order_by(SyncRun.started_at.desc(), SyncRun.id.desc())
        .limit(1)
    )
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        logger.warning("Ignoring unparseable cursor %r for project %s", value, project_id)
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def incremental_window(cursor: datetime | None, now: datetime) -> tuple[datetime, datetime]:
    start = cursor - OVERLAP if cursor is not None else now - FIRST_SYNC_LOOKBACK
    return start, now


# --------------------------------------------------------------------------- writing


def _build_version_key(db: Session, tenant_id: int) -> str | None:
    return db.scalar(select(AppSettings.build_version_param_key).where(AppSettings.tenant_id == tenant_id))


def upsert_runs(db: Session, tenant: Tenant, project: Project, mapped: list[RunUpsert]) -> int:
    """Upsert the projects, jobs and runs referenced by one page of mapped records."""
    by_run_id: dict[str, RunUpsert] = {}
    for m in mapped:
        if m.accelq_run_id is None:
            logger.warning("Skipping record without a run id (project %s): %s", project.project_code, str(m.raw)[:200])
            continue
        by_run_id[m.accelq_run_id] = m  # last occurrence wins if a page repeats a run
    if not by_run_id:
        return 0

    project_ids = {project.project_code: project.id}
    other_codes = sorted({m.project_code for m in by_run_id.values() if m.project_code} - set(project_ids))
    if other_codes:
        rows = upsert_rows(
            db,
            Project,
            [{"tenant_id": tenant.id, "project_code": c, "name": c} for c in other_codes],
            ("tenant_id", "project_code"),
            returning=("id", "project_code"),
            preserve_cols=("name",),  # keep a curated name; the code is only the insert default
        )
        project_ids.update({r.project_code: r.id for r in rows})

    def project_id_for(m: RunUpsert) -> int:
        return project_ids[m.project_code] if m.project_code else project.id

    job_rows: dict[str, dict[str, Any]] = {}
    for m in by_run_id.values():
        if m.job_key:
            job_rows[m.job_key] = {
                "tenant_id": tenant.id,
                "project_id": project_id_for(m),
                "accelq_job_id": m.job_key,
                "job_name": m.job_name or m.job_key,
                "test_suite_name": m.test_suite_name,
            }
    # test_type / is_regression are client-nominated and never written by the collector.
    job_ids = {
        r.accelq_job_id: r.id
        for r in upsert_rows(db, Job, list(job_rows.values()), ("tenant_id", "accelq_job_id"), returning=("id", "accelq_job_id"))
    }

    run_rows = [
        {
            "tenant_id": tenant.id,
            "project_id": project_id_for(m),
            "job_id": job_ids.get(m.job_key) if m.job_key else None,
            **m.to_row(),
        }
        for m in by_run_id.values()
    ]
    upsert_rows(db, Run, run_rows, ("tenant_id", "accelq_run_id"))
    return len(run_rows)


def _fetch_window(
    db: Session,
    tenant: Tenant,
    project: Project,
    client: AccelqClient,
    start: datetime,
    end: datetime,
    build_version_key: str | None,
) -> int:
    """Page through one window until a short/empty page. Commits after each page."""
    tz = ZoneInfo(tenant.timezone)
    total = 0
    for page_num in range(1, MAX_PAGES_PER_WINDOW + 1):
        records = client.fetch_run_summaries(project.project_code, start, end, page_num, MAX_PAGE_SIZE)
        mapped = [map_run(r, tz, build_version_key) for r in records]
        total += upsert_runs(db, tenant, project, mapped)
        db.commit()
        if len(records) < MAX_PAGE_SIZE:
            return total
    raise RuntimeError(f"Gave up after {MAX_PAGES_PER_WINDOW} pages for {project.project_code} {start}..{end}")


def _tracked(
    db: Session,
    tenant: Tenant,
    project: Project,
    work: Callable[[], int],
    cursor_value: str | None,
) -> ProjectSyncResult:
    """Run `work` inside a sync_runs row (running -> success/failed). Never raises for API/DB
    errors inside `work`, so one project's failure doesn't stop the others."""
    sync_run = SyncRun(
        tenant_id=tenant.id, project_id=project.id, entity=SyncEntity.RUNS, status=SyncStatus.RUNNING
    )
    db.add(sync_run)
    db.commit()
    sync_run_id = sync_run.id
    try:
        records = work()
    except Exception as exc:
        db.rollback()
        error = f"{type(exc).__name__}: {exc}"[:2000]
        logger.exception("Sync failed for tenant %s project %s", tenant.id, project.project_code)
        _finish(db, sync_run_id, SyncStatus.FAILED, 0, error, None)
        return ProjectSyncResult(tenant.id, project.project_code, SyncStatus.FAILED, 0, error, sync_run_id)
    _finish(db, sync_run_id, SyncStatus.SUCCESS, records, None, cursor_value)
    logger.info("Synced %d runs for tenant %s project %s", records, tenant.id, project.project_code)
    return ProjectSyncResult(tenant.id, project.project_code, SyncStatus.SUCCESS, records, None, sync_run_id)


def _finish(
    db: Session, sync_run_id: int, status: SyncStatus, records: int, error: str | None, cursor_value: str | None
) -> None:
    sync_run = db.get(SyncRun, sync_run_id)
    if sync_run is None:
        raise RuntimeError(f"sync_runs row {sync_run_id} disappeared")
    sync_run.status = status
    sync_run.finished_at = db.scalar(select(func.now()))
    sync_run.records_upserted = records
    sync_run.error_message = error
    sync_run.cursor_value = cursor_value
    db.commit()


# --------------------------------------------------------------------------- entry points


def sync_project_runs(
    db: Session, tenant: Tenant, project: Project, client: AccelqClient | None = None, now: datetime | None = None
) -> ProjectSyncResult:
    """Incremental sync of one project. Does not take the tenant lock (sync_tenant does)."""
    now = now or datetime.now(UTC)
    owned = client is None
    api = client or build_client(tenant)
    try:

        def work() -> int:
            start, end = incremental_window(last_cursor(db, tenant.id, project.id), now)
            return _fetch_window(db, tenant, project, api, start, end, _build_version_key(db, tenant.id))

        return _tracked(db, tenant, project, work, cursor_value=now.isoformat())
    finally:
        if owned:
            api.close()


def _projects(db: Session, tenant: Tenant) -> list[Project]:
    return list(db.scalars(select(Project).where(Project.tenant_id == tenant.id).order_by(Project.id)))


def sync_tenant(
    db: Session, tenant: Tenant, client: AccelqClient | None = None, now: datetime | None = None
) -> list[ProjectSyncResult]:
    owned = client is None
    api = client or build_client(tenant)
    try:
        with tenant_sync_lock(db.get_bind(), tenant.id):  # type: ignore[arg-type]
            return [sync_project_runs(db, tenant, p, api, now) for p in _projects(db, tenant)]
    finally:
        if owned:
            api.close()


def backfill(
    db: Session, tenant: Tenant, from_date: date, to_date: date, client: AccelqClient | None = None
) -> list[ProjectSyncResult]:
    """Load history for every project, [from_date, to_date] inclusive (UTC days), in 1-day chunks."""
    if to_date < from_date:
        raise ValueError("to_date must be on or after from_date")
    owned = client is None
    api = client or build_client(tenant)
    try:
        with tenant_sync_lock(db.get_bind(), tenant.id):  # type: ignore[arg-type]
            key = _build_version_key(db, tenant.id)
            results: list[ProjectSyncResult] = []
            for project in _projects(db, tenant):

                def work(project: Project = project) -> int:
                    total = 0
                    day = from_date
                    while day <= to_date:
                        start = datetime.combine(day, time.min, tzinfo=UTC)
                        total += _fetch_window(db, tenant, project, api, start, start + timedelta(days=1), key)
                        day += timedelta(days=1)
                    return total

                results.append(_tracked(db, tenant, project, work, cursor_value=None))
            return results
    finally:
        if owned:
            api.close()
