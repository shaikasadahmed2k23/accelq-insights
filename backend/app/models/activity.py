"""Users & assets. The ACCELQ data source for these is still being validated, so most
descriptive columns are nullable."""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, IdTimestampMixin, str_enum


class ActivityType(enum.StrEnum):
    CREATE = "create"
    EDIT = "edit"
    EXECUTE = "execute"
    LOGIN = "login"


class AssetType(enum.StrEnum):
    TEST = "test"
    REUSABLE_ACTION = "reusable_action"
    SCENARIO = "scenario"
    TEST_DATA = "test_data"


class User(IdTimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "accelq_user_id"),)

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    accelq_user_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str | None] = mapped_column(String(300))
    email: Mapped[str | None] = mapped_column(String(320))
    role: Mapped[str | None] = mapped_column(String(100))
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    activity_events: Mapped[list[UserActivityEvent]] = relationship(back_populates="user")


class UserActivityEvent(IdTimestampMixin, Base):
    __tablename__ = "user_activity_events"
    __table_args__ = (
        # Natural key so re-collecting (or re-seeding) the same event is idempotent. NULLS NOT
        # DISTINCT so events without an entity (e.g. login) still dedupe.
        UniqueConstraint(
            "user_id",
            "occurred_at",
            "activity_type",
            "entity_type",
            "entity_id",
            name="uq_user_activity_events_natural_key",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_user_activity_events_user_id_occurred_at", "user_id", "occurred_at"),
        Index("ix_user_activity_events_project_id_occurred_at", "project_id", "occurred_at"),
        # Tenant-wide time-window scans (DAU/WAU/MAU, leaderboard) without touching the heap.
        Index(
            "ix_user_activity_events_tenant_id_occurred_at",
            "tenant_id",
            "occurred_at",
            postgresql_include=["user_id", "project_id", "activity_type"],
        ),
    )

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    activity_type: Mapped[ActivityType] = mapped_column(str_enum(ActivityType, "activity_type"))
    entity_type: Mapped[str | None] = mapped_column(String(100))
    entity_id: Mapped[str | None] = mapped_column(String(200))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="activity_events")


class Asset(IdTimestampMixin, Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("tenant_id", "accelq_asset_id", "asset_type"),)

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    accelq_asset_id: Mapped[str] = mapped_column(String(200))
    asset_type: Mapped[AssetType] = mapped_column(str_enum(AssetType, "asset_type"))
    name: Mapped[str] = mapped_column(String(500))
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    accelq_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accelq_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uses_reusable_assets: Mapped[bool | None]
    is_deleted: Mapped[bool] = mapped_column(server_default=false())

    created_by: Mapped[User | None] = relationship()
