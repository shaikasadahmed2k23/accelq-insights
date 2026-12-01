from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.client import (
    MAX_ATTEMPTS,
    AccelqApiError,
    HttpAccelqClient,
    MockAccelqClient,
    RateLimiter,
    RetryableHTTPError,
)
from app.collector.sync import sync_project_runs
from app.models import Project, SyncRun, SyncStatus
from tests.conftest import make_tenant

FROM = datetime(2026, 11, 30, 10, 0, 30, tzinfo=UTC)
TO = datetime(2026, 11, 30, 12, 0, 30, tzinfo=UTC)
PAYLOAD = {"data": [{"jobPid": 1, "projectCode": "PAY"}]}


def _client(handler: httpx.MockTransport, sleeps: list[float], timezone: str = "UTC") -> HttpAccelqClient:
    return HttpAccelqClient(
        base_url="https://accelq.test",
        api_key="k",
        user_id="u",
        timezone=timezone,
        requests_per_second=0,  # limiter off; tested separately
        transport=handler,
        sleep=sleeps.append,
    )


def test_retries_on_429_honouring_retry_after_then_succeeds() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"}, text="slow down")
        return httpx.Response(200, json=PAYLOAD)

    sleeps: list[float] = []
    records = _client(httpx.MockTransport(handler), sleeps).fetch_run_summaries("PAY", FROM, TO, 1)

    assert records == PAYLOAD["data"]
    assert len(calls) == 2
    assert sleeps == [3.0]
    assert calls[0].headers["api_key"] == "k" and calls[0].headers["user_id"] == "u"


def test_retries_on_5xx_and_timeouts_with_backoff() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        if attempts == 2:
            return httpx.Response(502)
        return httpx.Response(200, json=PAYLOAD)

    sleeps: list[float] = []
    assert _client(httpx.MockTransport(handler), sleeps).fetch_run_summaries("PAY", FROM, TO, 1)
    assert attempts == 3
    assert len(sleeps) == 2 and all(0 < s <= 30 for s in sleeps)


def test_gives_up_after_5_attempts_and_sync_records_failed(db: Session) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, text="maintenance")

    sleeps: list[float] = []
    client = _client(httpx.MockTransport(handler), sleeps)
    with pytest.raises(RetryableHTTPError):
        client.fetch_run_summaries("PAY", FROM, TO, 1)
    assert attempts == MAX_ATTEMPTS == 5
    assert len(sleeps) == 4

    tenant = make_tenant(db, codes=("PAY",))
    project = db.scalars(select(Project)).one()
    result = sync_project_runs(db, tenant, project, client, now=TO)

    row = db.get(SyncRun, result.sync_run_id)
    assert row is not None
    assert row.status == SyncStatus.FAILED
    assert "503" in (row.error_message or "")
    assert row.finished_at is not None and row.cursor_value is None


def test_client_errors_are_not_retried() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(401, text="bad key")

    with pytest.raises(AccelqApiError, match="401"):
        _client(httpx.MockTransport(handler), []).fetch_run_summaries("PAY", FROM, TO, 1)
    assert attempts == 1


def test_window_sent_as_server_local_date_and_minutes() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    _client(httpx.MockTransport(handler), [], timezone="Asia/Kolkata").fetch_run_summaries("PAY", FROM, TO, 2, 500)

    params = seen[0].url.params
    # 10:00:30Z -> 15:30 IST (floored); 12:00:30Z -> 17:31 IST (rounded up so nothing is missed)
    assert (params["fromDate"], params["fromTime"]) == ("30-11-2026", "15:30")
    assert (params["toDate"], params["toTime"]) == ("30-11-2026", "17:31")
    assert params["pageNum"] == "2" and params["pageSize"] == "100"  # capped at 100
    assert seen[0].url.path == "/awb/api/v1.0/PAY/runs"


def test_rate_limiter_spaces_requests() -> None:
    clock = [0.0]
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    limiter = RateLimiter(2, clock=lambda: clock[0], sleep=sleep)
    for _ in range(3):
        limiter.acquire()
    assert sleeps == [0.5, 0.5]


def test_mock_payload_shape_and_determinism() -> None:
    now = datetime(2026, 11, 30, 12, tzinfo=UTC)
    a = MockAccelqClient(now=lambda: now).fetch_run_summaries_payload("PAY", FROM.replace(hour=0), now, 1)
    b = MockAccelqClient(now=lambda: now).fetch_run_summaries_payload("PAY", FROM.replace(hour=0), now, 1)
    assert a == b and a["data"]
    record = a["data"][0]
    for key in ("jobPid", "purpose", "projectCode", "testSuiteName", "scnName", "testcaseCount", "pass", "fail",
                "notRun", "hostConfig", "runConfig", "startTimestamp", "endTimestamp"):
        assert key in record
    assert set(record["hostConfig"]) == {"os", "browser", "name", "onPremiseHost"}
