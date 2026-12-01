"""Response envelope and per-request context shared by all dashboard routes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Generic, Literal, TypeVar

from fastapi import Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.filters import Filters, RangeKey, get_filters, resolve_tenant_id
from app.db import get_db
from app.models import SyncRun, SyncStatus, Tenant

T = TypeVar("T")
DataSource = Literal["collected", "demo", "unconfirmed"]


class AppliedPeriod(BaseModel):
    """Inclusive UTC dates, as a user would type them."""

    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str


class FiltersApplied(BaseModel):
    """Echo of the filters the endpoint actually used. Endpoints without filters (views, settings)
    only fill tenant_id. `ignored` lists accepted query params this endpoint does not apply."""

    tenant_id: int
    range: RangeKey | None = None
    period: AppliedPeriod | None = None
    previous_period: AppliedPeriod | None = None
    compare: bool | None = None
    project_ids: list[int] | None = None
    job_ids: list[int] | None = None
    environments: list[str] | None = None
    browsers: list[str] | None = None
    os: list[str] | None = None
    ignored: list[str] = []


class Meta(BaseModel):
    last_synced_at: datetime | None
    filters_applied: FiltersApplied
    data_source: DataSource
    # Per-section overrides when one response mixes confirmed and unconfirmed sources.
    section_sources: dict[str, DataSource] = {}
    # True when served from the in-process cache (see app/api/cache.py).
    cached: bool = False


class Envelope(BaseModel, Generic[T]):
    data: T
    meta: Meta


class Unavailable(BaseModel):
    available: Literal[False] = False
    reason: str


def rate(numerator: float | int | None, denominator: float | int | None) -> float | None:
    """Percentage rounded to 2 dp; None when the denominator is 0 (avoids fake 0%)."""
    if not denominator:
        return None
    return round(100.0 * float(numerator or 0) / float(denominator), 2)


def num(value: Any) -> float | None:
    return None if value is None else round(float(value), 2)


@dataclass
class Ctx:
    db: Session
    tenant: Tenant
    filters: Filters | None

    @property
    def f(self) -> Filters:
        if self.filters is None:
            raise RuntimeError("This endpoint was declared without filters")
        return self.filters

    def source(self, group3: bool = False) -> DataSource:
        """demo tenants -> "demo"; users/activity/assets for real tenants -> "unconfirmed" until the
        ACCELQ endpoints for them are confirmed; everything else -> "collected"."""
        if self.tenant.is_demo:
            return "demo"
        return "unconfirmed" if group3 else "collected"

    def wrap(
        self,
        data: Any,
        *,
        group3: bool = False,
        ignored: tuple[str, ...] = (),
        section_sources: dict[str, DataSource] | None = None,
        cached: bool = False,
    ) -> dict[str, Any]:
        last_synced = self.db.scalar(
            select(func.max(SyncRun.finished_at)).where(
                SyncRun.tenant_id == self.tenant.id, SyncRun.status == SyncStatus.SUCCESS
            )
        )
        applied = self.filters.applied(ignored) if self.filters else {"tenant_id": self.tenant.id}
        return {
            "data": data,
            "meta": Meta(
                last_synced_at=last_synced,
                filters_applied=FiltersApplied.model_validate(applied),
                data_source=self.source(group3),
                section_sources=section_sources or {},
                cached=cached,
            ),
        }


def _load_tenant(db: Session, tenant_id: int) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Tenant {tenant_id} not found")
    return tenant


def get_ctx(filters: Filters = Depends(get_filters), db: Session = Depends(get_db)) -> Ctx:
    return Ctx(db=db, tenant=_load_tenant(db, filters.tenant_id), filters=filters)


def get_tenant_ctx(
    tenant_id: int | None = Query(None, description="Defaults to DEFAULT_TENANT_ID"),
    db: Session = Depends(get_db),
) -> Ctx:
    """For endpoints that are tenant-scoped but take no dashboard filters (views, settings)."""
    return Ctx(db=db, tenant=_load_tenant(db, resolve_tenant_id(tenant_id)), filters=None)


def is_partial(bucket_start: datetime, natural_end: datetime, clipped_end: datetime, now: datetime | None = None) -> bool:
    """A bucket is partial when it is still in progress (contains now) or the range cuts it short."""
    now = now or datetime.now(UTC)
    return (bucket_start <= now < natural_end) or clipped_end < natural_end
