"""Raw ACCELQ run-summary record -> RunUpsert.

ALL source field names live in FIELD_MAP (dotted paths into the record). When real responses
are seen, adjust FIELD_MAP / STATUS_MAP only. Missing or malformed values become None; mapping
never raises on bad input, and the untouched record is always kept in `raw`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.models import RunStatus

FIELD_MAP: dict[str, str] = {
    "accelq_run_id": "jobPid",
    "project_code": "projectCode",
    "purpose": "purpose",
    "test_suite_name": "testSuiteName",
    # A "job" is the recurring thing a run belongs to. We key it by test suite until ACCELQ
    # exposes a schedule/CI-job identifier; runs without a suite are stored with job_id NULL.
    "job_key": "testSuiteName",
    "job_name": "testSuiteName",
    "scenario_name": "scnName",
    "status": "status",
    "total_test_count": "testcaseCount",
    "pass_count": "pass",
    "fail_count": "fail",
    "not_run_count": "notRun",
    "skipped_count": "skipped",
    "os": "hostConfig.os",
    "browser": "hostConfig.browser",
    "device": "runConfig.deviceName",
    "environment": "runConfig.environment",
    "trigger_source": "runConfig.triggeredBy",
    "run_config": "runConfig",
    "queued_at": "queuedTimestamp",
    "started_at": "startTimestamp",
    "ended_at": "endTimestamp",
}

# Lower-cased ACCELQ status -> our RunStatus. "completed" is resolved from the fail count.
STATUS_MAP: dict[str, RunStatus | None] = {
    "queued": RunStatus.QUEUED,
    "scheduled": RunStatus.QUEUED,
    "pending": RunStatus.QUEUED,
    "running": RunStatus.RUNNING,
    "in_progress": RunStatus.RUNNING,
    "inprogress": RunStatus.RUNNING,
    "aborted": RunStatus.ABORTED,
    "stopped": RunStatus.ABORTED,
    "cancelled": RunStatus.ABORTED,
    "canceled": RunStatus.ABORTED,
    "passed": RunStatus.PASSED,
    "pass": RunStatus.PASSED,
    "success": RunStatus.PASSED,
    "failed": RunStatus.FAILED,
    "fail": RunStatus.FAILED,
    "completed": None,
    "complete": None,
    "finished": None,
}

UNKNOWN = "unknown"  # stored in NOT NULL text columns when the API omits a value

# Browser / OS names -> one canonical display form, so "chrome", "Chrome" and "googlechrome"
# filter and group as one value. Keys are normalised lookups (see _canon_key). A value not listed
# exactly is tried as "<family> <version>" (e.g. "ubuntu 22.04" -> "Ubuntu 22.04"); anything else
# is kept as sent. The untouched source value always stays in runs.raw.
CANONICAL: dict[str, dict[str, str]] = {
    "browser": {
        "chrome": "Chrome",
        "googlechrome": "Chrome",
        "google chrome": "Chrome",
        "chromium": "Chromium",
        "chrome mobile": "Chrome Mobile",
        "chromemobile": "Chrome Mobile",
        "android chrome": "Chrome Mobile",
        "firefox": "Firefox",
        "ff": "Firefox",
        "mozilla firefox": "Firefox",
        "edge": "Edge",
        "msedge": "Edge",
        "microsoftedge": "Edge",
        "microsoft edge": "Edge",
        "safari": "Safari",
        "safari mobile": "Safari Mobile",
        "mobile safari": "Safari Mobile",
        "ios safari": "Safari Mobile",
        "ie": "Internet Explorer",
        "internet explorer": "Internet Explorer",
        "iexplore": "Internet Explorer",
        "api": "API",
    },
    "os": {
        "win": "Windows 10",
        "win10": "Windows 10",
        "win11": "Windows 11",
        "windows": "Windows",
        "mac": "macOS",
        "macos": "macOS",
        "mac os": "macOS",
        "mac os x": "macOS",
        "osx": "macOS",
        "os x": "macOS",
        "linux": "Linux",
        "ubuntu": "Ubuntu",
        "android": "Android",
        "ios": "iOS",
    },
}
_VERSION = re.compile(r"^\d[\w.]*$")


def _canon_key(value: str) -> str:
    return " ".join(value.lower().replace("_", " ").replace("-", " ").split())


def canonical(kind: str, value: str | None) -> str | None:
    """Canonical display form of a browser ("browser") or OS ("os") name; None stays None."""
    if value is None:
        return None
    table = CANONICAL[kind]
    key = _canon_key(value)
    if not key:
        return None
    if key in table:
        return table[key]
    family, _, version = key.rpartition(" ")
    if family in table and _VERSION.match(version):
        return f"{table[family]} {version}"
    return value.strip()


@dataclass(frozen=True)
class RunUpsert:
    accelq_run_id: str | None
    project_code: str | None
    job_key: str | None
    job_name: str | None
    test_suite_name: str | None
    purpose: str | None
    scenario_name: str | None
    environment: str | None
    browser: str | None
    os: str | None
    device: str | None
    build_version: str | None
    trigger_source: str | None
    status: RunStatus
    queued_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None
    queue_seconds: int | None
    pass_count: int | None
    fail_count: int | None
    not_run_count: int | None
    skipped_count: int | None
    total_test_count: int | None
    run_config: dict[str, Any] | None
    raw: dict[str, Any]

    def to_row(self) -> dict[str, Any]:
        """Column values for `runs` (excluding tenant/project/job ids), with NOT NULL fallbacks."""
        counts = {
            "pass_count": self.pass_count or 0,
            "fail_count": self.fail_count or 0,
            "not_run_count": self.not_run_count or 0,
            "skipped_count": self.skipped_count or 0,
        }
        total = self.total_test_count if self.total_test_count is not None else sum(counts.values())
        return {
            "accelq_run_id": self.accelq_run_id,
            "scenario_name": self.scenario_name or self.test_suite_name or UNKNOWN,
            "purpose": self.purpose,
            "run_config": self.run_config,
            "environment": self.environment or UNKNOWN,
            "browser": self.browser or UNKNOWN,
            "os": self.os or UNKNOWN,
            "device": self.device,
            "build_version": self.build_version,
            "trigger_source": self.trigger_source,
            "status": self.status,
            "queued_at": self.queued_at,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_seconds": self.duration_seconds,
            "queue_seconds": self.queue_seconds,
            **counts,
            "total_test_count": total,
            "raw": self.raw,
        }


def get_path(record: Any, path: str) -> Any:
    current = record
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _str(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    text = str(value).strip()
    return text or None


def _int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp(value: Any, tz: ZoneInfo) -> datetime | None:
    """Epoch seconds/milliseconds or ISO-8601. Naive ISO values are in the ACCELQ server timezone."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().lstrip("-").isdigit()):
            number = float(value)
            if number <= 0:
                return None
            return datetime.fromtimestamp(number / 1000 if number > 1e11 else number, tz=UTC)
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=tz)
            return parsed.astimezone(UTC)
    except (ValueError, OverflowError, OSError):
        return None
    return None


def _run_config(value: Any) -> dict[str, Any] | None:
    """runConfig may be a dict or a list of {name|key, value} pairs; normalize to a dict."""
    if isinstance(value, dict):
        return value
    if isinstance(value, list):
        out: dict[str, Any] = {}
        for item in value:
            if isinstance(item, dict):
                key = item.get("name", item.get("key"))
                if isinstance(key, str):
                    out[key] = item.get("value")
        return out
    return None


def _status(raw_status: str | None, ended_at: datetime | None, fail: int | None) -> RunStatus:
    if raw_status:
        key = raw_status.strip().lower().replace(" ", "_").replace("-", "_")
        if key in STATUS_MAP and STATUS_MAP[key] is not None:
            return STATUS_MAP[key]  # type: ignore[return-value]
    if ended_at is None and (raw_status is None or raw_status.strip().lower() not in STATUS_MAP):
        return RunStatus.RUNNING
    return RunStatus.FAILED if (fail or 0) > 0 else RunStatus.PASSED


def _seconds_between(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None or end < start:
        return None
    return int((end - start).total_seconds())


def map_run(record: dict[str, Any], tz: ZoneInfo | None = None, build_version_key: str | None = None) -> RunUpsert:
    tz = tz or ZoneInfo("UTC")

    run_config = _run_config(get_path(record, FIELD_MAP["run_config"]))
    run_config_prefix = FIELD_MAP["run_config"] + "."

    def field(name: str) -> Any:
        path = FIELD_MAP[name]
        if path.startswith(run_config_prefix):  # read from the normalized runConfig (dict or name/value list)
            return get_path(run_config, path[len(run_config_prefix) :])
        return get_path(record, path)

    queued_at = _timestamp(field("queued_at"), tz)
    started_at = _timestamp(field("started_at"), tz)
    ended_at = _timestamp(field("ended_at"), tz)
    fail = _int(field("fail_count"))
    build_version = (
        _str(run_config.get(build_version_key)) if build_version_key and run_config is not None else None
    )
    return RunUpsert(
        accelq_run_id=_str(field("accelq_run_id")),
        project_code=_str(field("project_code")),
        job_key=_str(field("job_key")),
        job_name=_str(field("job_name")),
        test_suite_name=_str(field("test_suite_name")),
        purpose=_str(field("purpose")),
        scenario_name=_str(field("scenario_name")),
        environment=_str(field("environment")),
        browser=canonical("browser", _str(field("browser"))),
        os=canonical("os", _str(field("os"))),
        device=_str(field("device")),
        build_version=build_version,
        trigger_source=_str(field("trigger_source")),
        status=_status(_str(field("status")), ended_at, fail),
        queued_at=queued_at,
        started_at=started_at,
        ended_at=ended_at,
        duration_seconds=_seconds_between(started_at, ended_at),
        queue_seconds=_seconds_between(queued_at, started_at),
        pass_count=_int(field("pass_count")),
        fail_count=fail,
        not_run_count=_int(field("not_run_count")),
        skipped_count=_int(field("skipped_count")),
        total_test_count=_int(field("total_test_count")),
        run_config=run_config,
        raw=record,
    )
