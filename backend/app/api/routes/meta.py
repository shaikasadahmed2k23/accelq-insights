from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute

from app.api.common import Ctx, Envelope, get_tenant_ctx
from app.models import Job, Project, Run

router = APIRouter(prefix="/meta", tags=["meta"])


class ProjectOption(BaseModel):
    id: int
    code: str
    name: str


class JobOption(BaseModel):
    id: int
    project_id: int
    name: str
    test_type: str | None
    is_regression: bool


class FilterOptions(BaseModel):
    projects: list[ProjectOption]
    jobs: list[JobOption]
    environments: list[str]
    browsers: list[str]
    os: list[str]
    trigger_sources: list[str]
    ranges: list[str]


def _distinct(ctx: Ctx, column: InstrumentedAttribute[Any]) -> list[str]:
    return list(ctx.db.scalars(select(column).where(Run.tenant_id == ctx.tenant.id).distinct().order_by(column)))


@router.get("/filters", response_model=Envelope[FilterOptions])
def filter_options(ctx: Ctx = Depends(get_tenant_ctx)) -> dict[str, Any]:
    """Options for every dashboard dropdown."""
    projects = ctx.db.execute(
        select(Project.id, Project.project_code, Project.name).where(Project.tenant_id == ctx.tenant.id).order_by(Project.name)
    ).all()
    jobs = ctx.db.execute(
        select(Job.id, Job.project_id, Job.job_name, Job.test_type, Job.is_regression)
        .where(Job.tenant_id == ctx.tenant.id)
        .order_by(Job.job_name)
    ).all()
    return ctx.wrap(
        FilterOptions(
            projects=[ProjectOption(id=p.id, code=p.project_code, name=p.name) for p in projects],
            jobs=[
                JobOption(
                    id=j.id, project_id=j.project_id, name=j.job_name,
                    test_type=j.test_type.value if j.test_type else None, is_regression=j.is_regression,
                )  # fmt: skip
                for j in jobs
            ],
            environments=_distinct(ctx, Run.environment),
            browsers=_distinct(ctx, Run.browser),
            os=_distinct(ctx, Run.os),
            # Not a filter: tells the UI whether a "by trigger" breakdown has anything to show.
            trigger_sources=[t for t in _distinct(ctx, Run.trigger_source) if t is not None],
            ranges=["7d", "30d", "90d", "quarter", "custom"],
        )
    )
