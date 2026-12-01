"""Asset building (Group 3: data_source="unconfirmed" for real tenants until ACCELQ confirms the
endpoint). Filters: tenant and project. The date range applies to accelq_created_at (or to
accelq_modified_at for maintenance). Run dimension filters do not apply and are reported as
ignored. Deleted assets (is_deleted) are excluded unless a field says otherwise. Asset types are
always reported separately.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Integer, String, and_, cast, column, extract, func, literal, literal_column, or_, select, true, values
from sqlalchemy.sql.elements import ColumnElement

from app.api.common import Ctx, Envelope, get_ctx, num, rate
from app.api.filters import DIMENSION_FILTERS
from app.models import AppSettings, Asset, AssetType, Project, User

router = APIRouter(prefix="/assets", tags=["assets"])
TYPES = [t.value for t in AssetType]


def _scope(ctx: Ctx, *, include_deleted: bool = False) -> list[ColumnElement[bool]]:
    conds: list[ColumnElement[bool]] = [Asset.tenant_id == ctx.tenant.id]
    if not include_deleted:
        conds.append(Asset.is_deleted.is_(False))
    if ctx.f.project_ids:
        conds.append(Asset.project_id.in_(ctx.f.project_ids))
    return conds


def _in_period(ctx: Ctx, col: Any) -> list[ColumnElement[bool]]:
    return [col >= ctx.f.period.start, col < ctx.f.period.end]


def _wrap(ctx: Ctx, data: Any, ignored: tuple[str, ...] = DIMENSION_FILTERS) -> dict[str, Any]:
    return ctx.wrap(data, group3=True, ignored=ignored)


def _type_counts(cond: ColumnElement[bool] | None = None) -> list[Any]:
    """count(*) FILTER (WHERE asset_type = X [AND cond]) for every type, labelled by type."""
    out = []
    for t in AssetType:
        c = Asset.asset_type == t
        out.append(func.count().filter(c if cond is None else and_(c, cond)).label(t.value))
    return out


def _types_table() -> Any:
    return values(column("asset_type", String), name="types").data([(t,) for t in TYPES])


def _stale_days(ctx: Ctx, days: int | None) -> int:
    if days is not None:
        return days
    return ctx.db.scalar(select(AppSettings.stale_asset_days).where(AppSettings.tenant_id == ctx.tenant.id)) or 30


def _stale_condition(days: int) -> ColumnElement[bool]:
    cutoff = datetime.now(UTC) - timedelta(days=days)
    return Asset.last_executed_at.is_(None) | (Asset.last_executed_at < cutoff)


# --------------------------------------------------------------------------- summary


class AssetSummary(BaseModel):
    total_active: int
    active_by_type: dict[str, int]
    deleted: int
    created_in_period_by_type: dict[str, int]
    modified_in_period_by_type: dict[str, int]
    stale_days: int
    stale_by_type: dict[str, int]
    never_executed_by_type: dict[str, int]


@router.get("/summary", response_model=Envelope[AssetSummary])
def asset_summary(ctx: Ctx = Depends(get_ctx), stale_days: int | None = Query(None, ge=1, le=3650)) -> dict[str, Any]:
    days = _stale_days(ctx, stale_days)
    created = and_(*_in_period(ctx, Asset.accelq_created_at))
    modified = and_(*_in_period(ctx, Asset.accelq_modified_at), Asset.accelq_modified_at > Asset.accelq_created_at)
    groups = {
        "active": _type_counts(),
        "created": _type_counts(created),
        "modified": _type_counts(modified),
        "stale": _type_counts(_stale_condition(days)),
        "never": _type_counts(Asset.last_executed_at.is_(None)),
    }
    cols = [c.label(f"{g}__{c.name}") for g, cs in groups.items() for c in cs]
    row = ctx.db.execute(select(*cols).where(*_scope(ctx))).one()._mapping
    deleted = ctx.db.scalar(select(func.count()).where(*_scope(ctx, include_deleted=True), Asset.is_deleted.is_(True))) or 0

    def by_type(group: str) -> dict[str, int]:
        return {t: row[f"{group}__{t}"] for t in TYPES}

    active = by_type("active")
    return _wrap(
        ctx,
        AssetSummary(
            total_active=sum(active.values()), active_by_type=active, deleted=deleted,
            created_in_period_by_type=by_type("created"), modified_in_period_by_type=by_type("modified"),
            stale_days=days, stale_by_type=by_type("stale"), never_executed_by_type=by_type("never"),
        ),  # fmt: skip
    )


# --------------------------------------------------------------------------- timeseries / maintenance


class TypedPoint(BaseModel):
    bucket_start: datetime = Field(description="Inclusive; clipped to the range start")
    bucket_end: datetime = Field(description="Exclusive; clipped to the range end")
    partial: bool = Field(description="True when the calendar bucket is still in progress or extends beyond the range")
    by_type: dict[str, int]
    total: int


class AssetTimeseries(BaseModel):
    mode: Literal["cumulative", "monthly"]
    granularity: Literal["week", "month"]
    points: list[TypedPoint]


def _buckets(granularity: str, start: datetime, end: datetime) -> Any:
    first = func.date_trunc(granularity, literal(start), "UTC")
    last = func.date_trunc(granularity, literal(end - timedelta(microseconds=1)), "UTC")
    return (
        func.generate_series(first, last, literal_column(f"interval '1 {granularity}'"))
        .table_valued("bucket")
        .render_derived(name="buckets")
    )


def _bounds(buckets: Any, granularity: str, start: datetime, end: datetime) -> tuple[Any, Any, Any]:
    """(bucket_start, bucket_end, partial) columns: the calendar bucket clipped to [start, end); partial
    when clipped or still in progress."""
    natural_end = buckets.c.bucket + literal_column(f"interval '1 {granularity}'")
    return (
        func.greatest(buckets.c.bucket, literal(start)).label("bucket_start"),
        func.least(natural_end, literal(end)).label("bucket_end"),
        or_(
            buckets.c.bucket < literal(start),
            natural_end > literal(end),
            and_(buckets.c.bucket <= func.now(), natural_end > func.now()),  # still in progress
        ).label("partial"),
    )


def _pivot(rows: list[Any], value: str) -> list[TypedPoint]:
    """Reshape (bucket, asset_type) rows into one point per bucket with every type present."""
    points: dict[datetime, TypedPoint] = {}
    for r in rows:
        point = points.get(r.bucket_start)
        if point is None:
            point = points[r.bucket_start] = TypedPoint(
                bucket_start=r.bucket_start, bucket_end=r.bucket_end, partial=r.partial,
                by_type={t: 0 for t in TYPES}, total=0,
            )  # fmt: skip
        point.by_type[r.asset_type] = int(r._mapping[value])
        point.total = sum(point.by_type.values())
    return list(points.values())


@router.get("/timeseries", response_model=Envelope[AssetTimeseries])
def asset_timeseries(
    ctx: Ctx = Depends(get_ctx),
    mode: Literal["cumulative", "monthly"] = "cumulative",
    granularity: Literal["week", "month"] = Query("month", description="Calendar weeks (Monday) or months"),
) -> dict[str, Any]:
    """Calendar buckets over the range (clipped; partial=true when a bucket extends beyond it).
    monthly = assets created in the bucket; cumulative = active assets created up to the end of the
    bucket (including those created before the range)."""
    f = ctx.f
    first_month = ctx.db.scalar(select(func.date_trunc(granularity, literal(f.period.start), "UTC")))
    buckets = _buckets(granularity, f.period.start, f.period.end)
    types = _types_table()
    month = func.date_trunc(granularity, Asset.accelq_created_at, "UTC")
    counts = (
        select(month.label("bucket"), Asset.asset_type, func.count().label("n"))
        .where(*_scope(ctx), Asset.accelq_created_at >= first_month, Asset.accelq_created_at < f.period.end)
        .group_by(month, Asset.asset_type)
        .subquery("counts")
    )
    baseline = (
        select(Asset.asset_type, func.count().label("n"))
        .where(*_scope(ctx), Asset.accelq_created_at < first_month)
        .group_by(Asset.asset_type)
        .subquery("baseline")
    )
    n = func.coalesce(counts.c.n, 0)
    cumulative = func.coalesce(baseline.c.n, 0) + func.sum(n).over(
        partition_by=types.c.asset_type, order_by=buckets.c.bucket
    )
    rows = ctx.db.execute(
        select(
            *_bounds(buckets, granularity, f.period.start, f.period.end),
            types.c.asset_type, n.label("n"), cumulative.label("cumulative"),
        )  # fmt: skip
        .select_from(buckets)
        .join(types, true())
        .outerjoin(counts, and_(counts.c.bucket == buckets.c.bucket, counts.c.asset_type == types.c.asset_type))
        .outerjoin(baseline, baseline.c.asset_type == types.c.asset_type)
        .order_by(buckets.c.bucket, types.c.asset_type)
    ).all()
    return _wrap(
        ctx,
        AssetTimeseries(mode=mode, granularity=granularity, points=_pivot(rows, "cumulative" if mode == "cumulative" else "n")),
    )


class Maintenance(BaseModel):
    granularity: Literal["week", "month"]
    note: str
    self_healing_available: bool = Field(
        default=False, description="ACCELQ self-healing events are not collected yet, so there is no self-healing series"
    )
    points: list[TypedPoint]


@router.get("/maintenance", response_model=Envelope[Maintenance])
def asset_maintenance(ctx: Ctx = Depends(get_ctx), granularity: Literal["week", "month"] = "month") -> dict[str, Any]:
    """Assets modified per period: last modification in the bucket and after creation. (Only the
    latest modification time is known, so an asset counts once, in its latest bucket.)"""
    f = ctx.f
    buckets = _buckets(granularity, f.period.start, f.period.end)
    types = _types_table()
    bucket = func.date_trunc(granularity, Asset.accelq_modified_at, "UTC")
    counts = (
        select(bucket.label("bucket"), Asset.asset_type, func.count().label("n"))
        .where(*_scope(ctx), *_in_period(ctx, Asset.accelq_modified_at), Asset.accelq_modified_at > Asset.accelq_created_at)
        .group_by(bucket, Asset.asset_type)
        .subquery("counts")
    )
    rows = ctx.db.execute(
        select(
            *_bounds(buckets, granularity, f.period.start, f.period.end),
            types.c.asset_type, func.coalesce(counts.c.n, 0).label("n"),
        )  # fmt: skip
        .select_from(buckets)
        .join(types, true())
        .outerjoin(counts, and_(counts.c.bucket == buckets.c.bucket, counts.c.asset_type == types.c.asset_type))
        .order_by(buckets.c.bucket, types.c.asset_type)
    ).all()
    return _wrap(
        ctx,
        Maintenance(
            granularity=granularity,
            note="Counts assets whose latest modification falls in the bucket; earlier edits are not known.",
            points=_pivot(rows, "n"),
        ),
    )


# --------------------------------------------------------------------------- creators / velocity


class CreatorCell(BaseModel):
    user_id: int | None
    user_name: str | None
    project_id: int
    project_code: str
    project_name: str
    by_type: dict[str, int]
    total: int


@router.get("/by-creator", response_model=Envelope[list[CreatorCell]])
def assets_by_creator(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """Assets created in the range, per creator x project, split by type."""
    rows = ctx.db.execute(
        select(
            Asset.created_by_user_id, User.name, Asset.project_id, Project.project_code,
            Project.name.label("project_name"), *_type_counts(), func.count().label("total"),
        )  # fmt: skip
        .outerjoin(User, User.id == Asset.created_by_user_id)
        .join(Project, Project.id == Asset.project_id)
        .where(*_scope(ctx), *_in_period(ctx, Asset.accelq_created_at))
        .group_by(Asset.created_by_user_id, User.name, Asset.project_id, Project.project_code, Project.name)
        .order_by(func.count().desc(), User.name)
    ).all()
    return _wrap(
        ctx,
        [
            CreatorCell(
                user_id=r.created_by_user_id, user_name=r.name, project_id=r.project_id, project_code=r.project_code,
                project_name=r.project_name,
                by_type={t: r._mapping[t] for t in TYPES}, total=r.total,
            )  # fmt: skip
            for r in rows
        ],
    )


class Sprint(BaseModel):
    bucket_start: datetime = Field(description="Inclusive; clipped to the range start")
    bucket_end: datetime = Field(description="Exclusive")
    partial: bool
    by_type: dict[str, int]
    total: int
    creators: int = Field(description="Distinct people who created at least one asset in the sprint")
    per_person: float | None = Field(description="total / creators")


class Velocity(BaseModel):
    sprint_days: int
    avg_per_sprint: float | None
    avg_per_sprint_by_type: dict[str, float | None]
    avg_per_person_per_sprint: float | None = Field(description="Mean of per_person over full sprints")
    sprints: list[Sprint]


@router.get("/velocity", response_model=Envelope[Velocity])
def asset_velocity(ctx: Ctx = Depends(get_ctx), sprint_days: int = Query(14, ge=1, le=90)) -> dict[str, Any]:
    """Assets created per sprint. Sprints are counted back from the end of the range. The oldest one
    may be cut short and the newest one may still be in progress; both are partial and excluded from
    the averages."""
    f = ctx.f
    width = sprint_days * 86400
    n_sprints = max(1, math.ceil(f.period.length.total_seconds() / width))
    full_sprints = int(f.period.length.total_seconds() // width)
    idx = cast(func.floor(extract("epoch", literal(f.period.end) - Asset.accelq_created_at) / width), Integer)
    counts = (
        select(
            idx.label("idx"), *_type_counts(), func.count().label("total"),
            func.count(func.distinct(Asset.created_by_user_id)).label("creators"),
        )  # fmt: skip
        .where(*_scope(ctx), *_in_period(ctx, Asset.accelq_created_at))
        .group_by(idx)
        .subquery("counts")
    )
    grid = func.generate_series(0, n_sprints - 1).table_valued("idx").render_derived(name="grid")
    newest_in_progress = f.period.end > datetime.now(UTC)
    is_full = and_(grid.c.idx < full_sprints, grid.c.idx >= (1 if newest_in_progress else 0))
    cols = {t: func.coalesce(counts.c[t], 0) for t in TYPES} | {
        "total": func.coalesce(counts.c.total, 0),
        "creators": func.coalesce(counts.c.creators, 0),
    }
    averages = {k: func.avg(c).filter(is_full).over().label(f"avg_{k}") for k, c in cols.items() if k != "creators"}
    rows = ctx.db.execute(
        select(grid.c.idx, *(c.label(k) for k, c in cols.items()), *averages.values())
        .select_from(grid)
        .outerjoin(counts, counts.c.idx == grid.c.idx)
        .order_by(grid.c.idx.desc())
    ).all()
    sprints = []
    for r in rows:
        end = f.period.end - timedelta(seconds=width * r.idx)
        start = end - timedelta(seconds=width)
        sprints.append(
            Sprint(
                bucket_start=max(start, f.period.start), bucket_end=end,
                partial=start < f.period.start or (r.idx == 0 and newest_in_progress),
                by_type={t: r._mapping[t] for t in TYPES}, total=r.total, creators=r.creators,
                per_person=round(r.total / r.creators, 2) if r.creators else None,
            )  # fmt: skip
        )
    first = rows[0]._mapping if rows else {}
    full_per_person = [s.per_person or 0.0 for s in sprints if not s.partial]
    return _wrap(
        ctx,
        Velocity(
            sprint_days=sprint_days,
            avg_per_sprint=num(first.get("avg_total")),
            avg_per_sprint_by_type={t: num(first.get(f"avg_{t}")) for t in TYPES},
            avg_per_person_per_sprint=round(sum(full_per_person) / len(full_per_person), 2) if full_per_person else None,
            sprints=sprints,
        ),
    )


# --------------------------------------------------------------------------- reuse / stale


class ReuseRatio(BaseModel):
    project_id: int | None = Field(description="null = all selected projects")
    project_code: str | None
    reuse_ratio_pct: float | None
    tests_and_scenarios_using_reusables: int
    tests_and_scenarios_known: int
    tests_and_scenarios_unknown: int
    reusable_actions: int
    tests: int
    reusable_actions_per_test: float | None


class ReuseRatios(BaseModel):
    definition: str
    overall: ReuseRatio
    per_project: list[ReuseRatio]


REUSE_DEFINITION = (
    "reuse_ratio_pct = active tests and scenarios that use at least one reusable asset / active tests and "
    "scenarios where that flag is known x 100. Unknown flags are reported separately, not counted as 'no'. "
    "reusable_actions_per_test = active reusable actions / active tests."
)


def _reuse_columns() -> list[Any]:
    ts = Asset.asset_type.in_([AssetType.TEST, AssetType.SCENARIO])
    return [
        func.count().filter(and_(ts, Asset.uses_reusable_assets.is_(True))).label("using"),
        func.count().filter(and_(ts, Asset.uses_reusable_assets.is_not(None))).label("known"),
        func.count().filter(and_(ts, Asset.uses_reusable_assets.is_(None))).label("unknown"),
        func.count().filter(Asset.asset_type == AssetType.REUSABLE_ACTION).label("actions"),
        func.count().filter(Asset.asset_type == AssetType.TEST).label("tests"),
    ]


def _reuse(r: Any, project_id: int | None, code: str | None) -> ReuseRatio:
    return ReuseRatio(
        project_id=project_id, project_code=code, reuse_ratio_pct=rate(r.using, r.known),
        tests_and_scenarios_using_reusables=r.using, tests_and_scenarios_known=r.known,
        tests_and_scenarios_unknown=r.unknown, reusable_actions=r.actions, tests=r.tests,
        reusable_actions_per_test=round(r.actions / r.tests, 2) if r.tests else None,
    )  # fmt: skip


@router.get("/reuse-ratio", response_model=Envelope[ReuseRatios])
def reuse_ratio(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """Point-in-time (active assets now); the date range is ignored.

    reuse_ratio_pct = active tests + scenarios that use at least one reusable asset
                      / active tests + scenarios where that flag is known x 100.
    Unknown flags are reported separately, never counted as "no".
    reusable_actions_per_test = active reusable actions / active tests.
    """
    overall = ctx.db.execute(select(*_reuse_columns()).where(*_scope(ctx))).one()
    per = ctx.db.execute(
        select(Project.id, Project.project_code, *_reuse_columns())
        .join(Project, Project.id == Asset.project_id)
        .where(*_scope(ctx))
        .group_by(Project.id, Project.project_code)
        .order_by(Project.project_code)
    ).all()
    return _wrap(
        ctx,
        ReuseRatios(
            definition=REUSE_DEFINITION,
            overall=_reuse(overall, None, None),
            per_project=[_reuse(r, r.id, r.project_code) for r in per],
        ),
        ignored=DIMENSION_FILTERS + ("range", "from", "to", "compare"),
    )


class StaleAsset(BaseModel):
    id: int
    accelq_asset_id: str
    asset_type: AssetType
    name: str
    project_id: int
    project_code: str
    project_name: str
    created_by: str | None
    last_executed_at: datetime | None
    days_since_executed: int | None


class StaleAssets(BaseModel):
    days: int
    cutoff: datetime
    stale_by_type: dict[str, int]
    never_executed_by_type: dict[str, int]
    total_stale: int
    page: int
    page_size: int
    sort: str
    items: list[StaleAsset]


StaleSort = Literal[
    "last_executed", "-last_executed", "name", "-name", "type", "-type", "project", "-project",
    "created_by", "-created_by",
]


def _stale_order(sort: str) -> list[Any]:
    desc = sort.startswith("-")
    key = sort.lstrip("-")
    if key == "last_executed":  # never executed counts as the oldest
        col = Asset.last_executed_at
        return [col.desc().nulls_last() if desc else col.asc().nulls_first()]
    col = {"name": Asset.name, "type": cast(Asset.asset_type, String), "project": Project.name, "created_by": User.name}[key]
    return [col.desc().nulls_last() if desc else col.asc().nulls_last()]


@router.get("/stale", response_model=Envelope[StaleAssets])
def stale_assets(
    ctx: Ctx = Depends(get_ctx),
    days: int | None = Query(None, ge=1, le=3650, description="Defaults to app_settings.stale_asset_days"),
    limit: int = Query(50, ge=1, le=500, description="Page size"),
    page: int = Query(1, ge=1),
    sort: StaleSort = Query(
        "last_executed", description="last_executed = never executed first, then oldest (= most days since)"
    ),
) -> dict[str, Any]:
    """Active assets not executed in `days` days, or never executed. Point-in-time; the date range
    is ignored. Paginated; total_stale counts every stale asset."""
    days = _stale_days(ctx, days)
    now = datetime.now(UTC)
    stale = _stale_condition(days)
    counts = ctx.db.execute(
        select(*_type_counts(stale), *(c.label(f"never_{c.name}") for c in _type_counts(Asset.last_executed_at.is_(None))))
        .where(*_scope(ctx))
    ).one()._mapping
    rows = ctx.db.execute(
        select(
            Asset.id, Asset.accelq_asset_id, Asset.asset_type, Asset.name, Asset.project_id, Project.project_code,
            Project.name.label("project_name"), User.name.label("creator"), Asset.last_executed_at,
        )  # fmt: skip
        .join(Project, Project.id == Asset.project_id)
        .outerjoin(User, User.id == Asset.created_by_user_id)
        .where(*_scope(ctx), stale)
        .order_by(*_stale_order(sort), Asset.id)
        .limit(limit)
        .offset((page - 1) * limit)
    ).all()
    stale_by_type = {t: counts[t] for t in TYPES}
    return _wrap(
        ctx,
        StaleAssets(
            days=days,
            cutoff=now - timedelta(days=days),
            stale_by_type=stale_by_type,
            never_executed_by_type={t: counts[f"never_{t}"] for t in TYPES},
            total_stale=sum(stale_by_type.values()),
            page=page,
            page_size=limit,
            sort=sort,
            items=[
                StaleAsset(
                    id=r.id, accelq_asset_id=r.accelq_asset_id, asset_type=r.asset_type, name=r.name,
                    project_id=r.project_id, project_code=r.project_code, project_name=r.project_name, created_by=r.creator,
                    last_executed_at=r.last_executed_at,
                    days_since_executed=(now - r.last_executed_at).days if r.last_executed_at else None,
                )  # fmt: skip
                for r in rows
            ],
        ),
        ignored=DIMENSION_FILTERS + ("range", "from", "to", "compare"),
    )
