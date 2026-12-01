from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import String, cast, exists, func, select
from sqlalchemy.orm import aliased

from app.api.common import Ctx, Envelope, get_ctx, rate
from app.api.filters import apply_run_filters
from app.models import Job, Project, Run, RunStatus, TestCase, TestResult, TestResultStatus

router = APIRouter(prefix="/runs", tags=["runs"])

SortKey = Literal[
    "started_at", "-started_at", "duration_seconds", "-duration_seconds", "queue_seconds", "-queue_seconds",
    "fail_count", "-fail_count", "pass_count", "-pass_count", "not_run_count", "-not_run_count",
    "pass_rate", "-pass_rate", "total_test_count", "-total_test_count", "project", "-project",
    "job", "-job", "scenario", "-scenario", "environment", "-environment", "platform", "-platform",
    "status", "-status",
]  # fmt: skip

_PASS_RATE = Run.pass_count * 100.0 / func.nullif(Run.total_test_count, 0)
_SORT_COLUMNS: dict[str, Any] = {
    "started_at": Run.started_at,
    "duration_seconds": Run.duration_seconds,
    "queue_seconds": Run.queue_seconds,
    "fail_count": Run.fail_count,
    "pass_count": Run.pass_count,
    "not_run_count": Run.not_run_count,
    "pass_rate": _PASS_RATE,
    "total_test_count": Run.total_test_count,
    "project": Project.name,
    "job": Job.job_name,
    "scenario": Run.scenario_name,
    "environment": Run.environment,
    "platform": Run.browser + " " + Run.os,
    "status": cast(Run.status, String),
}


class RunListItem(BaseModel):
    id: int
    accelq_run_id: str
    project_id: int
    project_name: str
    job_id: int | None
    job_name: str | None
    scenario_name: str
    purpose: str | None
    environment: str
    browser: str
    os: str
    device: str | None
    build_version: str | None
    trigger_source: str | None
    status: RunStatus
    queued_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None
    queue_seconds: int | None
    pass_count: int
    fail_count: int
    not_run_count: int
    skipped_count: int
    total_test_count: int
    pass_rate: float | None


class RunPage(BaseModel):
    items: list[RunListItem]
    total: int
    page: int
    page_size: int
    sort: str


_LIST_COLUMNS = (
    Run.id, Run.accelq_run_id, Run.project_id, Project.name.label("project_name"), Run.job_id,
    Job.job_name, Run.scenario_name, Run.purpose, Run.environment, Run.browser, Run.os, Run.device,
    Run.build_version, Run.trigger_source, Run.status, Run.queued_at, Run.started_at, Run.ended_at,
    Run.duration_seconds, Run.queue_seconds, Run.pass_count, Run.fail_count, Run.not_run_count,
    Run.skipped_count, Run.total_test_count,
)  # fmt: skip


def _item(r: Any) -> RunListItem:
    data = dict(r._mapping)
    return RunListItem(**data, pass_rate=rate(r.pass_count, r.total_test_count))


def _test_outcome(test_case_id: int, test_status: TestResultStatus | None) -> Any:
    """Runs where this test's FINAL attempt (retries excluded) had `test_status` (any status when
    None). Uses final attempts so the run count matches "failures" in top-failing-tests."""
    later = aliased(TestResult, name="later_attempt")
    cond = [
        TestResult.run_id == Run.id,
        TestResult.test_case_id == test_case_id,
        ~exists().where(
            later.run_id == TestResult.run_id,
            later.test_case_id == TestResult.test_case_id,
            later.retry_attempt > TestResult.retry_attempt,
        ),
    ]
    if test_status is not None:
        cond.append(TestResult.status == test_status)
    return exists().where(*cond)


@router.get("", response_model=Envelope[RunPage])
def list_runs(
    ctx: Ctx = Depends(get_ctx),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort: SortKey = "-started_at",
    statuses: list[RunStatus] = Query([], alias="status"),
    test_case_id: int | None = Query(None, description="Only runs that executed this test case"),
    test_status: TestResultStatus | None = Query(
        None, description="With test_case_id: only runs where that test's final attempt had this status"
    ),
) -> dict[str, Any]:
    """Paginated drill-down list. Takes all dashboard filters plus ?status= (repeatable) and
    ?test_case_id=&test_status= (runs where a test failed, for drilling from top failing tests)."""
    if test_status is not None and test_case_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "test_status requires test_case_id")

    def narrow(stmt: Any) -> Any:
        if statuses:
            stmt = stmt.where(Run.status.in_(statuses))
        if test_case_id is not None:
            stmt = stmt.where(_test_outcome(test_case_id, test_status))
        return stmt

    base = narrow(apply_run_filters(select(Run.id), ctx.f))
    total = ctx.db.scalar(select(func.count()).select_from(base.subquery())) or 0

    column = _SORT_COLUMNS[sort.lstrip("-")]
    order = column.desc().nulls_last() if sort.startswith("-") else column.asc().nulls_last()
    stmt = narrow(
        apply_run_filters(select(*_LIST_COLUMNS).join(Project, Project.id == Run.project_id).outerjoin(Job, Job.id == Run.job_id), ctx.f)
    )
    stmt = stmt.order_by(order, Run.id.desc()).offset((page - 1) * page_size).limit(page_size)
    items = [_item(r) for r in ctx.db.execute(stmt).all()]
    return ctx.wrap(RunPage(items=items, total=total, page=page, page_size=page_size, sort=sort))


class RunTestResult(BaseModel):
    test_result_id: int
    test_case_id: int
    accelq_test_id: str
    test_name: str
    status: str
    retry_attempt: int
    is_final_attempt: bool
    started_at: datetime | None
    duration_seconds: int | None
    failure_category: str | None
    failure_message: str | None


class RunDetail(RunListItem):
    run_config: dict[str, Any] | None
    raw: dict[str, Any]
    test_results: list[RunTestResult]


@router.get("/{run_id}", response_model=Envelope[RunDetail])
def get_run(run_id: int, ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """One run with all its test results, including retries (filters other than tenant are ignored)."""
    row = ctx.db.execute(
        select(*_LIST_COLUMNS, Run.run_config, Run.raw)
        .join(Project, Project.id == Run.project_id)
        .outerjoin(Job, Job.id == Run.job_id)
        .where(Run.id == run_id, Run.tenant_id == ctx.tenant.id)
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Run {run_id} not found")
    is_final = TestResult.retry_attempt == func.max(TestResult.retry_attempt).over(
        partition_by=TestResult.test_case_id
    )
    results = ctx.db.execute(
        select(
            TestResult.id, TestResult.test_case_id, TestCase.accelq_test_id, TestCase.name, TestResult.status,
            TestResult.retry_attempt, is_final.label("is_final"), TestResult.started_at, TestResult.duration_seconds,
            TestResult.failure_category, TestResult.failure_message,
        )  # fmt: skip
        .join(TestCase, TestCase.id == TestResult.test_case_id)
        .where(TestResult.run_id == run_id)
        .order_by(TestResult.started_at.asc().nulls_last(), TestResult.test_case_id, TestResult.retry_attempt)
    ).all()
    item = _item(row)
    detail = RunDetail(
        **item.model_dump(),
        run_config=row.run_config,
        raw=row.raw,
        test_results=[
            RunTestResult(
                test_result_id=r.id, test_case_id=r.test_case_id, accelq_test_id=r.accelq_test_id, test_name=r.name,
                status=r.status.value, retry_attempt=r.retry_attempt, is_final_attempt=r.is_final,
                started_at=r.started_at, duration_seconds=r.duration_seconds,
                failure_category=r.failure_category, failure_message=r.failure_message,
            )  # fmt: skip
            for r in results
        ],
    )
    return ctx.wrap(detail, ignored=("range", "from", "to", "compare", "project_ids", "job_ids", "environments", "browsers", "os"))
