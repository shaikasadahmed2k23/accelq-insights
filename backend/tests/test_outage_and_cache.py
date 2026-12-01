from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.analytics import flakiness as fl
from app.api.filters import build_filters
from app.models import Run, SyncEntity, SyncRun, SyncStatus, TestResult, TestResultStatus
from tests.test_flakiness import STATUS, Builder

P, F = TestResultStatus.PASS, TestResultStatus.FAIL


def _stable_test_with_outage(b: Builder, build: str | None = None) -> None:
    """T1 passes 6 times; in the 3rd run an environment outage fails T1 and 3 other tests (4/4
    = 100% of the run failed)."""
    t1 = b.test_case("T1")
    others = [b.test_case(f"O{i}") for i in range(3)]
    for i in range(6):
        outage = i == 2
        run = b.run(b.now - timedelta(hours=6 - i), build)
        run.total_test_count = 4 if outage else 1
        run.fail_count = 4 if outage else 0
        run.pass_count = 0 if outage else 1
        b.db.add(TestResult(run_id=run.id, test_case_id=t1.id, status=F if outage else P, retry_attempt=0, raw={}))
        if outage:
            for o in others:
                b.db.add(TestResult(run_id=run.id, test_case_id=o.id, status=F, retry_attempt=0, raw={}))
    b.db.commit()


def test_outage_run_does_not_make_a_stable_test_flaky(db: Session) -> None:
    b = Builder(db)
    _stable_test_with_outage(b)
    f = build_filters(b.tenant.id, "7d")

    default = fl.FlakinessParams(min_runs=5, threshold_pct=10, last_n=20)  # outage threshold 50%
    t = b.tests(default)["T1"]
    assert (t.runs, t.flips, t.flakiness_rate, t.is_flaky) == (5, 0, 0.0, False)
    assert list(t.timeline) == [P.value] * 5
    assert fl.outage_runs_excluded(db, f, default) == 1

    # Outage exclusion off (nothing can exceed 100%): the outage now looks like flakiness.
    off = fl.FlakinessParams(min_runs=5, threshold_pct=10, last_n=20, outage_threshold_pct=100)
    t = b.tests(off)["T1"]
    assert (t.runs, t.flips, t.flakiness_rate, t.is_flaky) == (6, 2, 40.0, True)
    assert fl.outage_runs_excluded(db, f, off) == 0


def test_outage_runs_are_excluded_from_same_build_checks(db: Session) -> None:
    b = Builder(db)
    _stable_test_with_outage(b, build="1.0")  # every run on build 1.0, outage run included
    params = fl.FlakinessParams(min_runs=5, threshold_pct=50, last_n=20)
    assert b.tests(params)["T1"].same_build_flaky is False
    off = fl.FlakinessParams(min_runs=5, threshold_pct=50, last_n=20, outage_threshold_pct=100)
    assert b.tests(off)["T1"].same_build_flaky is True


def test_outage_threshold_via_query_param_and_reported_in_params(db: Session, client: TestClient) -> None:
    b = Builder(db)
    _stable_test_with_outage(b)
    q = {"tenant_id": b.tenant.id, "range": "7d"}

    body = client.get("/api/flakiness/tests", params=q).json()["data"]
    assert body["params"]["outage_threshold_pct"] == 50.0 and body["params"]["outage_runs_excluded"] == 1
    assert {t["accelq_test_id"]: t for t in body["tests"]}["T1"]["is_flaky"] is False

    body = client.get("/api/flakiness/tests", params={**q, "outage_threshold_pct": 100}).json()["data"]
    assert body["params"]["outage_runs_excluded"] == 0
    assert {t["accelq_test_id"]: t for t in body["tests"]}["T1"]["is_flaky"] is True

    summary = client.get("/api/flakiness/summary", params=q).json()["data"]
    assert summary["params"]["outage_runs_excluded"] == 1 and summary["flaky_test_count"] == 0

    # Settings change the default threshold too.
    client.put("/api/settings", params={"tenant_id": b.tenant.id}, json={"outage_fail_threshold_pct": 100})
    assert client.get("/api/flakiness/summary", params=q).json()["data"]["params"]["outage_runs_excluded"] == 0


def test_outage_runs_still_count_in_executions(db: Session, client: TestClient) -> None:
    b = Builder(db)
    _stable_test_with_outage(b)
    q = {"tenant_id": b.tenant.id, "range": "7d"}
    assert client.get("/api/executions/summary", params=q).json()["data"]["current"]["fail_count"] == 4
    top = client.get("/api/executions/top-failing-tests", params=q).json()["data"]
    assert sum(t["failures"] for t in top) == 4


def test_cache_hits_and_invalidates_on_new_sync(db: Session, client: TestClient) -> None:
    b = Builder(db)
    b.sequence("PFPFP")
    q = {"tenant_id": b.tenant.id, "range": "7d"}
    cached_paths = [
        "/api/flakiness/summary",
        "/api/flakiness/tests",
        "/api/flakiness/by-dimension",
        "/api/executions/top-failing-tests",
        "/api/executions/failure-categories",
    ]
    for path in cached_paths:
        first, second = client.get(path, params=q).json(), client.get(path, params=q).json()
        assert (first["meta"]["cached"], second["meta"]["cached"]) == (False, True), path
        assert first["data"] == second["data"], path

    # Different filters / params are different cache entries.
    assert client.get("/api/flakiness/tests", params={**q, "range": "30d"}).json()["meta"]["cached"] is False
    assert client.get("/api/flakiness/tests", params={**q, "limit": 5}).json()["meta"]["cached"] is False

    # New data arrives with a successful sync -> every cached entry for the tenant is bypassed.
    tc = db.query(TestResult).first()
    assert tc is not None
    run = b.run(b.now - timedelta(minutes=10))
    db.add(TestResult(run_id=run.id, test_case_id=tc.test_case_id, status=STATUS["F"], retry_attempt=0, raw={}))
    db.add(SyncRun(tenant_id=b.tenant.id, entity=SyncEntity.RUNS, status=SyncStatus.SUCCESS))
    db.commit()
    fresh = client.get("/api/flakiness/tests", params=q).json()
    assert fresh["meta"]["cached"] is False
    assert fresh["data"]["tests"][0]["runs"] == 6  # sees the new run

    # A failed sync does not change the cache key.
    db.add(SyncRun(tenant_id=b.tenant.id, entity=SyncEntity.RUNS, status=SyncStatus.FAILED))
    db.commit()
    assert client.get("/api/flakiness/tests", params=q).json()["meta"]["cached"] is True


def test_uncached_endpoints_report_cached_false(db: Session, client: TestClient) -> None:
    b = Builder(db)
    b.sequence("PP")
    q = {"tenant_id": b.tenant.id}
    for _ in range(2):
        assert client.get("/api/executions/summary", params=q).json()["meta"]["cached"] is False
    assert db.query(Run).count() == 2
