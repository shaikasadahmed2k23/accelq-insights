"""All-time snapshot. Ignores the date range and job/environment/browser/os filters; the project
filter applies. Field names say "last_run_*" (each project's most recent run) or "all_time_*"
so the two can never be confused."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Numeric, cast, func, select

from app.api.common import Ctx, Envelope, get_ctx, num, rate
from app.api.filters import DATE_FILTERS, DIMENSION_FILTERS, apply_run_filters
from app.models import Asset, AssetType, Project, Run, TestResult

router = APIRouter(tags=["snapshot"])


class CurrentStatus(BaseModel):
    """Sum of each project's LAST run (one run per project)."""

    basis: str = "last_run_per_project"
    projects_included: int
    last_run_pass_count: int
    last_run_fail_count: int
    last_run_not_run_count: int
    last_run_skipped_count: int
    last_run_total_count: int
    last_run_pass_pct: float | None
    last_run_fail_pct: float | None
    last_run_not_run_pct: float | None


class ProjectSnapshot(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    all_time_total_runs: int
    all_time_tests_executed: int
    all_time_pass_rate: float | None
    last_run_id: int | None
    last_run_at: datetime | None
    last_run_status: str | None
    last_run_pass_count: int | None
    last_run_fail_count: int | None
    last_run_not_run_count: int | None
    assets_total: int


class SnapshotTotals(BaseModel):
    """The per-project table's Total row: sums over exactly the rows in `per_project`, computed in
    SQL. all_time_pass_rate = all-time passes / all-time tests executed (not an average of rates)."""

    projects: int
    all_time_total_runs: int
    all_time_tests_executed: int
    all_time_pass_count: int
    all_time_pass_rate: float | None
    last_run_pass_count: int
    last_run_fail_count: int
    last_run_not_run_count: int
    assets_total: int


class Snapshot(BaseModel):
    all_time_total_runs: int
    all_time_tests_executed: int = Field(description="Sum of tests per run (a test executed in 10 runs counts 10)")
    all_time_distinct_test_cases_executed: int
    current_status: CurrentStatus
    assets_by_type: dict[str, int]
    per_project: list[ProjectSnapshot]
    totals: SnapshotTotals


@router.get("/snapshot", response_model=Envelope[Snapshot])
def snapshot(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    f = ctx.f
    runs_all = apply_run_filters(
        select(
            Run.project_id,
            func.count().label("runs"),
            func.coalesce(func.sum(Run.total_test_count), 0).label("tests"),
            func.coalesce(func.sum(Run.pass_count), 0).label("passed"),
        ),
        f, dates=False, dimensions=False,
    ).group_by(Run.project_id).subquery()  # fmt: skip

    last_run = (
        apply_run_filters(
            select(
                Run.project_id, Run.id, Run.started_at, Run.status,
                Run.pass_count, Run.fail_count, Run.not_run_count, Run.skipped_count, Run.total_test_count,
            ),
            f, dates=False, dimensions=False,
        )  # fmt: skip
        .where(Run.started_at.is_not(None))
        .distinct(Run.project_id)
        .order_by(Run.project_id, Run.started_at.desc(), Run.id.desc())
        .subquery()
    )

    asset_counts = (
        select(Asset.project_id, func.count().label("assets"))
        .where(Asset.tenant_id == ctx.tenant.id, Asset.is_deleted.is_(False))
        .group_by(Asset.project_id)
        .subquery()
    )

    projects_q = (
        select(
            Project.id, Project.project_code, Project.name,
            func.coalesce(runs_all.c.runs, 0).label("runs"),
            func.coalesce(runs_all.c.tests, 0).label("tests"),
            runs_all.c.passed,
            last_run.c.id.label("last_id"), last_run.c.started_at.label("last_at"), last_run.c.status.label("last_status"),
            last_run.c.pass_count, last_run.c.fail_count, last_run.c.not_run_count,
            func.coalesce(asset_counts.c.assets, 0).label("assets"),
        )  # fmt: skip
        .outerjoin(runs_all, runs_all.c.project_id == Project.id)
        .outerjoin(last_run, last_run.c.project_id == Project.id)
        .outerjoin(asset_counts, asset_counts.c.project_id == Project.id)
        .where(Project.tenant_id == ctx.tenant.id)
        .order_by(Project.name)
    )
    if f.project_ids:
        projects_q = projects_q.where(Project.id.in_(f.project_ids))
    rows = ctx.db.execute(projects_q).all()
    table = projects_q.order_by(None).subquery()
    t = ctx.db.execute(
        select(
            func.count().label("projects"),
            func.coalesce(func.sum(table.c.runs), 0).label("runs"),
            func.coalesce(func.sum(table.c.tests), 0).label("tests"),
            func.coalesce(func.sum(table.c.passed), 0).label("passed"),
            func.coalesce(func.sum(table.c.pass_count), 0).label("lr_pass"),
            func.coalesce(func.sum(table.c.fail_count), 0).label("lr_fail"),
            func.coalesce(func.sum(table.c.not_run_count), 0).label("lr_not_run"),
            func.coalesce(func.sum(table.c.assets), 0).label("assets"),
            func.round(
                cast(100.0 * func.sum(table.c.passed) / func.nullif(func.sum(table.c.tests), 0), Numeric), 2
            ).label("pass_rate"),
        )
    ).one()

    status_row = ctx.db.execute(
        select(
            func.count().label("projects"),
            func.coalesce(func.sum(last_run.c.pass_count), 0).label("lr_passed"),
            func.coalesce(func.sum(last_run.c.fail_count), 0).label("lr_failed"),
            func.coalesce(func.sum(last_run.c.not_run_count), 0).label("lr_not_run"),
            func.coalesce(func.sum(last_run.c.skipped_count), 0).label("lr_skipped"),
            func.coalesce(func.sum(last_run.c.total_test_count), 0).label("lr_total"),
        )
    ).one()
    totals = ctx.db.execute(
        select(func.coalesce(func.sum(runs_all.c.runs), 0), func.coalesce(func.sum(runs_all.c.tests), 0))
    ).one()
    distinct_tests = ctx.db.scalar(
        select(func.count(func.distinct(TestResult.test_case_id))).where(
            TestResult.run_id.in_(apply_run_filters(select(Run.id), f, dates=False, dimensions=False))
        )
    )
    asset_q = (
        select(Asset.asset_type, func.count())
        .where(Asset.tenant_id == ctx.tenant.id, Asset.is_deleted.is_(False))
        .group_by(Asset.asset_type)
    )
    if f.project_ids:
        asset_q = asset_q.where(Asset.project_id.in_(f.project_ids))
    assets_by_type = {t.value: 0 for t in AssetType} | {t.value: c for t, c in ctx.db.execute(asset_q).all()}

    data = Snapshot(
        all_time_total_runs=totals[0],
        all_time_tests_executed=totals[1],
        all_time_distinct_test_cases_executed=distinct_tests or 0,
        current_status=CurrentStatus(
            projects_included=status_row.projects,
            last_run_pass_count=status_row.lr_passed,
            last_run_fail_count=status_row.lr_failed,
            last_run_not_run_count=status_row.lr_not_run,
            last_run_skipped_count=status_row.lr_skipped,
            last_run_total_count=status_row.lr_total,
            last_run_pass_pct=rate(status_row.lr_passed, status_row.lr_total),
            last_run_fail_pct=rate(status_row.lr_failed, status_row.lr_total),
            last_run_not_run_pct=rate(status_row.lr_not_run, status_row.lr_total),
        ),
        assets_by_type=assets_by_type,
        per_project=[
            ProjectSnapshot(
                project_id=r.id, project_code=r.project_code, project_name=r.name,
                all_time_total_runs=r.runs, all_time_tests_executed=r.tests,
                all_time_pass_rate=rate(r.passed, r.tests),
                last_run_id=r.last_id, last_run_at=r.last_at,
                last_run_status=r.last_status.value if r.last_status else None,
                last_run_pass_count=r.pass_count, last_run_fail_count=r.fail_count,
                last_run_not_run_count=r.not_run_count, assets_total=r.assets,
            )  # fmt: skip
            for r in rows
        ],
        totals=SnapshotTotals(
            projects=t.projects, all_time_total_runs=t.runs, all_time_tests_executed=t.tests,
            all_time_pass_count=t.passed, all_time_pass_rate=num(t.pass_rate),
            last_run_pass_count=t.lr_pass, last_run_fail_count=t.lr_fail, last_run_not_run_count=t.lr_not_run,
            assets_total=t.assets,
        ),  # fmt: skip
    )
    return ctx.wrap(
        data,
        ignored=DATE_FILTERS + DIMENSION_FILTERS,
        section_sources={
            "assets_by_type": ctx.source(group3=True),
            "per_project.assets_total": ctx.source(group3=True),
            "totals.assets_total": ctx.source(group3=True),
        },
    )
