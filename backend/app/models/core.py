from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, IdTimestampMixin, str_enum

if TYPE_CHECKING:
    from app.models.execution import Run
    from app.models.system import AppSettings


class TestType(enum.StrEnum):
    REGRESSION = "regression"
    SMOKE = "smoke"
    SANITY = "sanity"


class Tenant(IdTimestampMixin, Base):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200))
    accelq_base_url: Mapped[str] = mapped_column(String(500))
    accelq_api_key_encrypted: Mapped[str] = mapped_column(Text)
    accelq_user_id: Mapped[str | None] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), server_default="UTC")
    is_active: Mapped[bool] = mapped_column(server_default=true())
    # Demo tenants hold seed data only: the collector never syncs them, and only they may be
    # pruned by the seed script.
    is_demo: Mapped[bool] = mapped_column(server_default=false())

    projects: Mapped[list[Project]] = relationship(back_populates="tenant")
    settings: Mapped[AppSettings | None] = relationship(back_populates="tenant")


class Project(IdTimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("tenant_id", "project_code"),)

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(300))

    tenant: Mapped[Tenant] = relationship(back_populates="projects")
    jobs: Mapped[list[Job]] = relationship(back_populates="project")


class Job(IdTimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("tenant_id", "accelq_job_id"),)

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    accelq_job_id: Mapped[str] = mapped_column(String(100))
    job_name: Mapped[str] = mapped_column(String(300))
    test_suite_name: Mapped[str | None] = mapped_column(String(300))
    test_type: Mapped[TestType | None] = mapped_column(str_enum(TestType, "test_type"))
    # Nominated by the client; never inferred from names or test_type.
    is_regression: Mapped[bool] = mapped_column(server_default=false())

    project: Mapped[Project] = relationship(back_populates="jobs")
    runs: Mapped[list[Run]] = relationship(back_populates="job")
