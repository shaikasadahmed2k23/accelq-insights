from __future__ import annotations

import random
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.collector.client import MockAccelqClient, make_run_record
from app.collector.sync import (
    FIRST_SYNC_LOOKBACK,
    OVERLAP,
    SyncAlreadyRunningError,
    backfill,
    sync_project_runs,
    sync_tenant,
    tenant_sync_lock,
)
from app.db import engine
from app.models import Job, Project, Run, RunStatus, SyncRun, SyncStatus, Tenant
from tests.conftest import make_tenant

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def _project(db: Session, tenant: Tenant, code: str) -> Project:
    return db.scalars(select(Project).where(Project.tenant_id == tenant.id, Project.project_code == code)).one()


def test_sync_twice_creates_no_duplicates(db: Session, tenant: Tenant) -> None:
    client = MockAccelqClient(now=lambda: NOW)
    first = sync_tenant(db, tenant, client, now=NOW)
    runs_after_first, jobs_after_first = _count(db, Run), _count(db, Job)

    second = sync_tenant(db, tenant, client, now=NOW)

    assert runs_after_first > 100
    assert all(r.status == SyncStatus.SUCCESS for r in first + second)
    assert _count(db, Run) == runs_after_first
    assert _count(db, Job) == jobs_after_first
    assert _count(db, SyncRun) == 4  # 2 projects x 2 syncs
    # Second sync re-read the overlap window and upserted those rows in place.
    assert all(r.records_upserted > 0 for r in second)


def test_pagination_250_records_fetches_3_pages(db: Session) -> None:
    tenant = make_tenant(db, codes=("PAY",))
    records = [
        make_run_record(random.Random(i), "PAY", 50_000 + i, NOW - timedelta(days=1) + timedelta(minutes=i), NOW)
        for i in range(250)
    ]
    client = MockAccelqClient(records=records)

    result = sync_project_runs(db, tenant, _project(db, tenant, "PAY"), client, now=NOW)

    assert [c.page_num for c in client.calls] == [1, 2, 3]
    assert all(c.page_size == 100 for c in client.calls)
    assert result.records_upserted == 250
    assert _count(db, Run) == 250


def test_first_sync_looks_back_7_days_then_overlaps_cursor_by_2h(db: Session) -> None:
    tenant = make_tenant(db, codes=("PAY",))
    project = _project(db, tenant, "PAY")
    client = MockAccelqClient(now=lambda: NOW)

    sync_project_runs(db, tenant, project, client, now=NOW)
    later = NOW + timedelta(minutes=45)
    sync_project_runs(db, tenant, project, client, now=later)

    first_call, second_call = client.calls[0], client.calls[-1]
    assert first_call.from_dt == NOW - FIRST_SYNC_LOOKBACK
    assert first_call.to_dt == NOW
    assert second_call.from_dt == NOW - OVERLAP  # previous cursor minus the 2h overlap
    assert second_call.to_dt == later
    cursors = db.scalars(select(SyncRun.cursor_value).order_by(SyncRun.id)).all()
    assert cursors == [NOW.isoformat(), later.isoformat()]


def test_overlap_picks_up_runs_that_finish_later(db: Session) -> None:
    tenant = make_tenant(db, codes=("PAY",))
    project = _project(db, tenant, "PAY")
    started = NOW - timedelta(minutes=10)
    in_progress = make_run_record(random.Random(1), "PAY", 777, started, NOW)
    assert in_progress["endTimestamp"] is None
    finished = make_run_record(random.Random(1), "PAY", 777, started, NOW + timedelta(hours=3))

    sync_project_runs(db, tenant, project, MockAccelqClient(records=[in_progress]), now=NOW)
    assert db.scalars(select(Run.status)).one() == RunStatus.RUNNING

    sync_project_runs(db, tenant, project, MockAccelqClient(records=[finished]), now=NOW + timedelta(hours=1))
    db.expire_all()
    run = db.scalars(select(Run)).one()
    assert run.status in (RunStatus.PASSED, RunStatus.FAILED, RunStatus.ABORTED)
    assert run.ended_at is not None and run.duration_seconds is not None


class _FailingForProject(MockAccelqClient):
    def __init__(self, failing_code: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.failing_code = failing_code

    def fetch_run_summaries(self, project_code: str, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if project_code == self.failing_code:
            raise RuntimeError("boom")
        return super().fetch_run_summaries(project_code, *args, **kwargs)


def test_one_project_failing_does_not_stop_others(db: Session, tenant: Tenant) -> None:
    results = sync_tenant(db, tenant, _FailingForProject("PAY", now=lambda: NOW), now=NOW)

    by_code = {r.project_code: r for r in results}
    assert by_code["PAY"].status == SyncStatus.FAILED
    assert "boom" in (by_code["PAY"].error or "")
    assert by_code["CLM"].status == SyncStatus.SUCCESS and by_code["CLM"].records_upserted > 0
    failed_row = db.get(SyncRun, by_code["PAY"].sync_run_id)
    assert failed_row is not None and failed_row.status == SyncStatus.FAILED and failed_row.cursor_value is None


def test_advisory_lock_blocks_concurrent_sync(db: Session, tenant: Tenant) -> None:
    holding, release = threading.Event(), threading.Event()

    def hold_lock() -> None:
        with tenant_sync_lock(engine, tenant.id):
            holding.set()
            release.wait(10)

    thread = threading.Thread(target=hold_lock)
    thread.start()
    try:
        assert holding.wait(10)
        with pytest.raises(SyncAlreadyRunningError):
            sync_tenant(db, tenant, MockAccelqClient(now=lambda: NOW), now=NOW)
    finally:
        release.set()
        thread.join()
    assert _count(db, SyncRun) == 0
    assert sync_tenant(db, tenant, MockAccelqClient(now=lambda: NOW), now=NOW)  # free again


def test_sync_never_overwrites_client_nominated_job_flags(db: Session) -> None:
    tenant = make_tenant(db, codes=("PAY",))
    client = MockAccelqClient(now=lambda: NOW)
    sync_tenant(db, tenant, client, now=NOW)
    job = db.scalars(select(Job).order_by(Job.id)).first()
    assert job is not None
    job.is_regression = True
    db.commit()

    sync_tenant(db, tenant, client, now=NOW)
    db.expire_all()
    assert db.get(Job, job.id).is_regression is True  # type: ignore[union-attr]


def test_backfill_walks_one_day_chunks_without_moving_cursor(db: Session) -> None:
    tenant = make_tenant(db, codes=("PAY",))
    client = MockAccelqClient(now=lambda: NOW)

    results = backfill(db, tenant, (NOW - timedelta(days=3)).date(), (NOW - timedelta(days=1)).date(), client)

    windows = [(c.from_dt, c.to_dt) for c in client.calls]
    assert len(windows) == 3 and all(end - start == timedelta(days=1) for start, end in windows)
    assert results[0].status == SyncStatus.SUCCESS and results[0].records_upserted == _count(db, Run) > 0
    assert db.scalars(select(SyncRun.cursor_value)).one() is None
