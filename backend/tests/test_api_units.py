"""API tests on small hand-built datasets: percentiles, regression configuration, data_source,
validation, saved views and settings."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Job, Project, Run, RunStatus, Tenant
from tests.conftest import make_tenant


def _regression_setup(db: Session, durations: list[int], nominate: bool = True) -> Tenant:
    tenant = make_tenant(db, codes=("PAY",))
    project = db.query(Project).filter(Project.tenant_id == tenant.id).one()
    job = Job(tenant_id=tenant.id, project_id=project.id, accelq_job_id="J1", job_name="Nightly", is_regression=nominate)
    other = Job(tenant_id=tenant.id, project_id=project.id, accelq_job_id="J2", job_name="Smoke", is_regression=False)
    db.add_all([job, other])
    db.flush()
    now = datetime.now(UTC)
    for i, d in enumerate(durations):
        db.add(
            Run(
                tenant_id=tenant.id, project_id=project.id, job_id=job.id, accelq_run_id=f"r{i}", scenario_name="s",
                environment="qa", browser="chrome", os="linux",
                status=RunStatus.PASSED if i % 2 == 0 else RunStatus.FAILED,
                started_at=now - timedelta(hours=len(durations) - i), duration_seconds=d, queue_seconds=i, raw={},
            )  # fmt: skip
        )
    # A slow non-regression run that must never affect regression numbers.
    db.add(
        Run(
            tenant_id=tenant.id, project_id=project.id, job_id=other.id, accelq_run_id="smoke", scenario_name="s",
            environment="qa", browser="chrome", os="linux", status=RunStatus.PASSED,
            started_at=now - timedelta(minutes=5), duration_seconds=99_999, raw={},
        )  # fmt: skip
    )
    db.commit()
    return tenant


def test_regression_p90_against_known_durations(db: Session, client: TestClient) -> None:
    durations = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    tenant = _regression_setup(db, durations)
    body = client.get("/api/regression/summary", params={"tenant_id": tenant.id, "range": "7d"}).json()
    data = body["data"]
    assert data["configured"] is True
    # percentile_cont(0.9) with linear interpolation: 90 + 0.1 * (100 - 90) = 91
    assert data["p90_duration_seconds"] == 91.0
    assert data["avg_duration_seconds"] == 55.0
    assert data["run_count"] == 10
    assert data["latest"]["duration_seconds"] == 100  # most recent regression run, not the smoke run
    assert data["queue"]["avg_queue_seconds"] == 4.5  # queue reported separately (0..9)

    passed_only = client.get(
        "/api/regression/summary", params={"tenant_id": tenant.id, "range": "7d", "pass_only": True}
    ).json()["data"]
    assert passed_only["run_count"] == 5  # 10, 30, 50, 70, 90
    assert passed_only["avg_duration_seconds"] == 50.0
    assert passed_only["p90_duration_seconds"] == pytest.approx(82.0)  # 70 + 0.6 * 20


def test_regression_not_configured(db: Session, client: TestClient) -> None:
    tenant = _regression_setup(db, [10, 20], nominate=False)
    for path in ("summary", "trend", "slowest-tests"):
        data = client.get(f"/api/regression/{path}", params={"tenant_id": tenant.id}).json()["data"]
        assert data["configured"] is False
        assert data["message"] == "Nominate a regression job in Settings"


def test_nominating_a_job_configures_regression(db: Session, client: TestClient) -> None:
    tenant = _regression_setup(db, [10, 20], nominate=False)
    job_id = db.query(Job).filter(Job.accelq_job_id == "J1").one().id
    put = client.put(f"/api/jobs/{job_id}/regression", params={"tenant_id": tenant.id}, json={"is_regression": True})
    assert put.status_code == 200 and put.json()["data"]["is_regression"] is True
    data = client.get("/api/regression/summary", params={"tenant_id": tenant.id}).json()["data"]
    assert data["configured"] is True and [j["id"] for j in data["jobs"]] == [job_id]


def test_data_source_labels(db: Session, client: TestClient) -> None:
    real = make_tenant(db, is_demo=False)
    demo = make_tenant(db, is_demo=True)
    get = lambda path, t: client.get(path, params={"tenant_id": t.id}).json()["meta"]["data_source"]  # noqa: E731
    assert get("/api/executions/summary", real) == "collected"
    assert get("/api/users/active", real) == "unconfirmed"
    assert get("/api/assets/summary", real) == "unconfirmed"
    assert get("/api/executions/summary", demo) == "demo"
    assert get("/api/users/active", demo) == "demo"
    snap = client.get("/api/snapshot", params={"tenant_id": real.id}).json()["meta"]
    assert snap["data_source"] == "collected" and snap["section_sources"]["assets_by_type"] == "unconfirmed"


def test_filter_validation(db: Session, client: TestClient) -> None:
    tenant = make_tenant(db)
    assert client.get("/api/executions/summary", params={"tenant_id": tenant.id, "range": "custom"}).status_code == 422
    bad = {"tenant_id": tenant.id, "range": "custom", "from": "2026-11-10", "to": "2026-11-01"}
    assert client.get("/api/executions/summary", params=bad).status_code == 422
    assert client.get("/api/executions/summary", params={"tenant_id": 999_999}).status_code == 404
    ok = {"tenant_id": tenant.id, "range": "custom", "from": "2026-11-01", "to": "2026-11-10"}
    applied = client.get("/api/executions/summary", params=ok).json()["meta"]["filters_applied"]
    assert applied["period"] == {"from": "2026-11-01", "to": "2026-11-10"}


def _set_keys(filters: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in filters.items() if v is not None}


def test_saved_views_crud(db: Session, client: TestClient) -> None:
    tenant = make_tenant(db)
    q = {"tenant_id": tenant.id}
    created = client.post("/api/views", params=q, json={"name": "Staging Failures", "filters": {"environments": ["staging"]}})
    assert created.status_code == 201
    assert created.json()["data"]["slug"] == "staging-failures"
    assert client.post("/api/views", params=q, json={"name": "Staging failures"}).status_code == 409
    got = client.get("/api/views/staging-failures", params=q).json()["data"]["filters"]
    assert _set_keys(got) == {"environments": ["staging"]}
    updated = client.put("/api/views/staging-failures", params=q, json={"filters": {"range": "7d"}}).json()["data"]
    assert _set_keys(updated["filters"]) == {"range": "7d"} and updated["name"] == "Staging Failures"
    # Filters use the API's param names only; legacy keys are rejected instead of silently stored.
    bad = client.post("/api/views", params=q, json={"name": "Legacy", "filters": {"days": 14, "environment": ["qa"]}})
    assert bad.status_code == 422
    assert [v["slug"] for v in client.get("/api/views", params=q).json()["data"]] == ["staging-failures"]
    assert client.delete("/api/views/staging-failures", params=q).json()["data"] == {"deleted": "staging-failures"}
    assert client.get("/api/views/staging-failures", params=q).status_code == 404


def test_settings_get_and_partial_put(db: Session, client: TestClient) -> None:
    tenant = make_tenant(db)
    q = {"tenant_id": tenant.id}
    assert client.get("/api/settings", params=q).json()["data"]["flaky_threshold_pct"] == 10.0
    after = client.put("/api/settings", params=q, json={"flaky_threshold_pct": 15, "build_version_param_key": None})
    assert after.status_code == 200
    data = after.json()["data"]
    assert data["flaky_threshold_pct"] == 15.0 and data["build_version_param_key"] is None
    assert data["flaky_min_runs"] == 5  # untouched
    assert client.put("/api/settings", params=q, json={"flaky_min_runs": 1}).status_code == 422
    assert client.put("/api/settings", params=q, json={"flaky_min_runs": None}).status_code == 422


def test_filters_applied_is_typed_and_reports_ignored(db: Session, client: TestClient) -> None:
    tenant = make_tenant(db)
    q = {"tenant_id": tenant.id, "range": "7d", "environments": ["qa"]}
    snapshot = client.get("/api/snapshot", params=q).json()["meta"]["filters_applied"]
    assert {"range", "from", "to", "compare", "environments"} <= set(snapshot["ignored"])
    assert "project_ids" not in snapshot["ignored"]
    series = client.get("/api/executions/timeseries", params=q).json()["meta"]["filters_applied"]
    assert series["ignored"] == [] and series["environments"] == ["qa"] and series["range"] == "7d"
    views = client.get("/api/views", params={"tenant_id": tenant.id}).json()["meta"]["filters_applied"]
    assert views["tenant_id"] == tenant.id and views["ignored"] == []


def test_regression_job_ids_pick_among_nominated_jobs(db: Session, client: TestClient) -> None:
    tenant = _regression_setup(db, [10, 20, 30])
    nightly = db.query(Job).filter(Job.accelq_job_id == "J1").one().id
    smoke = db.query(Job).filter(Job.accelq_job_id == "J2").one().id
    base = {"tenant_id": tenant.id, "range": "7d"}
    data = client.get("/api/regression/summary", params=base).json()["data"]
    assert [j["id"] for j in data["nominated_jobs"]] == [nightly] and data["nominated_jobs"][0]["project_name"]
    picked = client.get("/api/regression/summary", params={**base, "job_ids": [nightly]}).json()["data"]
    assert picked["run_count"] == 3 and [j["id"] for j in picked["jobs"]] == [nightly]
    # A non-nominated job never becomes a regression job; the page says nothing matches.
    other = client.get("/api/regression/summary", params={**base, "job_ids": [smoke]}).json()["data"]
    assert other["configured"] is True and other["jobs"] == [] and other["run_count"] == 0
    assert other["message"] == "No nominated regression job matches these filters"
    assert [j["id"] for j in other["nominated_jobs"]] == [nightly]
    for path in ("trend", "slowest-tests"):
        assert client.get(f"/api/regression/{path}", params={**base, "job_ids": [smoke]}).json()["data"]["configured"] is True


def test_regression_compare_returns_previous_period(db: Session, client: TestClient) -> None:
    tenant = _regression_setup(db, [10, 20])
    data = client.get("/api/regression/summary", params={"tenant_id": tenant.id, "range": "7d", "compare": True}).json()["data"]
    assert data["previous_period"] is not None
    assert data["previous"] == {
        "run_count": 0, "latest_duration_seconds": None, "avg_duration_seconds": None,
        "p90_duration_seconds": None, "avg_queue_seconds": None,
    }  # fmt: skip
    plain = client.get("/api/regression/summary", params={"tenant_id": tenant.id, "range": "7d"}).json()["data"]
    assert plain["previous"] is None


def test_regression_trend_latest_matches_summary(db: Session, client: TestClient) -> None:
    tenant = _regression_setup(db, [10, 20, 30, 40])
    params = {"tenant_id": tenant.id, "range": "7d"}
    summary = client.get("/api/regression/summary", params=params).json()["data"]
    trend = client.get("/api/regression/trend", params=params).json()["data"]
    newest = trend["points"][-1]
    assert summary["latest"]["run_id"] == newest["run_id"]
    assert summary["latest"]["duration_seconds"] == newest["duration_seconds"] == 40
    slow = client.get("/api/regression/slowest-tests", params={**params, "pass_only": True}).json()["data"]
    assert slow["configured"] is True
