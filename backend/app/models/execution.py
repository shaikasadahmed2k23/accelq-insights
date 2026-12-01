from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, IdTimestampMixin, str_enum

if TYPE_CHECKING:
    from app.models.core import Job, Project


class RunStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ABORTED = "aborted"


class TestResultStatus(enum.StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_RUN = "not_run"
    SKIPPED = "skipped"


_EMPTY_JSONB = text("'{}'::jsonb")


class Run(IdTimestampMixin, Base):
    """One ACCELQ execution. Append/upsert only; history is never deleted."""

    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "accelq_run_id"),
        Index("ix_runs_project_id_started_at", "project_id", "started_at"),
        Index("ix_runs_job_id_started_at", "job_id", "started_at"),
        Index("ix_runs_tenant_id_started_at", "tenant_id", "started_at"),
        Index("ix_runs_environment", "environment"),
        Index("ix_runs_browser", "browser"),
    )

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    accelq_run_id: Mapped[str] = mapped_column(String(100))
    scenario_name: Mapped[str] = mapped_column(String(500))
    purpose: Mapped[str | None] = mapped_column(String(500))
    run_config: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    environment: Mapped[str] = mapped_column(String(100))
    browser: Mapped[str] = mapped_column(String(100))
    os: Mapped[str] = mapped_column(String(100))
    device: Mapped[str | None] = mapped_column(String(100))
    build_version: Mapped[str | None] = mapped_column(String(100))
    trigger_source: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[RunStatus] = mapped_column(str_enum(RunStatus, "run_status"))
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None]
    queue_seconds: Mapped[int | None]
    pass_count: Mapped[int] = mapped_column(server_default="0")
    fail_count: Mapped[int] = mapped_column(server_default="0")
    not_run_count: Mapped[int] = mapped_column(server_default="0")
    skipped_count: Mapped[int] = mapped_column(server_default="0")
    total_test_count: Mapped[int] = mapped_column(server_default="0")
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSONB)

    project: Mapped[Project] = relationship()
    job: Mapped[Job | None] = relationship(back_populates="runs")
    test_results: Mapped[list[TestResult]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True
    )


class TestCase(IdTimestampMixin, Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("tenant_id", "accelq_test_id"),)

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    accelq_test_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))

    results: Mapped[list[TestResult]] = relationship(back_populates="test_case")


class TestResult(IdTimestampMixin, Base):
    __tablename__ = "test_results"
    __table_args__ = (
        UniqueConstraint("run_id", "test_case_id", "retry_attempt"),
        Index("ix_test_results_test_case_id_run_id", "test_case_id", "run_id"),
        Index("ix_test_results_status", "status"),
        # Covering index for "final attempt per (run, test)" anti-joins and per-test aggregates:
        # lets them run index-only instead of reading heap rows that carry `raw` JSONB.
        Index(
            "ix_test_results_final_attempt",
            "run_id",
            "test_case_id",
            "retry_attempt",
            postgresql_include=["status", "failure_category", "duration_seconds"],
        ),
    )

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"))
    status: Mapped[TestResultStatus] = mapped_column(str_enum(TestResultStatus, "test_result_status"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None]
    retry_attempt: Mapped[int] = mapped_column(server_default="0")
    failure_message: Mapped[str | None] = mapped_column(Text)
    failure_category: Mapped[str | None] = mapped_column(String(64))
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=_EMPTY_JSONB)

    run: Mapped[Run] = relationship(back_populates="test_results")
    test_case: Mapped[TestCase] = relationship(back_populates="results")
