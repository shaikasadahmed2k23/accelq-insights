from __future__ import annotations

import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, IdTimestampMixin, str_enum

if TYPE_CHECKING:
    from app.models.core import Tenant


class SyncEntity(enum.StrEnum):
    RUNS = "runs"
    TEST_RESULTS = "test_results"
    USERS = "users"
    ASSETS = "assets"


class SyncStatus(enum.StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class SyncRun(IdTimestampMixin, Base):
    __tablename__ = "sync_runs"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    entity: Mapped[SyncEntity] = mapped_column(str_enum(SyncEntity, "sync_entity"))
    status: Mapped[SyncStatus] = mapped_column(str_enum(SyncStatus, "sync_status"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    records_upserted: Mapped[int] = mapped_column(server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    # Last timestamp or job ID seen, for incremental sync.
    cursor_value: Mapped[str | None] = mapped_column(Text)


Index(
    "ix_sync_runs_tenant_id_entity_started_at",
    SyncRun.tenant_id,
    SyncRun.entity,
    SyncRun.started_at.desc(),
)


class SavedView(IdTimestampMixin, Base):
    __tablename__ = "saved_views"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_by: Mapped[str | None] = mapped_column(Text)


class AppSettings(IdTimestampMixin, Base):
    __tablename__ = "app_settings"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), unique=True)
    stale_asset_days: Mapped[int] = mapped_column(server_default="30")
    flaky_min_runs: Mapped[int] = mapped_column(server_default="5")
    flaky_threshold_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="10")
    flaky_last_n_runs: Mapped[int] = mapped_column(server_default="20")
    sync_interval_minutes: Mapped[int] = mapped_column(server_default="60")
    # Runs where more than this % of tests failed are treated as environment outages and left out
    # of flakiness (they still count everywhere else).
    outage_fail_threshold_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="50")
    # runConfig parameter that holds the build version (e.g. "buildVersion"); NULL = not tracked.
    build_version_param_key: Mapped[str | None] = mapped_column(String(200))

    tenant: Mapped[Tenant] = relationship(back_populates="settings")


class RateLimitCounter(Base):
    """Fixed-window counters for request rate limits (login). Kept in Postgres so every gunicorn
    worker and every instance shares them; see app.ratelimit."""

    __tablename__ = "rate_limit_counters"

    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    count: Mapped[int] = mapped_column(nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
