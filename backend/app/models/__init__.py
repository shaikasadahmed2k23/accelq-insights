"""Importing this package registers every model on Base.metadata (needed by Alembic)."""

from app.models.activity import ActivityType, Asset, AssetType, User, UserActivityEvent
from app.models.core import Job, Project, Tenant, TestType
from app.models.execution import Run, RunStatus, TestCase, TestResult, TestResultStatus
from app.models.system import AppSettings, RateLimitCounter, SavedView, SyncEntity, SyncRun, SyncStatus

__all__ = [
    "ActivityType",
    "AppSettings",
    "Asset",
    "AssetType",
    "Job",
    "Project",
    "RateLimitCounter",
    "Run",
    "RunStatus",
    "SavedView",
    "SyncEntity",
    "SyncRun",
    "SyncStatus",
    "Tenant",
    "TestCase",
    "TestResult",
    "TestResultStatus",
    "TestType",
    "User",
    "UserActivityEvent",
]
