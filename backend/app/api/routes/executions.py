"""Execution dashboards.

Definitions:
- tests_executed = sum of runs.total_test_count (final attempt per test case; retries are not
  double-counted).
- pass_rate = pass_count / tests_executed * 100 (not_run and skipped stay in the denominator, so
  an aborted run lowers the rate).
- Test-level endpoints (top failing tests, failure categories) use each test's FINAL attempt in
  a run, so they agree with the run counts.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Integer, String, and_, cast, extract, func, literal, select, union_all
from sqlalchemy.sql.elements import ColumnElement

from app.analytics.common import final_attempts_from
from app.api.cache import cached
from app.api.common import Ctx, Envelope, Unavailable, get_ctx, is_partial, num, rate
from app.api.filters import Filters, Period, apply_run_filters
from app.models import Job, Project, Run, RunStatus, TestCase, TestResultStatus

router = APIRouter(prefix="/executions", tags=["executions"])


# --------------------------------------------------------------------------- shared aggregates


def _totals_columns() -> tuple[ColumnElement[Any], ...]:
    return (
        func.count(Run.id).label("runs"),
        func.coalesce(func.sum(Run.total_test_count), 0).label("tests"),
        func.coalesce(func.sum(Run.pass_count), 0).label("passed"),
        func.coalesce(func.sum(Run.fail_count), 0).label("failed"),
        func.coalesce(func.sum(Run.skipped_count), 0).label("skipped"),
        func.coalesce(func.sum(Run.not_run_count), 0).label("not_run"),
        func.count(Run.id).filter(Run.status == RunStatus.FAILED).label("failed_runs"),
    )


class ExecutionTotals(BaseModel):
    runs: int
    failed_runs: int
    tests_executed: int
    pass_count: int
    fail_count: int
    skipped_count: int
    not_run_count: int
    pass_rate: float | None

    @classmethod
    def from_row(cls, row: Any) -> ExecutionTotals:
        return cls(
            runs=row.runs, failed_runs=row.failed_runs, tests_executed=row.tests, pass_count=row.passed,
            fail_count=row.failed, skipped_count=row.skipped, not_run_count=row.not_run,
            pass_rate=rate(row.passed, row.tests),
        )  # fmt: skip


class ExecutionDelta(BaseModel):
    """current - previous. pass_rate_pts is in percentage points; *_pct is relative change."""

    runs: int
    runs_pct: float | None
    failed_runs: int
    tests_executed: int
    tests_executed_pct: float | None
    pass_count: int
    fail_count: int
    skipped_count: int
    pass_rate_pts: float | None


class PeriodOut(BaseModel):
    start: datetime
    end: datetime


class ExecutionSummary(BaseModel):
    period: PeriodOut
    current: ExecutionTotals
    previous_period: PeriodOut | None = None
    previous: ExecutionTotals | None = None
    delta: ExecutionDelta | None = None


def _period_out(p: Period) -> PeriodOut:
    return PeriodOut(start=p.start, end=p.end)


def _totals(ctx: Ctx, previous: bool) -> ExecutionTotals:
    return ExecutionTotals.from_row(ctx.db.execute(apply_run_filters(select(*_totals_columns()), ctx.f, previous=previous)).one())


def _change(cur: int, prev: int) -> float | None:
    return round(100.0 * (cur - prev) / prev, 2) if prev else None


@router.get("/summary", response_model=Envelope[ExecutionSummary])
def summary(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    f = ctx.f
    cur = _totals(ctx, previous=False)
    out = ExecutionSummary(period=_period_out(f.period), current=cur)
    if f.compare:
        prev = _totals(ctx, previous=True)
        out.previous_period = _period_out(f.previous_period)
        out.previous = prev
        out.delta = ExecutionDelta(
            runs=cur.runs - prev.runs,
            runs_pct=_change(cur.runs, prev.runs),
            failed_runs=cur.failed_runs - prev.failed_runs,
            tests_executed=cur.tests_executed - prev.tests_executed,
            tests_executed_pct=_change(cur.tests_executed, prev.tests_executed),
            pass_count=cur.pass_count - prev.pass_count,
            fail_count=cur.fail_count - prev.fail_count,
            skipped_count=cur.skipped_count - prev.skipped_count,
            pass_rate_pts=(
                round(cur.pass_rate - prev.pass_rate, 2) if cur.pass_rate is not None and prev.pass_rate is not None else None
            ),
        )
    return ctx.wrap(out)


# --------------------------------------------------------------------------- timeseries


class TimeseriesPoint(BaseModel):
    bucket_index: int
    bucket_start: datetime
    bucket_end: datetime
    runs: int
    failed_runs: int
    tests_executed: int
    pass_count: int
    fail_count: int
    skipped_count: int
    not_run_count: int
    pass_rate: float | None
    partial: bool = Field(description="Bucket still in progress (contains now) or cut short by the range end")


class Timeseries(BaseModel):
    granularity: Literal["day", "week"]
    bucket_note: str
    points: list[TimeseriesPoint]
    previous_points: list[TimeseriesPoint] | None = None


def _series(ctx: Ctx, period: Period, width: timedelta, previous: bool) -> list[TimeseriesPoint]:
    """Buckets are fixed-width windows anchored at the period start, so the current and previous
    periods align bucket-for-bucket (index i of each covers the same offset)."""
    idx = cast(
        func.floor(extract("epoch", Run.started_at - literal(period.start)) / width.total_seconds()), Integer
    ).label("idx")
    stmt = apply_run_filters(select(idx, *_totals_columns()), ctx.f, previous=previous).group_by(idx)
    by_idx = {r.idx: r for r in ctx.db.execute(stmt).all()}
    count = math.ceil(period.length / width)
    now = datetime.now(UTC)
    points: list[TimeseriesPoint] = []
    for i in range(count):
        start = period.start + i * width
        row = by_idx.get(i)
        totals = ExecutionTotals.from_row(row) if row else ExecutionTotals(
            runs=0, failed_runs=0, tests_executed=0, pass_count=0, fail_count=0, skipped_count=0, not_run_count=0,
            pass_rate=None,
        )  # fmt: skip
        points.append(
            TimeseriesPoint(
                bucket_index=i, bucket_start=start, bucket_end=min(start + width, period.end),
                partial=is_partial(start, start + width, min(start + width, period.end), now), **totals.model_dump(),
            )  # fmt: skip
        )
    return points


@router.get("/timeseries", response_model=Envelope[Timeseries])
def timeseries(ctx: Ctx = Depends(get_ctx), granularity: Literal["day", "week"] = "day") -> dict[str, Any]:
    f = ctx.f
    width = timedelta(days=1 if granularity == "day" else 7)
    out = Timeseries(
        granularity=granularity,
        bucket_note="Buckets are 1- or 7-day windows anchored at the range start; previous_points[i] aligns with points[i].",
        points=_series(ctx, f.period, width, previous=False),
    )
    if f.compare:
        out.previous_points = _series(ctx, f.previous_period, width, previous=True)
    return ctx.wrap(out)


# --------------------------------------------------------------------------- breakdown


class BreakdownItem(BaseModel):
    key: str | None
    label: str
    runs: int
    failed_runs: int
    tests_executed: int
    pass_count: int
    fail_count: int
    skipped_count: int
    not_run_count: int
    pass_rate: float | None


BreakdownBy = Literal["project", "job", "environment", "browser", "os", "trigger"]


@router.get("/breakdown", response_model=Envelope[list[BreakdownItem]])
def breakdown(ctx: Ctx = Depends(get_ctx), by: BreakdownBy = "project") -> dict[str, Any]:
    key: ColumnElement[Any]
    label: ColumnElement[Any]
    stmt_base = select()
    if by == "project":
        key, label = cast(Run.project_id, String), Project.name
        joins: list[tuple[Any, Any]] = [(Project, Project.id == Run.project_id)]
    elif by == "job":
        key, label = cast(Run.job_id, String), func.coalesce(Job.job_name, "No job (ad-hoc runs)")
        joins = [(Job, Job.id == Run.job_id)]
    else:
        column = {"environment": Run.environment, "browser": Run.browser, "os": Run.os, "trigger": Run.trigger_source}[by]
        key, label, joins = column, func.coalesce(column, "unknown"), []
    stmt = stmt_base.add_columns(key.label("key"), label.label("label"), *_totals_columns()).select_from(Run)
    for target, onclause in joins:
        stmt = stmt.outerjoin(target, onclause)
    stmt = apply_run_filters(stmt, ctx.f).group_by(key, label).order_by(func.count(Run.id).desc(), label)
    items = [
        BreakdownItem(key=r.key, label=r.label, **ExecutionTotals.from_row(r).model_dump()) for r in ctx.db.execute(stmt).all()
    ]
    return ctx.wrap(items)


# --------------------------------------------------------------------------- test-level


def final_attempts(f: Filters) -> Any:
    """Final attempt of each test case in each filtered run (CTE)."""
    runs = apply_run_filters(select(Run.id, Run.started_at), f).cte("filtered_runs")
    return final_attempts_from(runs).cte("final_attempts")


class FailingTest(BaseModel):
    test_case_id: int
    accelq_test_id: str
    name: str
    project_id: int
    project_name: str
    failures: int
    executions: int
    failure_rate: float | None
    last_failed_at: datetime | None
    top_failure_category: str | None


@router.get("/top-failing-tests", response_model=Envelope[list[FailingTest]])
def top_failing_tests(ctx: Ctx = Depends(get_ctx), limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    data, hit = cached(ctx, "executions.top_failing_tests", limit, lambda: _top_failing_tests(ctx, limit))
    return ctx.wrap(data, cached=hit)


def _top_failing_tests(ctx: Ctx, limit: int) -> list[FailingTest]:
    final = final_attempts(ctx.f)
    is_fail = final.c.status == TestResultStatus.FAIL
    agg = (
        select(
            final.c.test_case_id,
            func.count().filter(is_fail).label("failures"),
            func.count().filter(final.c.status.in_([TestResultStatus.PASS, TestResultStatus.FAIL])).label("executions"),
            func.max(final.c.started_at).filter(is_fail).label("last_failed_at"),
        )
        .group_by(final.c.test_case_id)
        .having(func.count().filter(is_fail) > 0)
        .subquery()
    )
    category = (
        select(final.c.test_case_id, final.c.failure_category)
        .where(is_fail, final.c.failure_category.is_not(None))
        .group_by(final.c.test_case_id, final.c.failure_category)
        .distinct(final.c.test_case_id)
        .order_by(final.c.test_case_id, func.count().desc(), final.c.failure_category)
        .subquery()
    )
    rows = ctx.db.execute(
        select(
            agg, TestCase.accelq_test_id, TestCase.name, TestCase.project_id,
            Project.name.label("project_name"), category.c.failure_category,
        )  # fmt: skip
        .join(TestCase, TestCase.id == agg.c.test_case_id)
        .join(Project, Project.id == TestCase.project_id)
        .outerjoin(category, category.c.test_case_id == agg.c.test_case_id)
        .order_by(agg.c.failures.desc(), agg.c.test_case_id)
        .limit(limit)
    ).all()
    return [
        FailingTest(
            test_case_id=r.test_case_id, accelq_test_id=r.accelq_test_id, name=r.name, project_id=r.project_id, project_name=r.project_name,
            failures=r.failures, executions=r.executions, failure_rate=rate(r.failures, r.executions),
            last_failed_at=r.last_failed_at, top_failure_category=r.failure_category,
        )  # fmt: skip
        for r in rows
    ]


class FailureCategory(BaseModel):
    category: str
    failures: int
    share_pct: float | None


@router.get("/failure-categories", response_model=Envelope[list[FailureCategory]])
def failure_categories(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    data, hit = cached(ctx, "executions.failure_categories", None, lambda: _failure_categories(ctx))
    return ctx.wrap(data, cached=hit)


def _failure_categories(ctx: Ctx) -> list[FailureCategory]:
    final = final_attempts(ctx.f)
    category = func.coalesce(final.c.failure_category, "uncategorized")
    rows = ctx.db.execute(
        select(
            category.label("category"),
            func.count().label("failures"),
            (100.0 * func.count() / func.sum(func.count()).over()).label("share"),
        )
        .where(final.c.status == TestResultStatus.FAIL)
        .group_by(category)
        .order_by(func.count().desc(), category)
    ).all()
    return [FailureCategory(category=r.category, failures=r.failures, share_pct=num(r.share)) for r in rows]


# --------------------------------------------------------------------------- queue


class Parallelism(BaseModel):
    available: Literal[True] = True
    peak_concurrent_runs: int
    avg_concurrent_runs: float | None
    note: str = "Derived from overlapping run start/end times in the selected range."


class QueueStats(BaseModel):
    runs_with_queue_data: int
    avg_queue_seconds: float | None
    p50_queue_seconds: float | None
    p90_queue_seconds: float | None
    max_queue_seconds: int | None
    parallelism: Parallelism | Unavailable


@router.get("/queue", response_model=Envelope[QueueStats])
def queue(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    f = ctx.f
    q = ctx.db.execute(
        apply_run_filters(
            select(
                func.count(Run.queue_seconds).label("n"),
                func.avg(Run.queue_seconds).label("avg"),
                func.percentile_cont(0.5).within_group(Run.queue_seconds).label("p50"),
                func.percentile_cont(0.9).within_group(Run.queue_seconds).label("p90"),
                func.max(Run.queue_seconds).label("max"),
            ),
            f,
        )
    ).one()

    timed = apply_run_filters(select(Run.started_at, Run.ended_at), f).where(Run.ended_at.is_not(None)).cte("timed")
    events = union_all(
        select(timed.c.started_at.label("ts"), literal(1).label("delta")),
        select(timed.c.ended_at.label("ts"), literal(-1).label("delta")),
    ).subquery("events")
    running = select(
        func.sum(events.c.delta).over(order_by=(events.c.ts, events.c.delta)).label("concurrent")
    ).subquery("running")
    par = ctx.db.execute(
        select(
            select(func.max(running.c.concurrent)).scalar_subquery().label("peak"),
            select(func.sum(extract("epoch", timed.c.ended_at - timed.c.started_at))).scalar_subquery().label("busy"),
        )
    ).one()
    parallelism: Parallelism | Unavailable
    if par.peak is None:
        parallelism = Unavailable(reason="No runs with both start and end timestamps in the selected range")
    else:
        parallelism = Parallelism(
            peak_concurrent_runs=int(par.peak),
            avg_concurrent_runs=num(float(par.busy or 0) / f.period.length.total_seconds()),
        )
    return ctx.wrap(
        QueueStats(
            runs_with_queue_data=q.n, avg_queue_seconds=num(q.avg), p50_queue_seconds=num(q.p50),
            p90_queue_seconds=num(q.p90), max_queue_seconds=q.max, parallelism=parallelism,
        )  # fmt: skip
    )
