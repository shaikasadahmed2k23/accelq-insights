from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.collector.mapper import CANONICAL, UNKNOWN, canonical, map_run
from app.models import RunStatus

FULL = {
    "jobPid": 123456,
    "purpose": "Nightly regression",
    "projectCode": "PAY",
    "testSuiteName": "PAY Nightly Regression Suite",
    "scnName": "Checkout E2E",
    "status": "COMPLETED",
    "testcaseCount": 10,
    "pass": 8,
    "fail": 1,
    "notRun": 1,
    "startTimestamp": 1764496800000,  # 2025-11-30T10:00:00Z
    "endTimestamp": 1764497400000,
    "hostConfig": {"os": "Windows 11", "browser": "chrome", "name": "agent-1", "onPremiseHost": False},
    "runConfig": {"environment": "staging", "buildVersion": "2026.11.7", "triggeredBy": "ci"},
}


def test_full_record_maps_every_field() -> None:
    run = map_run(FULL, build_version_key="buildVersion")
    assert run.accelq_run_id == "123456"
    assert (run.os, run.browser, run.environment, run.trigger_source) == ("Windows 11", "Chrome", "staging", "ci")
    assert run.build_version == "2026.11.7"
    assert run.status == RunStatus.FAILED  # COMPLETED with failures
    assert run.started_at == datetime(2025, 11, 30, 10, tzinfo=UTC)
    assert run.duration_seconds == 600
    assert (run.pass_count, run.fail_count, run.not_run_count, run.total_test_count) == (8, 1, 1, 10)
    assert run.raw is FULL


def test_missing_host_config_and_run_config_do_not_crash() -> None:
    record = {k: v for k, v in FULL.items() if k not in ("hostConfig", "runConfig")}
    run = map_run(record, build_version_key="buildVersion")
    assert run.os is None and run.browser is None and run.environment is None
    assert run.run_config is None and run.build_version is None
    row = run.to_row()
    assert (row["os"], row["browser"], row["environment"]) == (UNKNOWN, UNKNOWN, UNKNOWN)
    assert row["raw"] == record


def test_garbage_values_become_none() -> None:
    record = {
        "jobPid": {"nested": True},
        "hostConfig": "not-a-dict",
        "runConfig": 42,
        "pass": "many",
        "fail": None,
        "startTimestamp": "yesterday",
        "endTimestamp": True,
    }
    run = map_run(record)
    assert run.accelq_run_id is None
    assert run.os is None and run.run_config is None
    assert run.pass_count is None and run.started_at is None and run.ended_at is None
    assert run.status == RunStatus.RUNNING  # no status, no end time
    assert map_run({}).to_row()["total_test_count"] == 0


def test_build_version_only_from_configured_run_config_key() -> None:
    assert map_run(FULL).build_version is None  # no key configured
    assert map_run(FULL, build_version_key="missingKey").build_version is None
    as_list = dict(FULL, runConfig=[{"name": "BUILD", "value": "b-99"}, {"name": "environment", "value": "qa"}])
    run = map_run(as_list, build_version_key="BUILD")
    assert run.build_version == "b-99" and run.environment == "qa"


def test_status_and_timestamp_variants() -> None:
    assert map_run(dict(FULL, status="IN_PROGRESS", endTimestamp=None)).status == RunStatus.RUNNING
    assert map_run(dict(FULL, status="Aborted")).status == RunStatus.ABORTED
    assert map_run(dict(FULL, status="COMPLETED", fail=0)).status == RunStatus.PASSED
    naive_local = map_run(dict(FULL, startTimestamp="2026-11-30T15:30:00"), tz=ZoneInfo("Asia/Kolkata"))
    assert naive_local.started_at == datetime(2026, 11, 30, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        ("browser", "chrome", "Chrome"),
        ("browser", "Chrome", "Chrome"),
        ("browser", "  GoogleChrome ", "Chrome"),
        ("browser", "chrome mobile", "Chrome Mobile"),
        ("browser", "Chrome_Mobile", "Chrome Mobile"),
        ("browser", "msedge", "Edge"),
        ("browser", "MicrosoftEdge", "Edge"),
        ("browser", "edge", "Edge"),
        ("browser", "firefox", "Firefox"),
        ("browser", "mobile safari", "Safari Mobile"),
        ("browser", "api", "API"),
        ("browser", "Opera", "Opera"),  # unknown: kept as sent
        ("os", "win", "Windows 10"),
        ("os", "windows 10", "Windows 10"),
        ("os", "WINDOWS_11", "Windows 11"),
        ("os", "macos 14", "macOS 14"),
        ("os", "Mac OS X", "macOS"),
        ("os", "ubuntu 22.04", "Ubuntu 22.04"),
        ("os", "ios 17", "iOS 17"),
        ("os", "Android 14", "Android 14"),
        ("os", "Windows Server", "Windows Server"),  # family + non-version suffix: kept as sent
        ("os", "   ", None),
        ("os", None, None),
    ],
)
def test_canonical_browser_and_os_names(kind: str, raw: str | None, expected: str | None) -> None:
    assert canonical(kind, raw) == expected


def test_canonical_map_is_idempotent() -> None:
    """Canonical values map to themselves, so re-normalising stored rows is a no-op."""
    for kind, table in CANONICAL.items():
        for value in table.values():
            assert canonical(kind, value) == value, (kind, value)


def test_mapper_canonicalises_but_raw_keeps_source_values() -> None:
    record = {**FULL, "hostConfig": {"os": "win", "browser": "msedge"}}
    run = map_run(record)
    assert (run.browser, run.os) == ("Edge", "Windows 10")
    assert run.raw["hostConfig"] == {"os": "win", "browser": "msedge"}
