from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.common import Ctx, Envelope, get_tenant_ctx
from app.models import AppSettings, Job

router = APIRouter(tags=["settings"])


class SettingsOut(BaseModel):
    stale_asset_days: int
    flaky_min_runs: int
    flaky_threshold_pct: float
    flaky_last_n_runs: int
    outage_fail_threshold_pct: float
    sync_interval_minutes: int
    build_version_param_key: str | None


class SettingsUpdate(BaseModel):
    """Partial update: only fields present in the body change (send null to clear build_version_param_key)."""

    stale_asset_days: int | None = Field(None, ge=1, le=3650)
    flaky_min_runs: int | None = Field(None, ge=2, le=1000)
    flaky_threshold_pct: float | None = Field(None, ge=0, le=100)
    flaky_last_n_runs: int | None = Field(None, ge=2, le=500)
    outage_fail_threshold_pct: float | None = Field(None, ge=0, le=100)
    sync_interval_minutes: int | None = Field(None, ge=5, le=1440)
    build_version_param_key: str | None = Field(None, max_length=200)


def _settings(ctx: Ctx) -> AppSettings:
    s = ctx.db.scalars(select(AppSettings).where(AppSettings.tenant_id == ctx.tenant.id)).one_or_none()
    if s is None:  # every tenant gets a row with the column defaults
        s = AppSettings(tenant_id=ctx.tenant.id)
        ctx.db.add(s)
        ctx.db.commit()
        ctx.db.refresh(s)
    return s


def _out(s: AppSettings) -> SettingsOut:
    return SettingsOut(
        stale_asset_days=s.stale_asset_days, flaky_min_runs=s.flaky_min_runs,
        flaky_threshold_pct=float(s.flaky_threshold_pct), flaky_last_n_runs=s.flaky_last_n_runs,
        outage_fail_threshold_pct=float(s.outage_fail_threshold_pct),
        sync_interval_minutes=s.sync_interval_minutes, build_version_param_key=s.build_version_param_key,
    )  # fmt: skip


@router.get("/settings", response_model=Envelope[SettingsOut])
def get_app_settings(ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    return ctx.wrap(_out(_settings(ctx)))


@router.put("/settings", response_model=Envelope[SettingsOut])
def update_app_settings(body: SettingsUpdate, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    s = _settings(ctx)
    for field in body.model_fields_set:
        value = getattr(body, field)
        if value is None and field != "build_version_param_key":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{field} cannot be null")
        setattr(s, field, value)
    ctx.db.commit()
    ctx.db.refresh(s)
    return ctx.wrap(_out(s))


class RegressionFlag(BaseModel):
    is_regression: bool


class JobOut(BaseModel):
    id: int
    project_id: int
    job_name: str
    test_type: str | None
    is_regression: bool


@router.put("/jobs/{job_id}/regression", response_model=Envelope[JobOut])
def set_job_regression(job_id: int, body: RegressionFlag, ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    """Nominate (or un-nominate) a job as a regression job. Regression Time only uses these jobs."""
    job = ctx.db.get(Job, job_id)
    if job is None or job.tenant_id != ctx.tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Job {job_id} not found")
    job.is_regression = body.is_regression
    ctx.db.commit()
    return ctx.wrap(
        JobOut(
            id=job.id, project_id=job.project_id, job_name=job.job_name,
            test_type=job.test_type.value if job.test_type else None, is_regression=job.is_regression,
        )  # fmt: skip
    )
