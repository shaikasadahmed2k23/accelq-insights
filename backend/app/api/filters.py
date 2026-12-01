"""Shared dashboard filters.

Every dashboard endpoint takes the same query parameters, so a dashboard URL fully describes
what is shown and can be shared:

    ?range=7d|30d|90d|quarter|custom [&from=YYYY-MM-DD&to=YYYY-MM-DD] [&compare=true]
    &project_ids=1&project_ids=2 &job_ids=.. &environments=.. &browsers=.. &os=..  [&tenant_id=N]

Periods are whole UTC days, half-open [start, end):
- 7d / 30d / 90d: the last N days including today.
- quarter: the current calendar quarter, from its first day through today.
- custom: `from` through `to`, both inclusive.
The comparison ("previous") period has the same length and ends where the current one starts.

`apply_run_filters` is the ONE place run filters are turned into SQL, so every endpoint filters
identically.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal, TypeVar

from fastapi import HTTPException, Query, status
from sqlalchemy import Select

from app.config import get_settings
from app.models import Run

RangeKey = Literal["7d", "30d", "90d", "quarter", "custom"]
DIMENSION_FILTERS = ("job_ids", "environments", "browsers", "os")
DATE_FILTERS = ("range", "from", "to", "compare")

S = TypeVar("S", bound=Select[Any])


@dataclass(frozen=True)
class Period:
    start: datetime  # inclusive, UTC midnight
    end: datetime  # exclusive, UTC midnight

    @property
    def length(self) -> timedelta:
        return self.end - self.start

    @property
    def days(self) -> int:
        return self.length.days

    def previous(self) -> Period:
        return Period(self.start - self.length, self.start)

    def as_dict(self) -> dict[str, str]:
        """Inclusive dates, as a user would type them."""
        return {"from": self.start.date().isoformat(), "to": (self.end - timedelta(days=1)).date().isoformat()}


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def resolve_period(range_key: RangeKey, from_date: date | None, to_date: date | None, today: date) -> Period:
    end = _midnight(today + timedelta(days=1))
    if range_key == "custom":
        if from_date is None or to_date is None:
            raise ValueError("range=custom requires both 'from' and 'to' (YYYY-MM-DD)")
        if to_date < from_date:
            raise ValueError("'to' must be on or after 'from'")
        return Period(_midnight(from_date), _midnight(to_date + timedelta(days=1)))
    if range_key == "quarter":
        first_month = 3 * ((today.month - 1) // 3) + 1
        return Period(_midnight(date(today.year, first_month, 1)), end)
    days = {"7d": 7, "30d": 30, "90d": 90}[range_key]
    return Period(end - timedelta(days=days), end)


@dataclass(frozen=True)
class Filters:
    tenant_id: int
    range: RangeKey
    period: Period
    compare: bool = False
    project_ids: tuple[int, ...] = ()
    job_ids: tuple[int, ...] = ()
    environments: tuple[str, ...] = ()
    browsers: tuple[str, ...] = ()
    os: tuple[str, ...] = ()

    @property
    def previous_period(self) -> Period:
        return self.period.previous()

    def applied(self, ignored: tuple[str, ...] = ()) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tenant_id": self.tenant_id,
            "range": self.range,
            "period": self.period.as_dict(),
            "compare": self.compare,
            "project_ids": list(self.project_ids),
            "job_ids": list(self.job_ids),
            "environments": list(self.environments),
            "browsers": list(self.browsers),
            "os": list(self.os),
        }
        if self.compare:
            out["previous_period"] = self.previous_period.as_dict()
        if ignored:
            out["ignored"] = list(ignored)
        return out


def build_filters(
    tenant_id: int,
    range_key: RangeKey = "30d",
    from_date: date | None = None,
    to_date: date | None = None,
    compare: bool = False,
    project_ids: list[int] | tuple[int, ...] = (),
    job_ids: list[int] | tuple[int, ...] = (),
    environments: list[str] | tuple[str, ...] = (),
    browsers: list[str] | tuple[str, ...] = (),
    os: list[str] | tuple[str, ...] = (),
    today: date | None = None,
) -> Filters:
    period = resolve_period(range_key, from_date, to_date, today or datetime.now(UTC).date())
    return Filters(
        tenant_id=tenant_id,
        range=range_key,
        period=period,
        compare=compare,
        project_ids=tuple(sorted(set(project_ids))),
        job_ids=tuple(sorted(set(job_ids))),
        environments=tuple(sorted(set(environments))),
        browsers=tuple(sorted(set(browsers))),
        os=tuple(sorted(set(os))),
    )


def resolve_tenant_id(tenant_id: int | None) -> int:
    resolved = tenant_id if tenant_id is not None else get_settings().default_tenant_id
    if resolved is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "tenant_id is required (no DEFAULT_TENANT_ID configured)")
    return resolved


def get_filters(
    tenant_id: int | None = Query(None, description="Defaults to DEFAULT_TENANT_ID"),
    range_key: RangeKey = Query("30d", alias="range"),
    from_date: date | None = Query(None, alias="from", description="YYYY-MM-DD, with range=custom"),
    to_date: date | None = Query(None, alias="to", description="YYYY-MM-DD inclusive, with range=custom"),
    compare: bool = Query(False, description="Also return the previous period of equal length"),
    project_ids: list[int] = Query([]),
    job_ids: list[int] = Query([]),
    environments: list[str] = Query([]),
    browsers: list[str] = Query([]),
    os_: list[str] = Query([], alias="os"),
) -> Filters:
    try:
        return build_filters(
            resolve_tenant_id(tenant_id), range_key, from_date, to_date, compare,
            project_ids, job_ids, environments, browsers, os_,
        )  # fmt: skip
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


def apply_run_filters(
    stmt: S,
    f: Filters,
    *,
    dates: bool = True,
    previous: bool = False,
    dimensions: bool = True,
) -> S:
    """Restrict a SELECT that involves `runs` to the tenant and the user's filters.

    dates=False      ignore the date range (snapshot views)
    previous=True    use the comparison period instead of the current one
    dimensions=False apply only tenant + project (job/environment/browser/os ignored)
    """
    stmt = stmt.where(Run.tenant_id == f.tenant_id)
    if f.project_ids:
        stmt = stmt.where(Run.project_id.in_(f.project_ids))
    if dimensions:
        if f.job_ids:
            stmt = stmt.where(Run.job_id.in_(f.job_ids))
        if f.environments:
            stmt = stmt.where(Run.environment.in_(f.environments))
        if f.browsers:
            stmt = stmt.where(Run.browser.in_(f.browsers))
        if f.os:
            stmt = stmt.where(Run.os.in_(f.os))
    if dates:
        period = f.previous_period if previous else f.period
        stmt = stmt.where(Run.started_at >= period.start, Run.started_at < period.end)
    return stmt
