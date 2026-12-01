"""Regression time. Only jobs the client nominated (jobs.is_regression = true) are used, and the
API never guesses one from names or test_type. With no nominated job, every endpoint returns
configured=false so the UI can show "Nominate a regression job in Settings". The global job_ids
filter picks among the nominated jobs (summary.nominated_jobs lists them all).

duration = runs.duration_seconds (start -> end, excludes queueing). Queue time is reported separately.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select

from app.api.common import Ctx, Envelope, Unavailable, get_ctx, num
from app.api.filters import apply_run_filters
from app.api.routes.executions import PeriodOut
from app.models import Job, Project, Run, RunStatus, TestCase, TestResult, TestResultStatus

router = APIRouter(prefix="/regression", tags=["regression"])


class RegressionJob(BaseModel):
    id: int
    name: str
    project_id: int
    project_name: str


class Nominated(BaseModel):
    """all = every job the tenant nominated; selected = those left after the project/job filters
    (job_ids picks among the nominated jobs; a non-nominated id never adds a job)."""

    all: list[RegressionJob]
    selected: list[RegressionJob]


def _nominated(ctx: Ctx) -> Nominated:
    f = ctx.f
    rows = ctx.db.execute(
        select(Job.id, Job.job_name, Job.project_id, Project.name.label("project_name"))
        .join(Project, Project.id == Job.project_id)
        .where(Job.tenant_id == ctx.tenant.id, Job.is_regression.is_(True))
        .order_by(Project.name, Job.job_name, Job.id)
    ).all()
    every = [RegressionJob(id=r.id, name=r.job_name, project_id=r.project_id, project_name=r.project_name) for r in rows]
    selected = [
        j
        for j in every
        if (not f.project_ids or j.project_id in f.project_ids) and (not f.job_ids or j.id in f.job_ids)
    ]
    return Nominated(all=every, selected=selected)


def _regression_runs(
    ctx: Ctx, stmt: Select[Any], jobs: list[RegressionJob], pass_only: bool = False, previous: bool = False
) -> Select[Any]:
    stmt = apply_run_filters(stmt, ctx.f, previous=previous).where(Run.job_id.in_([j.id for j in jobs]))
    return stmt.where(Run.status == RunStatus.PASSED) if pass_only else stmt


class LatestRegressionRun(BaseModel):
    run_id: int
    job_id: int | None
    started_at: datetime | None
    status: RunStatus
    duration_seconds: int | None
    queue_seconds: int | None


class QueueTime(BaseModel):
    avg_queue_seconds: float | None
    p90_queue_seconds: float | None


class PeriodStats(BaseModel):
    run_count: int
    latest_duration_seconds: int | None
    avg_duration_seconds: float | None
    p90_duration_seconds: float | None
    avg_queue_seconds: float | None


class RegressionSummary(BaseModel):
    configured: bool
    message: str | None = None
    nominated_jobs: list[RegressionJob] = Field(default=[], description="Every nominated job (for a job picker)")
    jobs: list[RegressionJob] = Field(default=[], description="Nominated jobs left after the project/job filters")
    pass_only: bool = False
    run_count: int = 0
    latest: LatestRegressionRun | None = None
    avg_duration_seconds: float | None = None
    p90_duration_seconds: float | None = None
    min_duration_seconds: int | None = None
    max_duration_seconds: int | None = None
    queue: QueueTime | None = None
    previous_period: PeriodOut | None = Field(default=None, description="Only with compare=true")
    previous: PeriodStats | None = Field(default=None, description="Same numbers for the previous period (compare=true)")


NOT_CONFIGURED = "Nominate a regression job in Settings"
NO_MATCH = "No nominated regression job matches these filters"


def _stats(ctx: Ctx, jobs: list[RegressionJob], pass_only: bool, previous: bool) -> Any:
    return ctx.db.execute(
        _regression_runs(
            ctx,
            select(
                func.count(Run.duration_seconds).label("n"),
                func.avg(Run.duration_seconds).label("avg"),
                func.percentile_cont(0.9).within_group(Run.duration_seconds).label("p90"),
                func.min(Run.duration_seconds).label("min"),
                func.max(Run.duration_seconds).label("max"),
                func.avg(Run.queue_seconds).label("q_avg"),
                func.percentile_cont(0.9).within_group(Run.queue_seconds).label("q_p90"),
            ).where(Run.duration_seconds.is_not(None)),
            jobs,
            pass_only,
            previous,
        )
    ).one()


def _latest(ctx: Ctx, jobs: list[RegressionJob], pass_only: bool, previous: bool) -> Any:
    return ctx.db.execute(
        _regression_runs(
            ctx,
            select(Run.id, Run.job_id, Run.started_at, Run.status, Run.duration_seconds, Run.queue_seconds).where(
                Run.duration_seconds.is_not(None)
            ),
            jobs,
            pass_only,
            previous,
        )
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(1)
    ).one_or_none()


@router.get("/summary", response_model=Envelope[RegressionSummary])
def regression_summary(
    ctx: Ctx = Depends(get_ctx),
    pass_only: bool = Query(False, description="Only runs that passed (excludes runs cut short by failures)"),
) -> dict[str, Any]:
    nominated = _nominated(ctx)
    if not nominated.all:
        return ctx.wrap(RegressionSummary(configured=False, message=NOT_CONFIGURED))
    jobs = nominated.selected
    stats = _stats(ctx, jobs, pass_only, previous=False)
    latest = _latest(ctx, jobs, pass_only, previous=False)
    out = RegressionSummary(
        configured=True,
        message=None if jobs else NO_MATCH,
        nominated_jobs=nominated.all,
        jobs=jobs,
        pass_only=pass_only,
        run_count=stats.n,
        latest=LatestRegressionRun(
            run_id=latest.id, job_id=latest.job_id, started_at=latest.started_at, status=latest.status,
            duration_seconds=latest.duration_seconds, queue_seconds=latest.queue_seconds,
        ) if latest else None,  # fmt: skip
        avg_duration_seconds=num(stats.avg),
        p90_duration_seconds=num(stats.p90),
        min_duration_seconds=stats.min,
        max_duration_seconds=stats.max,
        queue=QueueTime(avg_queue_seconds=num(stats.q_avg), p90_queue_seconds=num(stats.q_p90)),
    )
    if ctx.f.compare:
        prev = _stats(ctx, jobs, pass_only, previous=True)
        prev_latest = _latest(ctx, jobs, pass_only, previous=True)
        period = ctx.f.previous_period
        out.previous_period = PeriodOut(start=period.start, end=period.end)
        out.previous = PeriodStats(
            run_count=prev.n,
            latest_duration_seconds=prev_latest.duration_seconds if prev_latest else None,
            avg_duration_seconds=num(prev.avg),
            p90_duration_seconds=num(prev.p90),
            avg_queue_seconds=num(prev.q_avg),
        )
    return ctx.wrap(out)


class TrendPoint(BaseModel):
    run_id: int
    job_id: int | None
    started_at: datetime | None
    status: RunStatus
    duration_seconds: int | None
    queue_seconds: int | None
    moving_avg_duration_seconds: float | None


class RegressionTrend(BaseModel):
    configured: bool
    message: str | None = None
    window_runs: int = 7
    points: list[TrendPoint] = []


@router.get("/trend", response_model=Envelope[RegressionTrend])
def regression_trend(
    ctx: Ctx = Depends(get_ctx),
    pass_only: bool = False,
    window: int = Query(7, ge=1, le=60, description="Runs in the per-job moving average"),
) -> dict[str, Any]:
    nominated = _nominated(ctx)
    if not nominated.all:
        return ctx.wrap(RegressionTrend(configured=False, message=NOT_CONFIGURED))
    jobs = nominated.selected
    moving = func.avg(Run.duration_seconds).over(
        partition_by=Run.job_id, order_by=(Run.started_at, Run.id), rows=(-(window - 1), 0)
    )
    rows = ctx.db.execute(
        _regression_runs(
            ctx,
            select(Run.id, Run.job_id, Run.started_at, Run.status, Run.duration_seconds, Run.queue_seconds, moving.label("ma")),
            jobs,
            pass_only,
        ).order_by(Run.started_at, Run.id)
    ).all()
    return ctx.wrap(
        RegressionTrend(
            configured=True,
            window_runs=window,
            points=[
                TrendPoint(
                    run_id=r.id, job_id=r.job_id, started_at=r.started_at, status=r.status,
                    duration_seconds=r.duration_seconds, queue_seconds=r.queue_seconds,
                    moving_avg_duration_seconds=num(r.ma),
                )  # fmt: skip
                for r in rows
            ],
        )
    )


class SlowTest(BaseModel):
    test_case_id: int
    accelq_test_id: str
    name: str
    executions: int
    avg_duration_seconds: float | None
    p90_duration_seconds: float | None
    max_duration_seconds: int | None
    share_of_avg_run_pct: float | None


class SlowestTests(BaseModel):
    configured: bool
    message: str | None = None
    avg_run_duration_seconds: float | None = None
    tests: list[SlowTest] = []


@router.get("/slowest-tests", response_model=Envelope[SlowestTests])
def slowest_tests(
    ctx: Ctx = Depends(get_ctx), limit: int = Query(20, ge=1, le=200), pass_only: bool = False
) -> dict[str, Any]:
    """Average duration per test across regression runs (first attempts with a duration). The
    critical path: these tests dominate wall-clock time."""
    nominated = _nominated(ctx)
    if not nominated.all:
        return ctx.wrap(SlowestTests(configured=False, message=NOT_CONFIGURED))
    jobs = nominated.selected
    run_ids = _regression_runs(ctx, select(Run.id), jobs, pass_only)
    avg_run = ctx.db.scalar(_regression_runs(ctx, select(func.avg(Run.duration_seconds)), jobs, pass_only))
    avg_dur = func.avg(TestResult.duration_seconds)
    rows = ctx.db.execute(
        select(
            TestResult.test_case_id, TestCase.accelq_test_id, TestCase.name,
            func.count().label("n"), avg_dur.label("avg"),
            func.percentile_cont(0.9).within_group(TestResult.duration_seconds).label("p90"),
            func.max(TestResult.duration_seconds).label("max"),
        )  # fmt: skip
        .join(TestCase, TestCase.id == TestResult.test_case_id)
        .where(
            TestResult.run_id.in_(run_ids),
            TestResult.retry_attempt == 0,
            TestResult.duration_seconds.is_not(None),
            TestResult.status.in_([TestResultStatus.PASS, TestResultStatus.FAIL]),
        )
        .group_by(TestResult.test_case_id, TestCase.accelq_test_id, TestCase.name)
        .order_by(avg_dur.desc(), TestResult.test_case_id)
        .limit(limit)
    ).all()
    return ctx.wrap(
        SlowestTests(
            configured=True,
            avg_run_duration_seconds=num(avg_run),
            tests=[
                SlowTest(
                    test_case_id=r.test_case_id, accelq_test_id=r.accelq_test_id, name=r.name, executions=r.n,
                    avg_duration_seconds=num(r.avg), p90_duration_seconds=num(r.p90), max_duration_seconds=r.max,
                    share_of_avg_run_pct=num(100.0 * float(r.avg) / float(avg_run)) if avg_run else None,
                )  # fmt: skip
                for r in rows
            ],
        )
    )


class RegressionParallelism(BaseModel):
    configured: bool
    available: Literal[False] = False
    reason: str


@router.get("/parallelism", response_model=Envelope[RegressionParallelism | Unavailable])
def regression_parallelism(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.wrap(
        RegressionParallelism(
            configured=bool(_nominated(ctx).all),
            reason="Agent/executor count is not known yet; parallelism needs it from ACCELQ or Settings.",
        )
    )
