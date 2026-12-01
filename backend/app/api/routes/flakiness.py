"""Flakiness dashboards. Definitions: see app/analytics/flakiness.py. Responses are cached
(app/api/cache.py); meta.cached says whether this one was."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.analytics import flakiness as fl
from app.analytics.timezones import UnknownTimeZoneError, canonical_zone
from app.api.cache import cached
from app.api.common import Ctx, Envelope, get_ctx, num, rate
from app.models import TestResultStatus

router = APIRouter(prefix="/flakiness", tags=["flakiness"])


def get_params(
    ctx: Ctx = Depends(get_ctx),
    min_runs: int | None = Query(None, ge=2, le=1000, description="Overrides app_settings.flaky_min_runs"),
    threshold_pct: float | None = Query(None, ge=0, le=100, description="Overrides app_settings.flaky_threshold_pct"),
    last_n: int | None = Query(None, ge=2, le=500, description="Overrides app_settings.flaky_last_n_runs"),
    outage_threshold_pct: float | None = Query(
        None, ge=0, le=100, description="Overrides app_settings.outage_fail_threshold_pct"
    ),
) -> fl.FlakinessParams:
    return fl.resolve_params(ctx.db, ctx.tenant.id, min_runs, threshold_pct, last_n, outage_threshold_pct)


class ParamsOut(BaseModel):
    min_runs: int
    threshold_pct: float
    last_n: int
    outage_threshold_pct: float
    outage_runs_excluded: int = Field(description="Runs in the filtered range treated as outages and left out")


def _params_out(ctx: Ctx, p: fl.FlakinessParams) -> ParamsOut:
    return ParamsOut(
        min_runs=p.min_runs, threshold_pct=p.threshold_pct, last_n=p.last_n,
        outage_threshold_pct=p.outage_threshold_pct, outage_runs_excluded=fl.outage_runs_excluded(ctx.db, ctx.f, p),
    )  # fmt: skip


class ProjectFlakiness(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    flakiness_rate: float | None
    flaky_test_count: int
    tests_evaluated: int
    low_confidence_tests: int


class FlakinessSummary(BaseModel):
    params: ParamsOut
    flakiness_rate: float | None = Field(description="Pooled flips / transitions over confident tests")
    flaky_test_count: int
    tests_evaluated: int
    low_confidence_tests: int = Field(description="Tests with fewer than min_runs results (excluded above)")
    rerun_to_pass_rate: float | None = Field(description="Retried failures that later passed, outage runs excluded")
    retried_failures: int
    retries_passed: int
    outage_retries_excluded: int = Field(description="Retried failures in outage runs, left out of rerun_to_pass_rate")
    per_project: list[ProjectFlakiness]


@router.get("/summary", response_model=Envelope[FlakinessSummary])
def flakiness_summary(ctx: Ctx = Depends(get_ctx), p: fl.FlakinessParams = Depends(get_params)) -> dict[str, Any]:
    def compute() -> FlakinessSummary:
        s = fl.summary(ctx.db, ctx.f, p)
        o = s["overall"]  # None when no test results match the filters
        return FlakinessSummary(
            params=_params_out(ctx, p),
            flakiness_rate=num(o.rate) if o else None,
            flaky_test_count=o.flaky if o else 0,
            tests_evaluated=o.evaluated if o else 0,
            low_confidence_tests=o.low_conf if o else 0,
            rerun_to_pass_rate=rate(s["retries_passed"], s["retried_failures"]),
            retried_failures=s["retried_failures"],
            retries_passed=s["retries_passed"],
            outage_retries_excluded=s["outage_retries_excluded"],
            per_project=[
                ProjectFlakiness(
                    project_id=r.id, project_code=r.project_code, project_name=r.name, flakiness_rate=num(r.rate),
                    flaky_test_count=r.flaky, tests_evaluated=r.evaluated, low_confidence_tests=r.low_conf,
                )  # fmt: skip
                for r in s["per_project"]
            ],
        )

    data, hit = cached(ctx, "flakiness.summary", p, compute)
    return ctx.wrap(data, cached=hit)


class TimelineEntry(BaseModel):
    run_id: int
    started_at: datetime
    status: TestResultStatus = Field(description="Final attempt in that run")
    is_outage: bool = Field(description="Outage run: shown, but excluded from the flakiness rate")
    build_version: str | None


class FlakyTest(BaseModel):
    test_case_id: int
    accelq_test_id: str
    name: str
    project_id: int
    project_code: str
    project_name: str
    flakiness_rate: float | None
    runs: int
    flips: int
    failures: int
    same_build_flaky: bool
    low_confidence: bool
    is_flaky: bool
    timeline: list[TimelineEntry] = Field(
        description="Final attempts from the start of the last-N window, oldest -> newest. Includes outage runs "
        "(is_outage) and not_run/skipped results for display; the non-outage pass/fail entries are the `runs` counted."
    )


class FlakyTests(BaseModel):
    params: ParamsOut
    tests: list[FlakyTest]


@router.get("/tests", response_model=Envelope[FlakyTests])
def flaky_tests(
    ctx: Ctx = Depends(get_ctx),
    p: fl.FlakinessParams = Depends(get_params),
    limit: int = Query(20, ge=1, le=200),
    only_flaky: bool = Query(False, description="Only tests above the threshold (or same-build flaky)"),
) -> dict[str, Any]:
    def compute() -> FlakyTests:
        rows = fl.top_tests(ctx.db, ctx.f, p, limit, only_flaky)
        timelines = fl.timelines(ctx.db, ctx.f, p, {r.test_case_id: r.window_start for r in rows})
        return FlakyTests(
            params=_params_out(ctx, p),
            tests=[
                FlakyTest(
                    test_case_id=r.test_case_id, accelq_test_id=r.accelq_test_id, name=r.name,
                    project_id=r.project_id, project_code=r.project_code, project_name=r.project_name, flakiness_rate=num(r.flakiness_rate),
                    runs=r.runs, flips=r.flips, failures=r.failures, same_build_flaky=r.same_build_flaky,
                    low_confidence=r.low_confidence, is_flaky=r.is_flaky,
                    timeline=[
                        TimelineEntry(
                            run_id=t.run_id, started_at=t.started_at, status=t.status, is_outage=t.is_outage,
                            build_version=t.build_version,
                        )
                        for t in timelines.get(r.test_case_id, [])
                    ],
                )  # fmt: skip
                for r in rows
            ],
        )

    data, hit = cached(ctx, "flakiness.tests", (p, limit, only_flaky), compute)
    return ctx.wrap(data, cached=hit)


class DimensionFlakiness(BaseModel):
    value: str | None
    flakiness_rate: float | None
    tests_evaluated: int
    results: int
    failures: int
    fail_rate: float | None


class FlakinessByDimension(BaseModel):
    by: fl.Dimension
    tz: str = Field(description="Canonical IANA time zone used for hour_of_day buckets (aliases resolved)")
    params: ParamsOut
    items: list[DimensionFlakiness]


@router.get("/by-dimension", response_model=Envelope[FlakinessByDimension])
def flakiness_by_dimension(
    ctx: Ctx = Depends(get_ctx),
    p: fl.FlakinessParams = Depends(get_params),
    by: fl.Dimension = "environment",
    tz: str = Query("UTC", max_length=64, description="IANA time zone for hour_of_day, e.g. Europe/London"),
) -> dict[str, Any]:
    try:
        tz = canonical_zone(tz)  # legacy aliases (Asia/Calcutta) -> Asia/Kolkata, which Postgres knows
    except UnknownTimeZoneError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown time zone: {tz}") from exc

    def compute() -> FlakinessByDimension:
        return FlakinessByDimension(
            by=by,
            tz=tz,
            params=_params_out(ctx, p),
            items=[
                DimensionFlakiness(
                    value=r.dim, flakiness_rate=num(r.rate), tests_evaluated=r.tests_evaluated,
                    results=r.results, failures=r.failures, fail_rate=rate(r.failures, r.results),
                )  # fmt: skip
                for r in fl.by_dimension(ctx.db, ctx.f, p, by, tz)
            ],
        )

    data, hit = cached(ctx, "flakiness.by_dimension", (p, by, tz), compute)
    return ctx.wrap(data, cached=hit)
