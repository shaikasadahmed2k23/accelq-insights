"""Seed deterministic demo data for local development and demos.

Run from backend/:  python -m scripts.seed

Idempotent: every row is written with INSERT ... ON CONFLICT DO UPDATE on its natural key,
so re-running updates rows in place and never creates duplicates. A fixed RNG seed means
the same runs, tests and statuses are generated every time; only absolute timestamps move
(they are relative to "today", so dashboards always show the last 90 days).

Run counts describe the FINAL attempt of each test case: about 30% of failed results get a
retry (retry_attempt=1) and about 70% of those pass. For every run,
pass_count + fail_count + not_run_count + skipped_count == total_test_count == number of
distinct test cases in its test_results, and each count matches the final-attempt statuses.

Safety: the seed tenant is flagged is_demo=true, and every delete in this script goes through
prune_stale_demo_rows(), which refuses to touch a tenant that is not a demo tenant.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.collector.mapper import canonical
from app.db import Base, SessionLocal, engine
from app.models import (
    ActivityType,
    AppSettings,
    Asset,
    AssetType,
    Job,
    Project,
    Run,
    RunStatus,
    SavedView,
    Tenant,
    TestCase,
    TestResult,
    TestResultStatus,
    TestType,
    User,
    UserActivityEvent,
)
from app.config import get_settings
from app.security import encrypt
from app.upsert import upsert_rows as upsert

RNG_SEED = 42
DAYS = 90
RUN_COUNT = 2000
DEFAULT_RUN_COUNT = RUN_COUNT
ASSETS_PER_PROJECT = 300
EXTRA_UNSCHEDULED_TESTS = 25  # test assets that exist in ACCELQ but are in no job
FIRST_RUN_ID = 700001

TENANT_NAME = "Acme Insurance Group (demo)"
TENANT_BASE_URL = "https://acme-demo.accelq.example"
BUILD_VERSION_PARAM_KEY = "buildVersion"

# Outcome tuning. Failures cluster in two places: outage runs (most tests fail together) and the
# designated flaky tests. Stable tests fail rarely and independently (<= 0.15% per result), because
# with the default definition a single stray failure in a test's last 20 results already makes it
# "flaky" (2 flips / 19 transitions = 10.5% >= 10%). Target: FLAKY_TARGET flaky tests by default.
STABLE_FAIL_RATE = 0.0008
STAGING_EXTRA_FAIL_RATE = 0.0007
FLAKY_FAIL_RANGE = (0.10, 0.20)
OUTAGE_RUN_RATE = 0.07  # runs hit by an environment problem...
OUTAGE_TEST_FAIL_RATE = 0.85  # ...where most tests fail, well above the 50% outage threshold
FLAKY_TARGET = (8, 15)  # flaky tests with default settings over the default 30-day range
BROKEN_FAIL_RATE = 0.85
BROKEN_WINDOW_DAYS_AGO = (30, 20)  # a regression that was introduced and later fixed
SKIP_RATE = 0.01
ABORT_RATE = 0.02
RETRY_RATE = 0.30  # share of failed results that are retried
RETRY_PASS_RATE = 0.70  # share of retries that pass


# --------------------------------------------------------------------------- specs


@dataclass(frozen=True)
class ProjectSpec:
    code: str
    name: str
    features: tuple[str, ...]
    regression_nominated: bool
    kind: str  # web | mobile | api
    weight: float


PROJECTS: tuple[ProjectSpec, ...] = (
    ProjectSpec(
        "PAY",
        "Payments Portal",
        ("Checkout", "Refunds", "Card Vault", "Invoices", "3DS Challenge", "Payouts", "Disputes"),
        True,
        "web",
        0.30,
    ),
    ProjectSpec(
        "MOB",
        "Mobile App",
        ("Login", "Onboarding", "Push Notifications", "Profile", "Policy Wallet", "Claims Upload", "Offline Mode"),
        False,
        "mobile",
        0.25,
    ),
    ProjectSpec(
        "CLM",
        "Claims Engine",
        ("FNOL Intake", "Adjudication", "Fraud Rules", "Reserves", "Settlement", "Subrogation", "Document Review"),
        True,
        "web",
        0.25,
    ),
    ProjectSpec(
        "PAPI",
        "Partner API",
        ("Auth Tokens", "Quote API", "Bind API", "Webhooks", "Rate Limits", "Policy Search", "Bulk Export"),
        False,
        "api",
        0.20,
    ),
)
PROJECT_BY_CODE: dict[str, ProjectSpec] = {p.code: p for p in PROJECTS}

TEST_ACTIONS = ("create", "validate", "update", "cancel", "search", "export", "retry", "approve")

# (kind, label, test_type, suite size or None for the full project suite)
JOB_KINDS: tuple[tuple[str, str, TestType, int | None], ...] = (
    ("REG", "Nightly Regression", TestType.REGRESSION, None),
    ("SMK", "Smoke", TestType.SMOKE, 10),
    ("SAN", "Sanity", TestType.SANITY, 20),
)
RUN_KIND_WEIGHTS: dict[str, float] = {"REG": 0.17, "SMK": 0.43, "SAN": 0.30, "ADHOC": 0.10}

# First line is the summary ACCELQ shows; the rest is step detail (kept multi-line like real
# results). Tuple lengths matter: rng.choice over them drives the rest of the generated data.
FAILURES: dict[str, tuple[str, ...]] = {
    "assertion": (
        "Expected status 'Approved' but found 'Pending'\n"
        "Step 7 'Verify claim status' · element: lblClaimStatus\nExpected: Approved\nActual:   Pending",
        "Expected total 1,250.00 but found 1,205.00\n"
        "Step 5 'Verify order total' · element: txtGrandTotal\nExpected: 1,250.00\nActual:   1,205.00",
        "Confirmation banner text did not match\n"
        "Step 9 'Verify confirmation' · element: bannerConfirm\n"
        "Expected: 'Your request has been submitted'\nActual:   'Request received'",
    ),
    "element_not_found": (
        "Element 'btnSubmit' not found within 30s\n"
        "Step 4 'Submit form' · locator: //button[@id='btnSubmit']\nLast page: /claims/new (title 'New claim')",
        "Element 'gridRow[3]' is not interactable\n"
        "Step 6 'Open record' · locator: //table[@id='results']//tr[3]\nElement is covered by 'div.loading-overlay'",
    ),
    "timeout": (
        "Page load exceeded 60s timeout\nStep 2 'Open dashboard' · url: /dashboard\nDocument readyState stayed 'interactive'",
        "Async job did not complete within 120s\nStep 8 'Wait for export' · polled /api/jobs/{id} 24 times\nLast status: RUNNING",
    ),
    "environment": (
        "HTTP 503 from upstream service\nStep 3 'Call quote service' · GET /api/quotes\nResponse: 503 Service Unavailable (retry-after: 30)",
        "Database connection refused on staging\nStep 1 'Load test data' · host: db-staging-02:5432\nConnection refused (ECONNREFUSED)",
    ),
    "test_data": (
        "Test data row 'policy_holder_17' is locked by another run\n"
        "Step 1 'Reserve test data' · table: policy_holders\nLocked by run 'nightly-regression' since 02:14 UTC",
    ),
}


@dataclass(frozen=True)
class TestProfile:
    accelq_test_id: str
    project_code: str
    name: str
    mean_duration: int
    behaviour: str  # stable | flaky | broken
    flaky_rate: float


@dataclass(frozen=True)
class JobSpec:
    accelq_job_id: str
    project_code: str
    kind: str
    job_name: str
    test_suite_name: str
    test_type: TestType
    is_regression: bool
    suite: tuple[TestProfile, ...]


@dataclass
class ResultPlan:
    accelq_test_id: str
    status: TestResultStatus
    started_at: datetime | None
    duration_seconds: int | None
    failure_category: str | None
    failure_message: str | None
    retry_attempt: int = 0


@dataclass
class RunPlan:
    project_code: str
    accelq_job_id: str | None
    values: dict[str, Any]
    results: list[ResultPlan] = field(default_factory=list)


@dataclass(frozen=True)
class UserSpec:
    accelq_user_id: str
    name: str
    role: str
    projects: tuple[str, ...]
    activity: float  # probability of being active on a weekday
    max_actions: int
    inactive_days: int  # no activity in the most recent N days (0 = active)


USERS: tuple[UserSpec, ...] = (
    UserSpec("u-1001", "Priya Raman", "admin", ("PAY", "MOB", "CLM", "PAPI"), 0.55, 3, 0),
    UserSpec("u-1002", "Daniel Okafor", "lead", ("PAY", "PAPI"), 0.80, 6, 0),
    UserSpec("u-1003", "Mei Lin", "lead", ("CLM",), 0.80, 6, 0),
    UserSpec("u-1004", "Lucas Ferreira", "lead", ("MOB",), 0.75, 5, 0),
    UserSpec("u-1005", "Aisha Khan", "tester", ("PAY",), 0.85, 8, 0),
    UserSpec("u-1006", "Tom Becker", "tester", ("PAY", "CLM"), 0.70, 6, 0),
    UserSpec("u-1007", "Sofia Rossi", "tester", ("MOB",), 0.85, 7, 0),
    UserSpec("u-1008", "Kenji Watanabe", "tester", ("MOB", "PAPI"), 0.60, 5, 0),
    UserSpec("u-1009", "Grace Mensah", "tester", ("CLM",), 0.80, 7, 0),
    UserSpec("u-1010", "Arjun Mehta", "tester", ("PAPI",), 0.75, 6, 0),
    UserSpec("u-1011", "Elena Popescu", "tester", ("CLM", "PAY"), 0.50, 4, 0),
    UserSpec("u-1012", "Marcus Hall", "developer", ("PAPI",), 0.40, 3, 0),
    UserSpec("u-1013", "Hannah Schmidt", "developer", ("PAY",), 0.50, 3, 45),
    UserSpec("u-1014", "Omar Haddad", "tester", ("MOB",), 0.70, 5, 62),
    UserSpec("u-1015", "Chloe Martin", "tester", ("CLM",), 0.65, 4, 80),
    # Holds a licence but has never signed in: the licence-saving case. inactive_days=DAYS skips
    # every day before any random draw, so the rest of the generated data is unchanged.
    UserSpec("u-1016", "Noah Williams", "tester", ("PAY",), 0.0, 1, DAYS),
)

RETIRED_VIEW_SLUGS = ("staging-failures-14d",)


# Saved views store dashboard query params under the API's own names only (see
# app.api.views.ViewFilters); job ids are resolved at seed time, see saved_views().
def saved_views(regression_job_ids: list[int]) -> list[dict[str, Any]]:
    return [
        {
            "slug": "regression-health",
            "name": "Regression health (nominated jobs)",
            "filters": {"range": "30d", "job_ids": sorted(regression_job_ids)},
            "created_by": "u-1001",
        },
        {
            "slug": "staging-chrome-7d",
            "name": "Staging on Chrome - last 7 days",
            "filters": {"range": "7d", "environments": ["staging"], "browsers": ["Chrome"], "compare": True},
            "created_by": "u-1002",
        },
    ]


@dataclass(frozen=True)
class AssetPlan:
    project_code: str
    accelq_asset_id: str
    asset_type: AssetType
    name: str
    creator_idx: int
    accelq_created_at: datetime
    accelq_modified_at: datetime
    last_executed_at: datetime | None
    uses_reusable_assets: bool | None
    is_deleted: bool


@dataclass(frozen=True)
class EventPlan:
    user_idx: int
    project_code: str | None
    activity_type: ActivityType
    entity_type: str | None
    entity_id: str | None
    occurred_at: datetime


# --------------------------------------------------------------------------- helpers


class NotDemoTenantError(RuntimeError):
    """Raised when seed cleanup is pointed at a tenant that is not flagged is_demo."""


def require_demo_tenant(session: Session, tenant_id: int) -> None:
    is_demo = session.scalar(select(Tenant.is_demo).where(Tenant.id == tenant_id))
    if is_demo is not True:
        raise NotDemoTenantError(f"Refusing to modify tenant {tenant_id}: it is not a demo tenant (is_demo=false)")


def prune_stale_demo_rows(session: Session, tenant_id: int) -> None:
    """Delete seed rows that the current seed run did not (re)write.

    Seeded rows are keyed partly by timestamps that move with "today", so re-seeding on a later
    day would otherwise accumulate rows. This is the ONLY delete in the seed, and it is restricted
    to demo tenants twice: by the explicit check and inside each WHERE clause.
    """
    require_demo_tenant(session, tenant_id)
    demo_tenant = select(Tenant.id).where(Tenant.id == tenant_id, Tenant.is_demo.is_(True))
    demo_runs = select(Run.id).where(Run.tenant_id.in_(demo_tenant))
    session.execute(delete(TestResult).where(TestResult.run_id.in_(demo_runs), TestResult.updated_at < func.now()))
    session.execute(delete(Asset).where(Asset.tenant_id.in_(demo_tenant), Asset.updated_at < func.now()))
    # Test cases the plan no longer generates (their results were removed just above).
    session.execute(delete(TestCase).where(TestCase.tenant_id.in_(demo_tenant), TestCase.updated_at < func.now()))
    session.execute(
        delete(UserActivityEvent).where(
            UserActivityEvent.tenant_id.in_(demo_tenant), UserActivityEvent.updated_at < func.now()
        )
    )
    # Views an older seed created with non-API filter keys (days, environment, run_status...).
    session.execute(
        delete(SavedView).where(SavedView.tenant_id.in_(demo_tenant), SavedView.slug.in_(RETIRED_VIEW_SLUGS))
    )


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# --------------------------------------------------------------------------- builders (pure)


def build_tests(rng: random.Random) -> dict[str, list[TestProfile]]:
    tests: dict[str, list[TestProfile]] = {}
    for project in PROJECTS:
        combos = [(f, a) for f in project.features for a in TEST_ACTIONS]
        picked = rng.sample(combos, rng.randint(45, 55))
        # Flaky tests sit outside the 10-test smoke suite: one in sanity (10-19), the rest regression-only.
        flaky_idx = {rng.randint(10, 19)} | set(rng.sample(range(20, 45), 2 if project.code in ("PAY", "MOB") else 1))
        # Only two projects get a temporarily broken smoke test.
        broken_idx = rng.randrange(10) if project.code in ("PAY", "CLM") else -1
        profiles: list[TestProfile] = []
        for i, (feature, action) in enumerate(picked):
            behaviour = "flaky" if i in flaky_idx else "broken" if i == broken_idx else "stable"
            profiles.append(
                TestProfile(
                    accelq_test_id=f"TC-{project.code}-{i + 1:04d}",
                    project_code=project.code,
                    name=f"{feature} - {action} flow",
                    mean_duration=rng.randint(20, 180) if project.kind != "api" else rng.randint(2, 20),
                    behaviour=behaviour,
                    flaky_rate=round(rng.uniform(*FLAKY_FAIL_RANGE), 2) if behaviour == "flaky" else 0.0,
                )
            )
        tests[project.code] = profiles
    return tests


def build_jobs(tests: dict[str, list[TestProfile]]) -> list[JobSpec]:
    jobs: list[JobSpec] = []
    for p_idx, project in enumerate(PROJECTS):
        for k_idx, (kind, label, test_type, size) in enumerate(JOB_KINDS):
            suite = tuple(tests[project.code] if size is None else tests[project.code][:size])
            jobs.append(
                JobSpec(
                    accelq_job_id=str(41000 + p_idx * 10 + k_idx),
                    project_code=project.code,
                    kind=kind,
                    job_name=f"{project.name} - {label}",
                    test_suite_name=f"{project.name} {label} Suite",
                    test_type=test_type,
                    # Client-nominated: only two of the four regression jobs count as "the" regression.
                    is_regression=kind == "REG" and project.regression_nominated,
                    suite=suite,
                )
            )
    return jobs


def _platform(rng: random.Random, project: ProjectSpec) -> tuple[str, str, str | None]:
    if project.kind == "mobile":
        device = rng.choice(("Pixel 8", "Galaxy S23", "iPhone 15", "iPhone 13"))
        if device.startswith("iPhone"):
            return "Safari Mobile", "iOS 17", device
        return "Chrome Mobile", "Android 14", device
    if project.kind == "api":
        return "api", "Ubuntu 22.04", None
    browser = rng.choices(("chrome", "firefox", "edge", "safari"), weights=(0.55, 0.15, 0.2, 0.1))[0]
    os_name = "macOS 14" if browser == "safari" else rng.choice(("Windows 11", "Ubuntu 22.04"))
    return browser, os_name, None


def _fail_probability(test: TestProfile, environment: str, when: datetime, broken: tuple[datetime, datetime]) -> float:
    if test.behaviour == "flaky":
        p = test.flaky_rate
    elif test.behaviour == "broken" and broken[0] <= when < broken[1]:
        p = BROKEN_FAIL_RATE
    else:
        p = STABLE_FAIL_RATE
    return p + (STAGING_EXTRA_FAIL_RATE if environment == "staging" else 0.0)


def _failure(rng: random.Random, test: TestProfile, outage: bool) -> tuple[str, str]:
    if outage:
        category = "environment"
    elif test.behaviour == "flaky":
        category = rng.choice(("timeout", "element_not_found"))
    elif test.behaviour == "broken":
        category = "assertion"
    else:
        category = rng.choice(tuple(FAILURES))
    return category, rng.choice(FAILURES[category])


def build_runs(
    rng: random.Random, anchor: datetime, tests: dict[str, list[TestProfile]], jobs: list[JobSpec]
) -> list[RunPlan]:
    jobs_by_key = {(j.project_code, j.kind): j for j in jobs}
    broken_window = (
        anchor - timedelta(days=BROKEN_WINDOW_DAYS_AGO[0]),
        anchor - timedelta(days=BROKEN_WINDOW_DAYS_AGO[1]),
    )
    purposes = {"REG": "Nightly regression", "SMK": "CI smoke check", "SAN": "Sanity after deploy", "ADHOC": "Ad-hoc run"}

    # 1) Decide when/what each run is, then order chronologically so ACCELQ run IDs increase
    #    with time. Everything is relative to `anchor`, so the plan is date-independent.
    slots: list[tuple[int, int, ProjectSpec, str]] = []
    for _ in range(RUN_COUNT):
        project = rng.choices(PROJECTS, weights=[p.weight for p in PROJECTS])[0]
        kind = rng.choices(list(RUN_KIND_WEIGHTS), weights=list(RUN_KIND_WEIGHTS.values()))[0]
        days_ago = rng.randint(1, DAYS)
        second_of_day = rng.randint(3600, 3 * 3600) if kind == "REG" else rng.randint(6 * 3600, 20 * 3600)
        slots.append((days_ago, second_of_day, project, kind))
    slots.sort(key=lambda s: (-s[0], s[1]))

    plans: list[RunPlan] = []
    for idx, (days_ago, second_of_day, project, kind) in enumerate(slots):
        job = jobs_by_key.get((project.code, kind))
        if job is None:
            suite = rng.sample(tests[project.code], rng.randint(5, 15))
            scenario_name = f"Ad-hoc {project.name} run"
            trigger = rng.choice(("manual", "api"))
        else:
            suite = list(job.suite)
            scenario_name = job.test_suite_name
            trigger = {"REG": "scheduler", "SMK": rng.choice(("ci", "scheduler")), "SAN": rng.choice(("ci", "manual"))}[kind]

        environment = rng.choices(("qa", "staging", "uat"), weights=(0.5, 0.35, 0.15))[0]
        browser, os_name, device = _platform(rng, project)
        queued_at = anchor - timedelta(days=days_ago) + timedelta(seconds=second_of_day)
        queue_seconds = rng.randint(60, 900) if kind == "REG" else rng.randint(5, 300)
        started_at = queued_at + timedelta(seconds=queue_seconds)
        build_version = None if rng.random() < 0.05 else f"{queued_at:%Y.%m}.{rng.randint(1, 40)}"
        abort_at = rng.randint(1, len(suite) - 1) if rng.random() < ABORT_RATE else None
        outage = rng.random() < OUTAGE_RUN_RATE

        results: list[ResultPlan] = []
        final_status: dict[str, TestResultStatus] = {}
        cursor = started_at + timedelta(seconds=5)
        for t_idx, test in enumerate(suite):
            if abort_at is not None and t_idx >= abort_at:
                results.append(ResultPlan(test.accelq_test_id, TestResultStatus.NOT_RUN, None, None, None, None))
                final_status[test.accelq_test_id] = TestResultStatus.NOT_RUN
                continue
            if rng.random() < SKIP_RATE:
                results.append(ResultPlan(test.accelq_test_id, TestResultStatus.SKIPPED, cursor, 0, None, None))
                final_status[test.accelq_test_id] = TestResultStatus.SKIPPED
                continue
            fail_p = OUTAGE_TEST_FAIL_RATE if outage else _fail_probability(test, environment, cursor, broken_window)
            attempt = 0
            while True:
                failed = rng.random() < fail_p
                duration = max(1, int(rng.gauss(test.mean_duration, test.mean_duration * 0.2)))
                category: str | None = None
                message: str | None = None
                if failed:
                    category, message = _failure(rng, test, outage)
                    if category == "timeout":
                        duration = 60
                status = TestResultStatus.FAIL if failed else TestResultStatus.PASS
                results.append(ResultPlan(test.accelq_test_id, status, cursor, duration, category, message, attempt))
                final_status[test.accelq_test_id] = status
                cursor += timedelta(seconds=duration + 2)
                # Retry at most once: ~30% of failures, and ~70% of retries pass.
                if not failed or attempt == 1 or rng.random() >= RETRY_RATE:
                    break
                attempt = 1
                # A retry inside an outage hits the same broken environment.
                fail_p = OUTAGE_TEST_FAIL_RATE if outage else 1 - RETRY_PASS_RATE

        counts = {s: sum(1 for st in final_status.values() if st == s) for s in TestResultStatus}
        if abort_at is not None:
            status = RunStatus.ABORTED
        elif counts[TestResultStatus.FAIL]:
            status = RunStatus.FAILED
        else:
            status = RunStatus.PASSED
        ended_at = cursor
        accelq_run_id = str(FIRST_RUN_ID + idx)
        run_config: dict[str, Any] = {"environment": environment, "triggeredBy": trigger}
        if build_version is not None:
            run_config[BUILD_VERSION_PARAM_KEY] = build_version
        if device is not None:
            run_config["deviceName"] = device
        values: dict[str, Any] = {
            "accelq_run_id": accelq_run_id,
            "scenario_name": scenario_name,
            "purpose": purposes[kind],
            "run_config": run_config,
            "environment": environment,
            # Columns hold the canonical display name; raw (below) keeps the source spelling.
            "browser": canonical("browser", browser) or browser,
            "os": canonical("os", os_name) or os_name,
            "device": device,
            "build_version": build_version,
            "trigger_source": trigger,
            "status": status,
            "queued_at": queued_at,
            "started_at": started_at,
            "ended_at": ended_at,
            "duration_seconds": int((ended_at - started_at).total_seconds()),
            "queue_seconds": queue_seconds,
            "pass_count": counts[TestResultStatus.PASS],
            "fail_count": counts[TestResultStatus.FAIL],
            "not_run_count": counts[TestResultStatus.NOT_RUN],
            "skipped_count": counts[TestResultStatus.SKIPPED],
            "total_test_count": len(final_status),
        }
        values["raw"] = {
            "runId": accelq_run_id,
            "jobId": job.accelq_job_id if job else None,
            "purpose": purposes[kind],
            "runConfig": run_config,
            "projectCode": project.code,
            "scenarioName": scenario_name,
            "status": status.value,
            "environment": environment,
            "browser": browser,
            "os": os_name,
            "device": device,
            "buildVersion": build_version,
            "triggeredBy": trigger,
            "queuedAt": iso(queued_at),
            "startedAt": iso(started_at),
            "endedAt": iso(ended_at),
            "summary": {
                "pass": values["pass_count"],
                "fail": values["fail_count"],
                "notRun": values["not_run_count"],
                "skipped": values["skipped_count"],
                "total": values["total_test_count"],
            },
        }
        plans.append(RunPlan(project.code, job.accelq_job_id if job else None, values, results))
    return plans


def _pick_last_executed(rng: random.Random, anchor: datetime, created: datetime) -> datetime | None:
    roll = rng.random()
    age_days = (anchor - created).days
    if roll < 0.08:
        return None  # never executed
    if roll < 0.33 and age_days > 35:
        return anchor - timedelta(days=rng.randint(31, min(age_days - 1, 240)), seconds=rng.randint(0, 86399))
    return anchor - timedelta(days=rng.randint(1, min(29, max(1, age_days - 1))), seconds=rng.randint(0, 86399))


def build_assets(
    rng: random.Random,
    anchor: datetime,
    tests: dict[str, list[TestProfile]],
    last_executed: dict[str, datetime],
) -> list[AssetPlan]:
    creators = [i for i, u in enumerate(USERS) if u.role != "admin" and u.inactive_days < DAYS]
    verbs = ("Open", "Fill", "Submit", "Verify", "Navigate to", "Select", "Upload", "Assert")
    nouns = ("form", "grid", "header", "modal", "record", "summary", "banner", "filters")
    plans: list[AssetPlan] = []

    def add(
        code: str, asset_id: str, asset_type: AssetType, name: str, created: datetime, executed: datetime | None
    ) -> None:
        modified = created + timedelta(days=rng.randint(0, max(0, (anchor - created).days - 1)))
        if asset_type in (AssetType.TEST, AssetType.SCENARIO):
            uses_reusable: bool | None = rng.random() < 0.75
        elif asset_type == AssetType.REUSABLE_ACTION:
            uses_reusable = rng.random() < 0.3
        else:
            uses_reusable = None
        plans.append(
            AssetPlan(
                project_code=code,
                accelq_asset_id=asset_id,
                asset_type=asset_type,
                name=name,
                creator_idx=rng.choice(creators),
                accelq_created_at=created,
                accelq_modified_at=modified,
                last_executed_at=executed,
                uses_reusable_assets=uses_reusable,
                is_deleted=rng.random() < 0.03,
            )
        )

    for project in PROJECTS:
        code = project.code
        project_tests = tests[code]
        # Tests that run in jobs: last_executed_at comes from the seeded test_results.
        for test in project_tests:
            created = anchor - timedelta(days=rng.randint(100, 720))
            add(code, test.accelq_test_id, AssetType.TEST, test.name, created, last_executed.get(test.accelq_test_id))
        # Tests that exist but are in no job: never or long-ago executed.
        for n in range(EXTRA_UNSCHEDULED_TESTS):
            created = anchor - timedelta(days=rng.randint(120, 720))
            executed = None if rng.random() < 0.5 else anchor - timedelta(days=rng.randint(95, 115))
            feature = rng.choice(project.features)
            add(code, f"TC-{code}-{9001 + n:04d}", AssetType.TEST, f"{feature} - legacy check {n + 1}", created, executed)

        remaining = ASSETS_PER_PROJECT - len(project_tests) - EXTRA_UNSCHEDULED_TESTS
        n_actions = int(remaining * 0.45)
        n_scenarios = int(remaining * 0.20)
        n_data = remaining - n_actions - n_scenarios
        for asset_type, prefix, count in (
            (AssetType.REUSABLE_ACTION, "RA", n_actions),
            (AssetType.SCENARIO, "SC", n_scenarios),
            (AssetType.TEST_DATA, "TD", n_data),
        ):
            for n in range(count):
                feature = rng.choice(project.features)
                if asset_type == AssetType.REUSABLE_ACTION:
                    name = f"{rng.choice(verbs)} {feature} {rng.choice(nouns)}"
                elif asset_type == AssetType.SCENARIO:
                    name = f"{feature} end-to-end #{n + 1}"
                else:
                    name = f"{feature} dataset {n + 1:03d}"
                created = anchor - timedelta(days=rng.randint(5, 720))
                add(code, f"{prefix}-{code}-{n + 1:04d}", asset_type, name, created, _pick_last_executed(rng, anchor, created))
    return plans


def build_events(
    rng: random.Random, anchor: datetime, assets: list[AssetPlan], jobs: list[JobSpec]
) -> list[EventPlan]:
    assets_by_project: dict[str, list[AssetPlan]] = {}
    for a in assets:
        if not a.is_deleted:
            assets_by_project.setdefault(a.project_code, []).append(a)
    jobs_by_project: dict[str, list[JobSpec]] = {}
    for j in jobs:
        jobs_by_project.setdefault(j.project_code, []).append(j)

    events: list[EventPlan] = []
    seen: set[tuple[int, datetime, ActivityType, str | None, str | None]] = set()

    def add(event: EventPlan) -> None:
        key = (event.user_idx, event.occurred_at, event.activity_type, event.entity_type, event.entity_id)
        if key not in seen:
            seen.add(key)
            events.append(event)

    for u_idx, user in enumerate(USERS):
        for days_ago in range(DAYS, 0, -1):
            if days_ago <= user.inactive_days:
                continue
            day = anchor - timedelta(days=days_ago)
            if rng.random() > (0.12 if day.weekday() >= 5 else user.activity):
                continue
            moment = day + timedelta(seconds=rng.randint(7 * 3600, 10 * 3600))
            add(EventPlan(u_idx, None, ActivityType.LOGIN, None, None, moment))
            for _ in range(rng.randint(1, user.max_actions)):
                moment += timedelta(seconds=rng.randint(120, 5400))
                activity = rng.choices(
                    (ActivityType.EDIT, ActivityType.EXECUTE, ActivityType.CREATE), weights=(0.45, 0.35, 0.20)
                )[0]
                code = rng.choice(user.projects)
                if activity == ActivityType.EXECUTE:
                    job = rng.choice(jobs_by_project[code])
                    add(EventPlan(u_idx, code, activity, "job", job.accelq_job_id, moment))
                else:
                    asset = rng.choice(assets_by_project[code])
                    add(EventPlan(u_idx, code, activity, asset.asset_type.value, asset.accelq_asset_id, moment))
    return events


# --------------------------------------------------------------------------- writers


def seed_tenant(session: Session) -> int:
    tenant = session.scalar(select(Tenant).where(Tenant.name == TENANT_NAME))
    if tenant is None:
        tenant = Tenant(
            name=TENANT_NAME,
            accelq_base_url=TENANT_BASE_URL,
            accelq_api_key_encrypted=encrypt("demo-api-key-not-a-real-secret"),
            accelq_user_id="svc-insights@acme-demo",
            timezone="UTC",
            is_active=True,
            is_demo=True,
        )
        session.add(tenant)
        session.flush()
    require_demo_tenant(session, tenant.id)  # never seed into a real tenant that shares the name
    return tenant.id


def seed_runs_and_results(
    session: Session,
    tenant_id: int,
    project_ids: dict[str, int],
    job_ids: dict[str, int],
    test_case_ids: dict[str, int],
    plans: list[RunPlan],
) -> dict[str, datetime]:
    run_rows = [
        {
            "tenant_id": tenant_id,
            "project_id": project_ids[p.project_code],
            "job_id": job_ids[p.accelq_job_id] if p.accelq_job_id else None,
            **p.values,
        }
        for p in plans
    ]
    run_ids = {r.accelq_run_id: r.id for r in upsert(session, Run, run_rows, ("tenant_id", "accelq_run_id"), ("id", "accelq_run_id"))}

    result_rows: list[dict[str, Any]] = []
    last_executed: dict[str, datetime] = {}
    for p in plans:
        run_id = run_ids[p.values["accelq_run_id"]]
        for r in p.results:
            if r.started_at and r.started_at > last_executed.get(r.accelq_test_id, datetime.min.replace(tzinfo=UTC)):
                last_executed[r.accelq_test_id] = r.started_at
            result_rows.append(
                {
                    "run_id": run_id,
                    "test_case_id": test_case_ids[r.accelq_test_id],
                    "status": r.status,
                    "started_at": r.started_at,
                    "duration_seconds": r.duration_seconds,
                    "retry_attempt": r.retry_attempt,
                    "failure_message": r.failure_message,
                    "failure_category": r.failure_category,
                    "raw": {
                        "testCaseId": r.accelq_test_id,
                        "status": r.status.value,
                        "startedAt": iso(r.started_at),
                        "durationSec": r.duration_seconds,
                        "attempt": r.retry_attempt,
                        "error": r.failure_message,
                    },
                }
            )
    upsert(session, TestResult, result_rows, ("run_id", "test_case_id", "retry_attempt"))
    return last_executed


def count_inconsistent_runs(session: Session, tenant_id: int) -> int:
    return session.scalar(
        text(
            """
            WITH final AS (
                SELECT DISTINCT ON (run_id, test_case_id) run_id, status
                FROM test_results ORDER BY run_id, test_case_id, retry_attempt DESC
            )
            SELECT count(*) FROM runs r
            LEFT JOIN (
                SELECT run_id,
                       count(*) FILTER (WHERE status = 'pass')    AS p,
                       count(*) FILTER (WHERE status = 'fail')    AS f,
                       count(*) FILTER (WHERE status = 'not_run') AS n,
                       count(*) FILTER (WHERE status = 'skipped') AS s,
                       count(*)                                   AS t
                FROM final GROUP BY run_id
            ) agg ON agg.run_id = r.id
            WHERE r.tenant_id = :tenant_id
              AND (r.pass_count, r.fail_count, r.not_run_count, r.skipped_count, r.total_test_count)
                  IS DISTINCT FROM
                  (coalesce(agg.p, 0), coalesce(agg.f, 0), coalesce(agg.n, 0), coalesce(agg.s, 0), coalesce(agg.t, 0))
            """
        ),
        {"tenant_id": tenant_id},
    ) or 0


def outcome_stats(session: Session, tenant_id: int) -> dict[str, float]:
    row = session.execute(
        text(
            """
            SELECT
              100.0 * avg((status = 'failed')::int)                          AS failed_run_pct,
              100.0 * sum(pass_count) / nullif(sum(total_test_count), 0)     AS final_test_pass_pct
            FROM runs WHERE tenant_id = :tenant_id
            """
        ),
        {"tenant_id": tenant_id},
    ).one()
    first = session.execute(
        text(
            """
            SELECT
              100.0 * avg((tr.status = 'pass')::int) FILTER (WHERE tr.retry_attempt = 0)   AS first_attempt_pass_pct,
              100.0 * count(*) FILTER (WHERE tr.retry_attempt = 1)
                    / nullif(count(*) FILTER (WHERE tr.retry_attempt = 0 AND tr.status = 'fail'), 0)
                                                                                         AS retried_fail_pct,
              100.0 * avg((tr.status = 'pass')::int) FILTER (WHERE tr.retry_attempt = 1)   AS retry_pass_pct
            FROM test_results tr JOIN runs r ON r.id = tr.run_id WHERE r.tenant_id = :tenant_id
            """
        ),
        {"tenant_id": tenant_id},
    ).one()
    return {
        "failed runs %": float(row.failed_run_pct),
        "test pass % (final attempt)": float(row.final_test_pass_pct),
        "test pass % (first attempt)": float(first.first_attempt_pass_pct),
        "failed results retried %": float(first.retried_fail_pct),
        "retries that passed %": float(first.retry_pass_pct),
    }


def check_flaky_count(tenant_id: int) -> int:
    """Flaky tests the dashboard will show by default. The full seed must land in FLAKY_TARGET;
    smaller seeds (tests use RUN_COUNT=600) only report it."""
    from app.analytics import flakiness as fl
    from app.api.filters import build_filters

    with SessionLocal() as session:
        params = fl.resolve_params(session, tenant_id, None, None, None, None)
        overall = fl.summary(session, build_filters(tenant_id), params)["overall"]
        flaky = int(overall.flaky) if overall else 0
    if RUN_COUNT == DEFAULT_RUN_COUNT and not FLAKY_TARGET[0] <= flaky <= FLAKY_TARGET[1]:
        raise RuntimeError(f"Seed produced {flaky} flaky tests; expected {FLAKY_TARGET[0]}-{FLAKY_TARGET[1]}")
    return flaky


def require_seed_allowed() -> None:
    """Never seed a production database by accident: it needs an explicit SEED_DEMO=true."""
    if get_settings().is_production and os.environ.get("SEED_DEMO", "").lower() != "true":
        raise SystemExit("Refusing to seed with APP_ENV=production. Run it on purpose with SEED_DEMO=true.")


def main() -> None:
    require_seed_allowed()
    rng = random.Random(RNG_SEED)
    anchor = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

    with SessionLocal() as session, session.begin():
        tenant_id = seed_tenant(session)
        upsert(session, AppSettings, [{"tenant_id": tenant_id, "stale_asset_days": 30, "flaky_min_runs": 5,
                                       "flaky_threshold_pct": 10, "flaky_last_n_runs": 20,
                                       "sync_interval_minutes": 60,
                                       "build_version_param_key": BUILD_VERSION_PARAM_KEY}], ("tenant_id",))

        project_ids = {
            r.project_code: r.id
            for r in upsert(
                session,
                Project,
                [{"tenant_id": tenant_id, "project_code": p.code, "name": p.name} for p in PROJECTS],
                ("tenant_id", "project_code"),
                ("id", "project_code"),
            )
        }

        tests = build_tests(rng)
        test_case_ids = {
            r.accelq_test_id: r.id
            for r in upsert(
                session,
                TestCase,
                [
                    {"tenant_id": tenant_id, "project_id": project_ids[t.project_code],
                     "accelq_test_id": t.accelq_test_id, "name": t.name}
                    for code_tests in tests.values()
                    for t in code_tests
                ],
                ("tenant_id", "accelq_test_id"),
                ("id", "accelq_test_id"),
            )
        }

        jobs = build_jobs(tests)
        job_ids = {
            r.accelq_job_id: r.id
            for r in upsert(
                session,
                Job,
                [
                    {"tenant_id": tenant_id, "project_id": project_ids[j.project_code], "accelq_job_id": j.accelq_job_id,
                     "job_name": j.job_name, "test_suite_name": j.test_suite_name, "test_type": j.test_type,
                     "is_regression": j.is_regression}
                    for j in jobs
                ],
                ("tenant_id", "accelq_job_id"),
                ("id", "accelq_job_id"),
            )
        }

        run_plans = build_runs(rng, anchor, tests, jobs)
        last_executed = seed_runs_and_results(session, tenant_id, project_ids, job_ids, test_case_ids, run_plans)

        assets = build_assets(rng, anchor, tests, last_executed)
        events = build_events(rng, anchor, assets, jobs)

        last_active: dict[int, datetime] = {}
        for e in events:
            last_active[e.user_idx] = max(e.occurred_at, last_active.get(e.user_idx, e.occurred_at))
        user_rows = [
            {
                "tenant_id": tenant_id,
                "accelq_user_id": u.accelq_user_id,
                "name": u.name,
                "email": f"{u.name.lower().replace(' ', '.')}@example.com",
                "role": u.role,
                "last_active_at": last_active.get(i),
            }
            for i, u in enumerate(USERS)
        ]
        user_ids_by_accelq = {
            r.accelq_user_id: r.id
            for r in upsert(session, User, user_rows, ("tenant_id", "accelq_user_id"), ("id", "accelq_user_id"))
        }
        user_ids = [user_ids_by_accelq[u.accelq_user_id] for u in USERS]

        upsert(
            session,
            UserActivityEvent,
            [
                {"tenant_id": tenant_id, "user_id": user_ids[e.user_idx],
                 "project_id": project_ids[e.project_code] if e.project_code else None,
                 "activity_type": e.activity_type, "entity_type": e.entity_type, "entity_id": e.entity_id,
                 "occurred_at": e.occurred_at}
                for e in events
            ],
            ("user_id", "occurred_at", "activity_type", "entity_type", "entity_id"),
        )
        prune_stale_demo_rows(session, tenant_id)

        upsert(
            session,
            Asset,
            [
                {"tenant_id": tenant_id, "project_id": project_ids[a.project_code], "accelq_asset_id": a.accelq_asset_id,
                 "asset_type": a.asset_type, "name": a.name, "created_by_user_id": user_ids[a.creator_idx],
                 "accelq_created_at": a.accelq_created_at, "accelq_modified_at": a.accelq_modified_at,
                 "last_executed_at": a.last_executed_at, "uses_reusable_assets": a.uses_reusable_assets,
                 "is_deleted": a.is_deleted}
                for a in assets
            ],
            ("tenant_id", "accelq_asset_id", "asset_type"),
        )

        regression_job_ids = [job_ids[j.accelq_job_id] for j in jobs if j.is_regression]
        upsert(session, SavedView, [{"tenant_id": tenant_id, **v} for v in saved_views(regression_job_ids)], ("slug",))

        mismatches = count_inconsistent_runs(session, tenant_id)
        if mismatches:
            raise RuntimeError(f"{mismatches} runs have counts that do not match their test_results")

    # Refresh planner stats and the visibility map so dashboard queries can use index-only scans
    # right away (autovacuum would get there eventually). VACUUM cannot run inside a transaction.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        for table in ("runs", "test_results", "test_cases", "user_activity_events", "assets", "users"):
            conn.execute(text(f"VACUUM (ANALYZE) {table}"))

    flaky = check_flaky_count(tenant_id)

    with SessionLocal() as session:
        print(f"Flaky tests (default settings, last 30d): {flaky} (target {FLAKY_TARGET[0]}-{FLAKY_TARGET[1]})")
        print(f"Seed complete (anchor {anchor:%Y-%m-%d} UTC, rng seed {RNG_SEED}). Runs with count mismatches: 0")
        for label, value in outcome_stats(session, tenant_id).items():
            print(f"  {label:<30}{value:6.1f}")
        print(f"{'table':<24}{'rows':>8}")
        for table in Base.metadata.sorted_tables:
            count = session.scalar(select(func.count()).select_from(table))
            print(f"{table.name:<24}{count:>8}")


if __name__ == "__main__":
    main()
