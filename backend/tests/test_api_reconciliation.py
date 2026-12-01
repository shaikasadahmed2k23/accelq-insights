"""Reconciliation tests on seeded demo data: different endpoints must tell the same story."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import scripts.seed as seed
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Tenant
from tests.conftest import login


@pytest.fixture(scope="module")
def tenant_id() -> Iterator[int]:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    original = seed.RUN_COUNT
    seed.RUN_COUNT = 600  # smaller than the demo seed, same generator
    try:
        seed.main()
    finally:
        seed.RUN_COUNT = original
    with SessionLocal() as db:
        yield db.scalars(select(Tenant.id).where(Tenant.is_demo.is_(True))).one()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        login(c)
        yield c


@pytest.fixture(scope="module")
def get(client: TestClient, tenant_id: int) -> Any:
    def _get(path: str, **params: Any) -> Any:
        response = client.get(path, params={"tenant_id": tenant_id, **params})
        assert response.status_code == 200, response.text
        return response.json()

    return _get


def test_snapshot_total_equals_sum_of_projects(get: Any) -> None:
    data = get("/api/snapshot")["data"]
    assert data["all_time_total_runs"] == sum(p["all_time_total_runs"] for p in data["per_project"]) > 0
    assert data["all_time_tests_executed"] == sum(p["all_time_tests_executed"] for p in data["per_project"])
    assert data["current_status"]["projects_included"] == len(data["per_project"])
    assert data["current_status"]["last_run_total_count"] == sum(
        (p["last_run_pass_count"] or 0) + (p["last_run_fail_count"] or 0) + (p["last_run_not_run_count"] or 0)
        for p in data["per_project"]
    ) + data["current_status"]["last_run_skipped_count"]

    totals, rows = data["totals"], data["per_project"]
    assert totals["projects"] == len(rows)
    assert totals["all_time_total_runs"] == data["all_time_total_runs"]
    assert totals["all_time_tests_executed"] == data["all_time_tests_executed"]
    for total_key, row_key in (
        ("last_run_pass_count", "last_run_pass_count"),
        ("last_run_fail_count", "last_run_fail_count"),
        ("last_run_not_run_count", "last_run_not_run_count"),
        ("assets_total", "assets_total"),
    ):
        assert totals[total_key] == sum(p[row_key] or 0 for p in rows), total_key
    # A pooled rate (passes / tests), not the mean of per-project rates.
    assert totals["all_time_pass_rate"] == pytest.approx(
        100 * totals["all_time_pass_count"] / totals["all_time_tests_executed"], abs=0.01
    )
    assert totals["all_time_pass_count"] <= totals["all_time_tests_executed"]

    one = data["per_project"][0]
    narrowed = get("/api/snapshot", project_ids=[one["project_id"]])["data"]
    assert narrowed["all_time_total_runs"] == one["all_time_total_runs"]
    assert get("/api/snapshot", range="7d")["data"]["all_time_total_runs"] == data["all_time_total_runs"]  # range ignored


SUM_KEYS = ("runs", "failed_runs", "tests_executed", "pass_count", "fail_count", "skipped_count", "not_run_count")


@pytest.mark.parametrize("granularity", ["day", "week"])
@pytest.mark.parametrize("extra", [{}, {"environments": ["staging"]}, {"range": "90d"}, {"range": "quarter"}])
def test_summary_equals_sum_of_timeseries(get: Any, granularity: str, extra: dict[str, Any]) -> None:
    params = {"compare": True, **extra}
    summary = get("/api/executions/summary", **params)["data"]
    series = get("/api/executions/timeseries", granularity=granularity, **params)["data"]
    for key in SUM_KEYS:
        assert summary["current"][key] == sum(p[key] for p in series["points"]), key
        assert summary["previous"][key] == sum(p[key] for p in series["previous_points"]), key
    assert len(series["points"]) == len(series["previous_points"])


@pytest.mark.parametrize("by", ["project", "job", "environment", "browser", "os", "trigger"])
def test_breakdown_partitions_the_summary(get: Any, by: str) -> None:
    summary = get("/api/executions/summary", range="90d")["data"]["current"]
    items = get("/api/executions/breakdown", by=by, range="90d")["data"]
    for key in SUM_KEYS:
        assert sum(i[key] for i in items) == summary[key], (by, key)


def test_filters_only_narrow(get: Any) -> None:
    options = get("/api/meta/filters")["data"]
    base = get("/api/executions/summary", range="90d")["data"]["current"]
    single = {
        "project_ids": [options["projects"][0]["id"]],
        "job_ids": [options["jobs"][0]["id"]],
        "environments": [options["environments"][0]],
        "browsers": [options["browsers"][0]],
        "os": [options["os"][0]],
    }
    for name, value in single.items():
        narrowed = get("/api/executions/summary", range="90d", **{name: value})["data"]["current"]
        assert 0 < narrowed["runs"] <= base["runs"], name
        assert narrowed["tests_executed"] <= base["tests_executed"], name
        combined = get("/api/executions/summary", range="90d", **single)["data"]["current"]
        assert combined["runs"] <= narrowed["runs"], name
    # Every endpoint that takes run filters narrows too.
    runs_all = get("/api/runs", range="90d")["data"]["total"]
    runs_env = get("/api/runs", range="90d", environments=single["environments"])["data"]["total"]
    assert runs_all == base["runs"] and runs_env <= runs_all
    for path in ("/api/flakiness/tests", "/api/executions/top-failing-tests"):
        full = {t["test_case_id"] for t in _items(get(path, range="90d", limit=200)["data"])}
        part = {t["test_case_id"] for t in _items(get(path, range="90d", limit=200, **single)["data"])}
        assert part <= full, path


def _items(data: Any) -> list[dict[str, Any]]:
    return data["tests"] if isinstance(data, dict) else data


def test_test_level_endpoints_reconcile_with_run_counts(get: Any) -> None:
    summary = get("/api/executions/summary", range="90d")["data"]["current"]
    categories = get("/api/executions/failure-categories", range="90d")["data"]
    assert sum(c["failures"] for c in categories) == summary["fail_count"]
    top = get("/api/executions/top-failing-tests", range="90d", limit=200)["data"]
    assert sum(t["failures"] for t in top) == summary["fail_count"]


def test_compare_returns_previous_period_of_equal_length(get: Any) -> None:
    for range_key in ("7d", "30d", "90d", "quarter"):
        body = get("/api/executions/summary", range=range_key, compare=True)
        applied = body["meta"]["filters_applied"]
        cur, prev = applied["period"], applied["previous_period"]
        cur_days = (date.fromisoformat(cur["to"]) - date.fromisoformat(cur["from"])).days
        prev_days = (date.fromisoformat(prev["to"]) - date.fromisoformat(prev["from"])).days
        assert cur_days == prev_days, range_key
        assert date.fromisoformat(prev["to"]) + timedelta(days=1) == date.fromisoformat(cur["from"])  # adjacent
        # The previous totals equal a plain query over those exact dates.
        direct = get("/api/executions/summary", range="custom", **{"from": prev["from"], "to": prev["to"]})["data"]
        assert body["data"]["previous"] == direct["current"], range_key
        assert body["data"]["delta"]["runs"] == body["data"]["current"]["runs"] - body["data"]["previous"]["runs"]


def test_flakiness_summary_consistent_with_tests(get: Any) -> None:
    summary = get("/api/flakiness/summary", range="90d")["data"]
    tests = get("/api/flakiness/tests", range="90d", limit=200)["data"]["tests"]
    confident = [t for t in tests if not t["low_confidence"]]
    assert summary["tests_evaluated"] == len(confident)
    assert summary["flaky_test_count"] == sum(t["is_flaky"] for t in confident)
    assert sum(p["tests_evaluated"] for p in summary["per_project"]) == summary["tests_evaluated"]
    for t in tests:
        # The squares that count are the non-outage pass/fail ones; the rest are shown for context.
        counted = [e for e in t["timeline"] if not e["is_outage"] and e["status"] in ("pass", "fail")]
        assert len(counted) == t["runs"] <= summary["params"]["last_n"]
        times = [e["started_at"] for e in t["timeline"]]
        assert times == sorted(times)  # oldest -> newest
        flips = sum(a["status"] != b["status"] for a, b in zip(counted, counted[1:], strict=False))
        assert flips == t["flips"]
    assert summary["flaky_test_count"] > 0 and summary["rerun_to_pass_rate"] is not None


def test_every_dashboard_endpoint_uses_the_envelope(get: Any) -> None:
    from scripts.bench_api import ENDPOINTS

    ids = {
        "run_id": get("/api/runs", page_size=1)["data"]["items"][0]["id"],
        "user_id": get("/api/users/leaderboard", limit=1)["data"][0]["user_id"],
        "view_slug": get("/api/views")["data"][0]["slug"],
    }
    for template in ENDPOINTS:
        body = get(template.format(**ids))
        assert set(body) == {"data", "meta"}, template
        assert body["meta"]["data_source"] == "demo", template


@pytest.mark.parametrize("extra", [{}, {"range": "7d", "environments": ["staging"]}])
def test_kpi_runs_equal_timeseries_and_runs_table(get: Any, extra: dict[str, Any]) -> None:
    kpi = get("/api/executions/summary", **extra)["data"]["current"]["runs"]
    series = sum(p["runs"] for p in get("/api/executions/timeseries", **extra)["data"]["points"])
    table = get("/api/runs", page_size=1, **extra)["data"]["total"]
    assert kpi == series == table


def test_runs_drill_down_from_top_failing_test(get: Any) -> None:
    top = get("/api/executions/top-failing-tests", range="90d", limit=3)["data"]
    assert top and all(t["project_name"] for t in top)
    for test in top:
        page = get("/api/runs", range="90d", test_case_id=test["test_case_id"], test_status="fail", page_size=200)["data"]
        assert page["total"] == test["failures"]
        detail = get(f"/api/runs/{page['items'][0]['id']}")["data"]
        finals = [r for r in detail["test_results"] if r["test_case_id"] == test["test_case_id"] and r["is_final_attempt"]]
        assert [r["status"] for r in finals] == ["fail"]
    executed = get("/api/runs", range="90d", test_case_id=top[0]["test_case_id"])["data"]["total"]
    assert executed >= top[0]["failures"]


def test_runs_sort_keys_all_work(get: Any) -> None:
    for key in ("project", "-job", "scenario", "environment", "platform", "-status", "pass_count", "not_run_count"):
        assert get("/api/runs", sort=key, page_size=5)["data"]["sort"] == key


def test_filter_options_and_snapshot_use_canonical_browser_names(get: Any) -> None:
    options = get("/api/meta/filters")["data"]
    assert "Chrome" in options["browsers"] and "chrome" not in options["browsers"]
    assert options["trigger_sources"]


def test_flakiness_timeline_links_to_runs_and_flags_outages(get: Any) -> None:
    data = get("/api/flakiness/tests", range="90d", outage_threshold_pct=20)["data"]
    entries = [e for t in data["tests"] for e in t["timeline"]]
    assert entries and {"run_id", "started_at", "status", "is_outage", "build_version"} <= set(entries[0])
    assert data["params"]["outage_runs_excluded"] > 0
    run = get(f"/api/runs/{entries[-1]['run_id']}")["data"]
    assert run["started_at"].startswith(entries[-1]["started_at"][:16])


def test_flakiness_hour_of_day_uses_time_zone(get: Any, client: TestClient, tenant_id: int) -> None:
    utc = get("/api/flakiness/by-dimension", by="hour_of_day", range="90d")["data"]
    ist = get("/api/flakiness/by-dimension", by="hour_of_day", range="90d", tz="Asia/Kolkata")["data"]
    assert ist["tz"] == "Asia/Kolkata" and utc["tz"] == "Etc/UTC"
    assert sum(i["results"] for i in utc["items"]) == sum(i["results"] for i in ist["items"])
    assert utc["items"] != ist["items"]  # +05:30 moves results into different hours
    # A legacy alias is resolved to its canonical zone before it reaches Postgres.
    alias = get("/api/flakiness/by-dimension", by="hour_of_day", range="90d", tz="Asia/Calcutta")["data"]
    assert alias["tz"] == "Asia/Kolkata" and alias["items"] == ist["items"]
    # A DST zone works and keeps every result.
    ny = get("/api/flakiness/by-dimension", by="hour_of_day", range="90d", tz="America/New_York")["data"]
    assert ny["tz"] == "America/New_York"
    assert sum(i["results"] for i in ny["items"]) == sum(i["results"] for i in utc["items"])
    bad = client.get("/api/flakiness/by-dimension", params={"tenant_id": tenant_id, "by": "hour_of_day", "tz": "Mars/Base"})
    assert bad.status_code == 422


def test_flakiness_per_project_sums_to_overall(get: Any) -> None:
    s = get("/api/flakiness/summary", range="30d")["data"]
    assert s["per_project"] and sum(p["flaky_test_count"] for p in s["per_project"]) == s["flaky_test_count"]


def test_flakiness_only_flaky_matches_kpi(get: Any) -> None:
    s = get("/api/flakiness/summary", range="90d")["data"]
    rows = get("/api/flakiness/tests", range="90d", only_flaky=True, limit=200)["data"]["tests"]
    assert all(t["is_flaky"] for t in rows)
    assert sum(not t["low_confidence"] for t in rows) == s["flaky_test_count"]
    assert rows == sorted(rows, key=lambda t: t["low_confidence"])  # confident first


def test_users_summary_matches_active_series_and_dormant(get: Any) -> None:
    summary = get("/api/users/summary", range="30d")["data"]
    # as_of is the last complete day (today is still in progress).
    last = next(p for p in get("/api/users/active", range="30d")["data"] if p["day"] == summary["as_of"])
    assert summary["as_of"] < date.today().isoformat()
    assert (summary["dau"], summary["wau"], summary["mau"]) == (last["dau"], last["wau"], last["mau"])
    assert summary["as_of"] == last["day"]
    assert summary["licence_utilisation_pct"] == round(100 * summary["mau"] / summary["total_users"], 2)
    for days in (14, 30, 60):
        dormant = get("/api/users/dormant", days=days)["data"]["users"]
        assert get("/api/users/summary", dormant_days=days)["data"]["dormant_users"] == len(dormant)
    never = get("/api/users/dormant", days=30, never_active_only=True)["data"]["users"]
    assert never and all(u["never_active"] and u["last_active_at"] is None for u in never)


def test_heatmap_total_equals_sum_of_cells(get: Any) -> None:
    for types in ([], ["create"], ["edit"], ["execute"]):
        data = get("/api/users/heatmap", range="90d", activity_type=types)["data"]
        assert data["total_events"] == sum(c["count"] for c in data["cells"]) > 0


def test_user_activity_series_matches_leaderboard(get: Any) -> None:
    board = get("/api/users/leaderboard", range="30d", limit=200)["data"]
    top = board[0]
    assert top["tests_created"] <= top["creates"] and top["jobs_triggered"] <= top["executes"]
    series = get(f"/api/users/{top['user_id']}/activity", range="30d")["data"]
    assert sum(p["total"] for p in series["points"]) == top["total_events"]
    assert sum(p["by_type"]["execute"] for p in series["points"]) == top["executes"]
    weekly = get(f"/api/users/{top['user_id']}/activity", range="30d", granularity="week")["data"]
    assert sum(p["total"] for p in weekly["points"]) == top["total_events"]
    detail = get(f"/api/users/{top['user_id']}", range="30d")["data"]
    assert detail["runs_triggered"] == top["executes"]
    assert all(r["job_id"] is not None for r in detail["recent_runs_triggered"])


def test_asset_totals_reconcile(get: Any) -> None:
    summary = get("/api/assets/summary", range="90d")["data"]
    assert summary["total_active"] == sum(summary["active_by_type"].values())
    for granularity in ("month", "week"):
        cumulative = get("/api/assets/timeseries", range="90d", mode="cumulative", granularity=granularity)["data"]["points"]
        assert cumulative[-1]["total"] == summary["total_active"], granularity
        assert cumulative[-1]["by_type"] == summary["active_by_type"], granularity
    weekly = get("/api/assets/timeseries", range="90d", mode="monthly", granularity="week")["data"]["points"]
    monthly = get("/api/assets/timeseries", range="90d", mode="monthly")["data"]["points"]
    assert sum(p["total"] for p in weekly) == sum(p["total"] for p in monthly)
    stale = get("/api/assets/stale", days=summary["stale_days"])["data"]
    assert stale["total_stale"] == sum(summary["stale_by_type"].values())


def test_stale_assets_paginate_and_sort(get: Any) -> None:
    first = get("/api/assets/stale", days=30, limit=25, page=1)["data"]
    second = get("/api/assets/stale", days=30, limit=25, page=2)["data"]
    assert not {i["id"] for i in first["items"]} & {i["id"] for i in second["items"]}
    assert first["total_stale"] == second["total_stale"] > 50
    for sort in ("last_executed", "-last_executed", "name", "-name", "type", "-type", "project", "-project", "created_by", "-created_by"):
        items = get("/api/assets/stale", days=30, limit=50, sort=sort)["data"]["items"]
        assert len(items) == 50, sort
    # Postgres collation decides the order; ascending must be exactly descending reversed.
    total = first["total_stale"]
    assert total <= 500
    asc = [i["name"] for i in get("/api/assets/stale", days=30, limit=500, sort="name")["data"]["items"]]
    desc = [i["name"] for i in get("/api/assets/stale", days=30, limit=500, sort="-name")["data"]["items"]]
    assert len(asc) == total and asc == desc[::-1]


def test_velocity_per_person(get: Any) -> None:
    v = get("/api/assets/velocity", range="90d", sprint_days=14)["data"]
    full = [s for s in v["sprints"] if not s["partial"]]
    assert full and all(s["per_person"] == round(s["total"] / s["creators"], 2) for s in full if s["creators"])
    assert v["avg_per_person_per_sprint"] == round(sum(s["per_person"] or 0 for s in full) / len(full), 2)
    maint = get("/api/assets/maintenance", range="90d")["data"]
    assert maint["self_healing_available"] is False


def test_partial_buckets_flag_the_period_in_progress(get: Any) -> None:
    today = date.today().isoformat()
    ts = get("/api/executions/timeseries", range="7d")["data"]["points"]
    assert ts[-1]["partial"] is True and ts[-1]["bucket_start"].startswith(today)
    assert not any(p["partial"] for p in ts[:-1])
    active = get("/api/users/active", range="7d")["data"]
    assert active[-1]["partial"] is True and not any(p["partial"] for p in active[:-1])
    monthly = get("/api/assets/timeseries", range="90d", mode="monthly")["data"]["points"]
    assert monthly[-1]["partial"] is True  # this month is still running
    velocity = get("/api/assets/velocity", range="90d", sprint_days=14)["data"]["sprints"]
    assert velocity[-1]["partial"] is True  # the newest sprint is still running
    full = [s["per_person"] or 0 for s in velocity if not s["partial"]]
    assert get("/api/assets/velocity", range="90d", sprint_days=14)["data"]["avg_per_person_per_sprint"] == round(sum(full) / len(full), 2)


def test_rerun_to_pass_reports_outage_retries(get: Any) -> None:
    s = get("/api/flakiness/summary", range="30d")["data"]
    assert s["outage_retries_excluded"] > 0
    assert s["rerun_to_pass_rate"] == round(100 * s["retries_passed"] / s["retried_failures"], 2)
