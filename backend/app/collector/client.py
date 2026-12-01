"""ACCELQ API clients (adapter pattern).

`AccelqClient` is the interface the sync engine depends on. `HttpAccelqClient` talks to the real
External API; `MockAccelqClient` serves deterministic payloads in the same shape for local
development and tests. `build_client()` picks one from ACCELQ_CLIENT (mock | http).
"""

from __future__ import annotations

import email.utils
import hashlib
import logging
import random
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx
from tenacity import RetryCallState, Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from app.config import get_settings
from app.models import Tenant
from app.security import decrypt

logger = logging.getLogger(__name__)

# =====================================================================================
# TO CONFIRM WITH ACCELQ DOCS
# Endpoint path, auth header names and filter parameter names are our best reading of the
# ACCELQ External API and must be checked against the official docs / a real response
# before the HTTP client is used in production. Everything request-shaped lives here.
# =====================================================================================
ACCELQ_API: dict[str, Any] = {
    "run_summaries_path": "/awb/api/v1.0/{project_code}/runs",
    "api_key_header": "api_key",
    "user_id_header": "user_id",
    "params": {
        "from_date": "fromDate",
        "from_time": "fromTime",
        "to_date": "toDate",
        "to_time": "toTime",
        "page_num": "pageNum",
        "page_size": "pageSize",
    },
    "date_format": "%d-%m-%Y",  # dd-mm-yyyy
    "time_format": "%H:%M",  # HH:MM, in the ACCELQ server timezone (tenant.timezone)
    "records_key": "data",  # list of records inside the JSON envelope
    "max_page_size": 100,
}
# =====================================================================================

MAX_PAGE_SIZE: int = ACCELQ_API["max_page_size"]
MAX_ATTEMPTS = 5
MAX_RETRY_AFTER_SECONDS = 120.0


class AccelqApiError(Exception):
    """Non-retryable API error (4xx other than 429, bad payload)."""


class RetryableHTTPError(AccelqApiError):
    """429 / 5xx: retried with backoff, honouring Retry-After."""

    def __init__(self, status_code: int, retry_after: float | None, body: str) -> None:
        super().__init__(f"HTTP {status_code} from ACCELQ: {body[:200]}")
        self.status_code = status_code
        self.retry_after = retry_after


class AccelqClient(Protocol):
    def fetch_run_summaries(
        self, project_code: str, from_dt: datetime, to_dt: datetime, page_num: int, page_size: int = MAX_PAGE_SIZE
    ) -> list[dict[str, Any]]: ...

    def fetch_test_results(self, run_id: str) -> list[dict[str, Any]]: ...

    def fetch_users(self) -> list[dict[str, Any]]: ...

    def fetch_assets(self, project_code: str) -> list[dict[str, Any]]: ...

    def close(self) -> None: ...


def extract_records(payload: Any) -> list[dict[str, Any]]:
    """Pull the record list out of an API envelope; tolerate a bare list or a missing key."""
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        records = payload.get(ACCELQ_API["records_key"]) or []
    else:
        raise AccelqApiError(f"Unexpected payload type: {type(payload).__name__}")
    if not isinstance(records, list):
        raise AccelqApiError(f"'{ACCELQ_API['records_key']}' is not a list")
    return [r for r in records if isinstance(r, dict)]


# --------------------------------------------------------------------------- rate limiting / retry


class RateLimiter:
    """Spaces calls at least 1/rps seconds apart (thread-safe). rps <= 0 disables it."""

    def __init__(
        self,
        requests_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._next_allowed = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        if not self._interval:
            return
        with self._lock:
            now = self._clock()
            wait = self._next_allowed - now
            if wait > 0:
                self._sleep(wait)
                now += wait
            self._next_allowed = now + self._interval


def parse_retry_after(value: str | None) -> float | None:
    """Retry-After is either delta-seconds or an HTTP date."""
    if not value:
        return None
    value = value.strip()
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - datetime.now(UTC)).total_seconds()
    return min(max(seconds, 0.0), MAX_RETRY_AFTER_SECONDS)


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, (RetryableHTTPError, httpx.TransportError))  # TransportError includes timeouts


class _RetryAfterOrBackoff:
    """tenacity wait: use Retry-After when the server sent one, else exponential backoff + jitter."""

    def __init__(self, initial: float, maximum: float) -> None:
        self._backoff = wait_exponential_jitter(initial=initial, max=maximum)

    def __call__(self, retry_state: RetryCallState) -> float:
        exc = retry_state.outcome.exception() if retry_state.outcome else None
        if isinstance(exc, RetryableHTTPError) and exc.retry_after is not None:
            return exc.retry_after
        return float(self._backoff(retry_state))


def to_server_time(value: datetime, tz: ZoneInfo, round_up: bool) -> datetime:
    """UTC -> ACCELQ server local time at minute resolution (HH:MM). Rounds the window outward
    (start down, end up) so truncating seconds never drops a run."""
    local = value.astimezone(tz)
    floored = local.replace(second=0, microsecond=0)
    if round_up and floored != local:
        floored += timedelta(minutes=1)
    return floored


# --------------------------------------------------------------------------- HTTP client


class HttpAccelqClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        user_id: str | None,
        timezone: str,
        requests_per_second: float = 2.0,
        timeout_seconds: float = 30.0,
        max_attempts: int = MAX_ATTEMPTS,
        backoff_initial: float = 1.0,
        backoff_max: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        headers = {ACCELQ_API["api_key_header"]: api_key, "Accept": "application/json"}
        if user_id:
            headers[ACCELQ_API["user_id_header"]] = user_id
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_seconds, transport=transport
        )
        self._tz = ZoneInfo(timezone)
        self._limiter = RateLimiter(requests_per_second, sleep=sleep)
        self._retrying = Retrying(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(max_attempts),
            wait=_RetryAfterOrBackoff(backoff_initial, backoff_max),
            sleep=sleep,
            reraise=True,
            before_sleep=lambda rs: logger.warning(
                "ACCELQ request failed (attempt %d), retrying: %s", rs.attempt_number, rs.outcome.exception() if rs.outcome else None
            ),
        )

    @classmethod
    def from_tenant(cls, tenant: Tenant) -> HttpAccelqClient:
        settings = get_settings()
        return cls(
            base_url=tenant.accelq_base_url,
            api_key=decrypt(tenant.accelq_api_key_encrypted),
            user_id=tenant.accelq_user_id,
            timezone=tenant.timezone,
            requests_per_second=settings.accelq_requests_per_second,
            timeout_seconds=settings.accelq_timeout_seconds,
        )

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        for attempt in self._retrying.copy():
            with attempt:
                self._limiter.acquire()
                response = self._http.get(path, params=params)
                if response.status_code == 429 or response.status_code >= 500:
                    raise RetryableHTTPError(
                        response.status_code, parse_retry_after(response.headers.get("Retry-After")), response.text
                    )
                if response.is_error:
                    raise AccelqApiError(f"HTTP {response.status_code} from ACCELQ: {response.text[:200]}")
                try:
                    return response.json()
                except ValueError as exc:
                    raise AccelqApiError("ACCELQ returned a non-JSON response") from exc
        raise AssertionError("unreachable: tenacity re-raises after the last attempt")

    def fetch_run_summaries(
        self, project_code: str, from_dt: datetime, to_dt: datetime, page_num: int, page_size: int = MAX_PAGE_SIZE
    ) -> list[dict[str, Any]]:
        names: dict[str, str] = ACCELQ_API["params"]
        start = to_server_time(from_dt, self._tz, round_up=False)
        end = to_server_time(to_dt, self._tz, round_up=True)
        params = {
            names["from_date"]: start.strftime(ACCELQ_API["date_format"]),
            names["from_time"]: start.strftime(ACCELQ_API["time_format"]),
            names["to_date"]: end.strftime(ACCELQ_API["date_format"]),
            names["to_time"]: end.strftime(ACCELQ_API["time_format"]),
            names["page_num"]: page_num,
            names["page_size"]: min(page_size, MAX_PAGE_SIZE),
        }
        path = ACCELQ_API["run_summaries_path"].format(project_code=project_code)
        return extract_records(self._get(path, params))

    def fetch_test_results(self, run_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError("endpoint not confirmed")

    def fetch_users(self) -> list[dict[str, Any]]:
        raise NotImplementedError("endpoint not confirmed")

    def fetch_assets(self, project_code: str) -> list[dict[str, Any]]:
        raise NotImplementedError("endpoint not confirmed")

    def close(self) -> None:
        self._http.close()


# --------------------------------------------------------------------------- mock client


@dataclass(frozen=True)
class FetchCall:
    project_code: str
    from_dt: datetime
    to_dt: datetime
    page_num: int
    page_size: int


_SUITES = (
    ("Nightly Regression Suite", "Nightly regression", 40, 60),
    ("Smoke Suite", "CI smoke check", 8, 12),
    ("Sanity Suite", "Sanity after deploy", 15, 25),
)
_HOSTS = (
    {"os": "Windows 11", "browser": "chrome", "name": "agent-win-01", "onPremiseHost": False},
    {"os": "Windows 11", "browser": "edge", "name": "agent-win-02", "onPremiseHost": False},
    {"os": "Ubuntu 22.04", "browser": "firefox", "name": "agent-lnx-01", "onPremiseHost": False},
    {"os": "macOS 14", "browser": "safari", "name": "mac-lab-07", "onPremiseHost": True},
)


def _epoch_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def make_run_record(rng: random.Random, project_code: str, run_pid: int, start: datetime, now: datetime) -> dict[str, Any]:
    """One run summary in the ACCELQ shape. Runs still executing at `now` are IN_PROGRESS with no
    end timestamp, so a later sync (thanks to the cursor overlap) sees them finish."""
    suite = rng.choice(_SUITES) if rng.random() < 0.85 else None
    total = rng.randint(suite[2], suite[3]) if suite else rng.randint(3, 10)
    duration = timedelta(seconds=total * rng.randint(20, 90))
    end = start + duration
    # Draw every random value up front so a run looks the same before and after it finishes.
    fail = 0 if rng.random() < 0.8 else rng.randint(1, max(1, total // 5))
    not_run = rng.randint(1, total - fail) if rng.random() < 0.02 and total - fail > 1 else 0
    environment = rng.choice(("qa", "staging", "uat"))
    in_progress = end > now
    if in_progress:
        fail = not_run = passed = 0
        status = "IN_PROGRESS"
    else:
        passed = total - fail - not_run
        status = "ABORTED" if not_run else "COMPLETED"
    return {
        "jobPid": run_pid,
        "purpose": suite[1] if suite else "Ad-hoc run",
        "projectCode": project_code,
        "testSuiteName": f"{project_code} {suite[0]}" if suite else None,
        "scnName": f"{project_code} {suite[0]}" if suite else f"{project_code} ad-hoc scenario",
        "status": status,
        "testcaseCount": total,
        "pass": passed,
        "fail": fail,
        "notRun": not_run,
        # Clearly named run timing fields (epoch milliseconds, UTC).
        "startTimestamp": _epoch_ms(start),
        "endTimestamp": None if in_progress else _epoch_ms(end),
        "hostConfig": dict(rng.choice(_HOSTS)),
        "runConfig": {
            "environment": environment,
            "buildVersion": f"{start:%Y.%m}.{rng.randint(1, 40)}",
            "triggeredBy": rng.choice(("scheduler", "ci", "manual")),
        },
    }


class MockAccelqClient:
    """Deterministic fake ACCELQ. A run's existence and content depend only on (seed, project,
    UTC day, index), never on the query window, so overlapping or repeated syncs see identical
    records. Pass `records` to serve a fixed dataset instead."""

    def __init__(
        self,
        seed: int = 7,
        runs_per_day: int = 24,
        now: Callable[[], datetime] | None = None,
        records: Sequence[dict[str, Any]] | None = None,
    ) -> None:
        self._seed = seed
        self._runs_per_day = runs_per_day
        self._now = now or (lambda: datetime.now(UTC))
        self._records = list(records) if records is not None else None
        self.calls: list[FetchCall] = []

    def _day_records(self, project_code: str, day: date, now: datetime) -> list[dict[str, Any]]:
        rng = random.Random(f"{self._seed}:{project_code}:{day.isoformat()}")
        count = rng.randint(max(0, self._runs_per_day - 4), self._runs_per_day + 4)
        day_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        out: list[dict[str, Any]] = []
        for i in range(count):
            start = day_start + timedelta(seconds=rng.randint(0, 86_399))
            digest = hashlib.sha256(f"{self._seed}:{project_code}:{day.isoformat()}:{i}".encode()).digest()
            run_pid = 10_000_000 + int.from_bytes(digest[:5], "big") % 90_000_000
            record = make_run_record(random.Random(run_pid), project_code, run_pid, start, now)
            if start <= now:
                out.append(record)
        return out

    def _window(self, project_code: str, from_dt: datetime, to_dt: datetime) -> list[dict[str, Any]]:
        from_ms, to_ms = _epoch_ms(from_dt), _epoch_ms(to_dt)
        if self._records is not None:
            candidates = [r for r in self._records if r.get("projectCode") == project_code]
        else:
            now = self._now()
            candidates = []
            day = from_dt.astimezone(UTC).date()
            while day <= to_dt.astimezone(UTC).date():
                candidates.extend(self._day_records(project_code, day, now))
                day += timedelta(days=1)
        selected = [r for r in candidates if from_ms <= int(r.get("startTimestamp") or 0) < to_ms]
        return sorted(selected, key=lambda r: (r.get("startTimestamp") or 0, str(r.get("jobPid"))))

    def fetch_run_summaries_payload(
        self, project_code: str, from_dt: datetime, to_dt: datetime, page_num: int, page_size: int = MAX_PAGE_SIZE
    ) -> dict[str, Any]:
        page_size = min(page_size, MAX_PAGE_SIZE)
        self.calls.append(FetchCall(project_code, from_dt, to_dt, page_num, page_size))
        records = self._window(project_code, from_dt, to_dt)
        start = (page_num - 1) * page_size
        return {"data": records[start : start + page_size]}

    def fetch_run_summaries(
        self, project_code: str, from_dt: datetime, to_dt: datetime, page_num: int, page_size: int = MAX_PAGE_SIZE
    ) -> list[dict[str, Any]]:
        return extract_records(self.fetch_run_summaries_payload(project_code, from_dt, to_dt, page_num, page_size))

    def fetch_test_results(self, run_id: str) -> list[dict[str, Any]]:
        return []

    def fetch_users(self) -> list[dict[str, Any]]:
        return []

    def fetch_assets(self, project_code: str) -> list[dict[str, Any]]:
        return []

    def close(self) -> None:
        return None


def build_client(tenant: Tenant) -> AccelqClient:
    """ACCELQ_CLIENT=mock (default) | http."""
    if get_settings().accelq_client == "http":
        return HttpAccelqClient.from_tenant(tenant)
    return MockAccelqClient()
