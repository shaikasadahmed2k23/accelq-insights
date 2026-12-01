"""User activity (Group 3: data_source="unconfirmed" for real tenants until ACCELQ confirms the
endpoint). Filters: tenant, project, date range on occurred_at. Run dimension filters
(job/environment/browser/os) do not apply to activity and are reported as ignored.

"Runs triggered" by a user = their `execute` activity events (runs carry no user id).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import Date, Integer, and_, cast, func, literal_column, select
from sqlalchemy.sql.elements import ColumnElement

from app.api.common import Ctx, Envelope, get_ctx, is_partial, rate
from app.api.filters import DIMENSION_FILTERS
from app.models import ActivityType, Asset, AssetType, Job, Project, User, UserActivityEvent

router = APIRouter(prefix="/users", tags=["users"])
E = UserActivityEvent


def _event_scope(ctx: Ctx, *, dates: bool = True, pad_days: int = 0) -> list[ColumnElement[bool]]:
    f = ctx.f
    conds: list[ColumnElement[bool]] = [E.tenant_id == ctx.tenant.id]
    if f.project_ids:
        conds.append(E.project_id.in_(f.project_ids))
    if dates:
        conds += [E.occurred_at >= f.period.start - timedelta(days=pad_days), E.occurred_at < f.period.end]
    return conds


def _wrap(ctx: Ctx, data: Any, ignored: tuple[str, ...] = DIMENSION_FILTERS) -> dict[str, Any]:
    return ctx.wrap(data, group3=True, ignored=ignored)


class UsersSummary(BaseModel):
    as_of: date = Field(
        description="Last complete day in the range (today is left out until it is over); DAU/WAU/MAU windows end with it"
    )
    total_users: int = Field(description="Every user in the tenant (licences)")
    dau: int
    wau: int
    mau: int = Field(description="Active in the 30 days ending as_of (the licence-utilisation numerator)")
    licence_utilisation_pct: float | None = Field(description="mau / total_users x 100")
    dormant_days: int
    dormant_users: int = Field(description="Same list as /users/dormant?days=dormant_days")


@router.get("/summary", response_model=Envelope[UsersSummary])
def users_summary(ctx: Ctx = Depends(get_ctx), dormant_days: int = Query(30, ge=1, le=3650)) -> dict[str, Any]:
    """KPI row. The windows match the /users/active point for as_of exactly."""
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    end = min(ctx.f.period.end, today)
    scope = _event_scope(ctx, dates=False)
    window = lambda days: func.count(func.distinct(E.user_id)).filter(E.occurred_at >= end - timedelta(days=days))  # noqa: E731
    row = ctx.db.execute(
        select(window(1).label("dau"), window(7).label("wau"), window(30).label("mau")).where(
            *scope, E.occurred_at >= end - timedelta(days=30), E.occurred_at < end
        )
    ).one()
    total = ctx.db.scalar(select(func.count()).select_from(User).where(User.tenant_id == ctx.tenant.id)) or 0
    dormant = len(_dormant_rows(ctx, dormant_days)[1])
    return _wrap(
        ctx,
        UsersSummary(
            as_of=(end - timedelta(days=1)).date(), total_users=total, dau=row.dau, wau=row.wau, mau=row.mau,
            licence_utilisation_pct=rate(row.mau, total), dormant_days=dormant_days, dormant_users=dormant,
        ),  # fmt: skip
    )


class ActivePoint(BaseModel):
    day: date
    bucket_start: datetime = Field(description="Inclusive (UTC midnight)")
    bucket_end: datetime = Field(description="Exclusive; WAU/MAU windows end here too")
    dau: int
    wau: int
    mau: int
    partial: bool = Field(description="The day is still in progress")


@router.get("/active", response_model=Envelope[list[ActivePoint]])
def active_users(ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """Per day: distinct users active that day (DAU), in the trailing 7 days (WAU), 30 days (MAU).
    Today is partial=true: its counts are still growing."""
    f = ctx.f
    now = datetime.now(UTC)
    days = (
        func.generate_series(f.period.start, f.period.end - timedelta(days=1), literal_column("interval '1 day'"))
        .table_valued("day")
        .render_derived(name="days")
    )
    # Collapse events to distinct (user, UTC day) first: the rolling-window join then works on
    # user-days instead of raw events.
    active_day = func.date_trunc("day", E.occurred_at, "UTC")
    ev = (
        select(E.user_id, active_day.label("active_day"))
        .where(*_event_scope(ctx, pad_days=29))
        .group_by(E.user_id, active_day)
        .subquery("user_days")
    )
    rows = ctx.db.execute(
        select(
            cast(days.c.day, Date).label("day"),
            days.c.day.label("bucket_start"),
            (days.c.day + literal_column("interval '1 day'")).label("bucket_end"),
            func.count(func.distinct(ev.c.user_id)).filter(ev.c.active_day == days.c.day).label("dau"),
            func.count(func.distinct(ev.c.user_id))
            .filter(ev.c.active_day >= days.c.day - literal_column("interval '6 days'"))
            .label("wau"),
            func.count(func.distinct(ev.c.user_id)).label("mau"),
        )
        .select_from(days)
        .outerjoin(
            ev,
            and_(ev.c.active_day >= days.c.day - literal_column("interval '29 days'"), ev.c.active_day <= days.c.day),
        )
        .group_by(days.c.day)
        .order_by(days.c.day)
    ).all()
    return _wrap(
        ctx,
        [
            ActivePoint(
                day=r.day, bucket_start=r.bucket_start, bucket_end=r.bucket_end, dau=r.dau, wau=r.wau, mau=r.mau,
                partial=is_partial(r.bucket_start, r.bucket_end, r.bucket_end, now),
            )  # fmt: skip
            for r in rows
        ],
    )


class HeatmapCell(BaseModel):
    user_id: int
    project_id: int
    count: int


class NamedUser(BaseModel):
    id: int
    name: str | None


class NamedProject(BaseModel):
    id: int
    code: str
    name: str


class Heatmap(BaseModel):
    activity_types: list[ActivityType]
    total_events: int = Field(description="Matching events with a project, counted directly (equals the sum of cells)")
    users: list[NamedUser]
    projects: list[NamedProject]
    cells: list[HeatmapCell]


@router.get("/heatmap", response_model=Envelope[Heatmap])
def heatmap(ctx: Ctx = Depends(get_ctx), activity_type: list[ActivityType] = Query([])) -> dict[str, Any]:
    """User x project activity counts. Events without a project (logins) are not included."""
    conds = _event_scope(ctx) + [E.project_id.is_not(None)]
    if activity_type:
        conds.append(E.activity_type.in_(activity_type))
    cells = ctx.db.execute(
        select(E.user_id, E.project_id, func.count().label("n")).where(*conds).group_by(E.user_id, E.project_id)
    ).all()
    total = ctx.db.scalar(select(func.count()).where(*conds)) or 0
    user_ids = sorted({c.user_id for c in cells})
    project_ids = sorted({c.project_id for c in cells})
    users = ctx.db.execute(select(User.id, User.name).where(User.id.in_(user_ids)).order_by(User.name)).all()
    projects = ctx.db.execute(
        select(Project.id, Project.project_code, Project.name).where(Project.id.in_(project_ids)).order_by(Project.name)
    ).all()
    return _wrap(
        ctx,
        Heatmap(
            activity_types=activity_type or list(ActivityType),
            total_events=total,
            users=[NamedUser(id=u.id, name=u.name) for u in users],
            projects=[NamedProject(id=p.id, code=p.project_code, name=p.name) for p in projects],
            cells=[HeatmapCell(user_id=c.user_id, project_id=c.project_id, count=c.n) for c in cells],
        ),
    )


class LeaderboardEntry(BaseModel):
    user_id: int
    name: str | None
    role: str | None
    total_events: int
    creates: int
    edits: int
    executes: int
    logins: int
    tests_created: int = Field(description="create events on test assets")
    tests_edited: int = Field(description="edit events on test assets")
    jobs_triggered: int = Field(description="Distinct jobs the user executed")
    active_days: int
    assets_created: int
    last_active_at: datetime | None


@router.get("/leaderboard", response_model=Envelope[list[LeaderboardEntry]])
def leaderboard(
    ctx: Ctx = Depends(get_ctx),
    sort_by: Literal["total_events", "creates", "edits", "executes", "assets_created", "active_days"] = "total_events",
    limit: int = Query(20, ge=1, le=200),
) -> dict[str, Any]:
    f = ctx.f
    ev = (
        select(
            E.user_id,
            func.count().label("total_events"),
            *(func.count().filter(E.activity_type == t).label(n) for t, n in (
                (ActivityType.CREATE, "creates"), (ActivityType.EDIT, "edits"),
                (ActivityType.EXECUTE, "executes"), (ActivityType.LOGIN, "logins"),
            )),  # fmt: skip
            func.count().filter(E.activity_type == ActivityType.CREATE, E.entity_type == AssetType.TEST.value).label("tests_created"),
            func.count().filter(E.activity_type == ActivityType.EDIT, E.entity_type == AssetType.TEST.value).label("tests_edited"),
            func.count(func.distinct(E.entity_id)).filter(E.activity_type == ActivityType.EXECUTE).label("jobs_triggered"),
            func.count(func.distinct(cast(func.timezone("UTC", E.occurred_at), Date))).label("active_days"),
            func.max(E.occurred_at).label("last_active_at"),
        )
        .where(*_event_scope(ctx))
        .group_by(E.user_id)
        .subquery("ev")
    )
    asset_conds = [
        Asset.tenant_id == ctx.tenant.id,
        Asset.accelq_created_at >= f.period.start,
        Asset.accelq_created_at < f.period.end,
    ]
    if f.project_ids:
        asset_conds.append(Asset.project_id.in_(f.project_ids))
    created = (
        select(Asset.created_by_user_id.label("user_id"), func.count().label("assets_created"))
        .where(*asset_conds)
        .group_by(Asset.created_by_user_id)
        .subquery("created")
    )
    cols = {
        "total_events": func.coalesce(ev.c.total_events, 0), "creates": func.coalesce(ev.c.creates, 0),
        "edits": func.coalesce(ev.c.edits, 0), "executes": func.coalesce(ev.c.executes, 0),
        "logins": func.coalesce(ev.c.logins, 0), "active_days": func.coalesce(ev.c.active_days, 0),
        "tests_created": func.coalesce(ev.c.tests_created, 0), "tests_edited": func.coalesce(ev.c.tests_edited, 0),
        "jobs_triggered": func.coalesce(ev.c.jobs_triggered, 0),
        "assets_created": func.coalesce(created.c.assets_created, 0),
    }  # fmt: skip
    rows = ctx.db.execute(
        select(User.id, User.name, User.role, ev.c.last_active_at, *(c.label(k) for k, c in cols.items()))
        .outerjoin(ev, ev.c.user_id == User.id)
        .outerjoin(created, created.c.user_id == User.id)
        .where(User.tenant_id == ctx.tenant.id)
        .order_by(cols[sort_by].desc(), User.name)
        .limit(limit)
    ).all()
    return _wrap(
        ctx,
        [
            LeaderboardEntry(user_id=r.id, name=r.name, role=r.role, last_active_at=r.last_active_at, **{k: r._mapping[k] for k in cols})
            for r in rows
        ],
    )


class DormantUser(BaseModel):
    user_id: int
    name: str | None
    email: str | None
    role: str | None
    last_active_at: datetime | None
    days_inactive: int | None
    never_active: bool


class DormantUsers(BaseModel):
    days: int
    cutoff: datetime
    users: list[DormantUser]


def _dormant_rows(ctx: Ctx, days: int) -> tuple[datetime, list[DormantUser]]:
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=days)
    last_event = (
        select(E.user_id, func.max(E.occurred_at).label("last_event"))
        .where(*_event_scope(ctx, dates=False))
        .group_by(E.user_id)
        .subquery("last_event")
    )
    last = func.coalesce(last_event.c.last_event, User.last_active_at) if not ctx.f.project_ids else last_event.c.last_event
    rows = ctx.db.execute(
        select(User.id, User.name, User.email, User.role, last.label("last_active_at"))
        .outerjoin(last_event, last_event.c.user_id == User.id)
        .where(User.tenant_id == ctx.tenant.id, (last.is_(None)) | (last < cutoff))
        .order_by(last.asc().nulls_first(), User.name)
    ).all()
    return cutoff, [
        DormantUser(
            user_id=r.id, name=r.name, email=r.email, role=r.role, last_active_at=r.last_active_at,
            days_inactive=(now - r.last_active_at).days if r.last_active_at else None,
            never_active=r.last_active_at is None,
        )  # fmt: skip
        for r in rows
    ]


@router.get("/dormant", response_model=Envelope[DormantUsers])
def dormant_users(
    ctx: Ctx = Depends(get_ctx),
    days: int = Query(30, ge=1, le=3650),
    never_active_only: bool = Query(False, description="Only users with no recorded activity at all"),
) -> dict[str, Any]:
    """Users with no activity in the last `days` days, including users never seen active. Uses all
    history (the date range is ignored); the project filter narrows which activity counts."""
    cutoff, users = _dormant_rows(ctx, days)
    if never_active_only:
        users = [u for u in users if u.never_active]
    return _wrap(ctx, DormantUsers(days=days, cutoff=cutoff, users=users), ignored=DIMENSION_FILTERS + ("range", "from", "to", "compare"))


class UserProjectActivity(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    events: int
    creates: int
    edits: int
    executes: int


class RecentExecution(BaseModel):
    occurred_at: datetime
    project_id: int | None
    entity_type: str | None
    entity_id: str | None
    job_id: int | None = Field(description="Internal job id when entity_type is 'job' and the job is known")
    job_name: str | None


class UserDetail(BaseModel):
    user_id: int
    accelq_user_id: str
    name: str | None
    email: str | None
    role: str | None
    last_active_at: datetime | None
    projects: list[UserProjectActivity]
    assets_created_by_type: dict[str, int]
    assets_created_total: int
    runs_triggered: int
    recent_runs_triggered: list[RecentExecution]


class UserActivityPoint(BaseModel):
    bucket_start: datetime
    bucket_end: datetime
    partial: bool = Field(description="Bucket still in progress or cut short by the range end")
    by_type: dict[str, int] = Field(description="Events per activity type (create, edit, execute, login)")
    total: int


class UserActivitySeries(BaseModel):
    granularity: Literal["day", "week"]
    points: list[UserActivityPoint]


@router.get("/{user_id}/activity", response_model=Envelope[UserActivitySeries])
def user_activity(
    user_id: int, ctx: Ctx = Depends(get_ctx), granularity: Literal["day", "week"] = "day"
) -> dict[str, Any]:
    """One user's events per bucket, split by activity type. Buckets are fixed 1- or 7-day windows
    anchored at the range start (like /executions/timeseries), every bucket present."""
    user = ctx.db.get(User, user_id)
    if user is None or user.tenant_id != ctx.tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"User {user_id} not found")
    f = ctx.f
    width = timedelta(days=1 if granularity == "day" else 7)
    idx = cast(func.floor(func.extract("epoch", E.occurred_at - f.period.start) / width.total_seconds()), Integer)
    rows = ctx.db.execute(
        select(idx.label("idx"), E.activity_type, func.count().label("n"))
        .where(*_event_scope(ctx), E.user_id == user_id)
        .group_by(idx, E.activity_type)
    ).all()
    n_buckets = max(1, -(-int((f.period.end - f.period.start).total_seconds()) // int(width.total_seconds())))
    now = datetime.now(UTC)
    points = []
    for i in range(n_buckets):
        start = f.period.start + width * i
        end = min(start + width, f.period.end)
        points.append(
            UserActivityPoint(
                bucket_start=start, bucket_end=end, partial=is_partial(start, start + width, end, now),
                by_type={t.value: 0 for t in ActivityType}, total=0,
            )  # fmt: skip
        )
    for r in rows:
        point = points[r.idx]
        point.by_type[r.activity_type.value] = r.n
        point.total += r.n
    return _wrap(ctx, UserActivitySeries(granularity=granularity, points=points))


@router.get("/{user_id}", response_model=Envelope[UserDetail])
def user_detail(user_id: int, ctx: Ctx = Depends(get_ctx)) -> dict[str, Any]:
    """Activity per project and runs triggered (execute events) within the date range; assets
    created over all time."""
    user = ctx.db.get(User, user_id)
    if user is None or user.tenant_id != ctx.tenant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"User {user_id} not found")
    scope = _event_scope(ctx) + [E.user_id == user_id]
    projects = ctx.db.execute(
        select(
            Project.id, Project.project_code, Project.name, func.count().label("events"),
            func.count().filter(E.activity_type == ActivityType.CREATE).label("creates"),
            func.count().filter(E.activity_type == ActivityType.EDIT).label("edits"),
            func.count().filter(E.activity_type == ActivityType.EXECUTE).label("executes"),
        )  # fmt: skip
        .join(Project, Project.id == E.project_id)
        .where(*scope)
        .group_by(Project.id, Project.project_code, Project.name)
        .order_by(func.count().desc())
    ).all()
    asset_q = select(Asset.asset_type, func.count()).where(
        Asset.tenant_id == ctx.tenant.id, Asset.created_by_user_id == user_id
    )
    if ctx.f.project_ids:
        asset_q = asset_q.where(Asset.project_id.in_(ctx.f.project_ids))
    by_type = {t.value: 0 for t in AssetType} | {t.value: n for t, n in ctx.db.execute(asset_q.group_by(Asset.asset_type)).all()}
    executes = scope + [E.activity_type == ActivityType.EXECUTE]
    runs_triggered = ctx.db.scalar(select(func.count()).where(*executes)) or 0
    recent = ctx.db.execute(
        select(E.occurred_at, E.project_id, E.entity_type, E.entity_id, Job.id.label("job_id"), Job.job_name)
        .outerjoin(Job, and_(Job.tenant_id == ctx.tenant.id, E.entity_type == "job", Job.accelq_job_id == E.entity_id))
        .where(*executes)
        .order_by(E.occurred_at.desc())
        .limit(20)
    ).all()
    return _wrap(
        ctx,
        UserDetail(
            user_id=user.id, accelq_user_id=user.accelq_user_id, name=user.name, email=user.email, role=user.role,
            last_active_at=user.last_active_at,
            projects=[
                UserProjectActivity(
                    project_id=p.id, project_code=p.project_code, project_name=p.name, events=p.events,
                    creates=p.creates, edits=p.edits, executes=p.executes,
                )
                for p in projects
            ],
            assets_created_by_type=by_type,
            assets_created_total=sum(by_type.values()),
            runs_triggered=runs_triggered,
            recent_runs_triggered=[
                RecentExecution(
                    occurred_at=r.occurred_at, project_id=r.project_id, entity_type=r.entity_type, entity_id=r.entity_id,
                    job_id=r.job_id, job_name=r.job_name,
                )
                for r in recent
            ],
        ),  # fmt: skip
    )
