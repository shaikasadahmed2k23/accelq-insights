"""Flakiness analytics. Every number is computed in SQL with window functions.

Definitions
-----------
Input: each test's FINAL attempt in each run matching the dashboard filters (retries collapsed),
keeping only results that are pass or fail (not_run / skipped carry no signal). The final attempt
is used deliberately: retries are measured separately by rerun_to_pass_rate.

For each test, take its last N results (N = flaky_last_n_runs) ordered by run start time:

* runs            = number of those results (<= N)
* flips           = number of positions where the status differs from the previous one
* flakiness_rate  = flips / (runs - 1) * 100.  PPPPP -> 0%, PFPFP -> 100%, PPPPF -> 25%.
                    NULL when runs < 2.
* same_build_flaky = when build_version is present, the test both passed and failed on the same
                    build_version within those N results. Code did not change, the outcome did.
* low_confidence  = runs < flaky_min_runs. These tests are returned but clearly marked, and they
                    are EXCLUDED from the overall and per-project rates and from flaky_test_count.
* is_flaky        = flakiness_rate >= flaky_threshold_pct OR same_build_flaky.

Environment outages: a run where more than outage_fail_threshold_pct of its tests failed
(fail_count / total_test_count * 100 > threshold) is treated as an outage and left out of every
sequence above, so an outage can't make a stable test look flaky. Outage runs still count
everywhere else (executions, top failing tests); their number is reported as outage_runs_excluded.

Overall / per-project flakiness rate is pooled: sum(flips) / sum(runs - 1) over confident tests,
so tests with more history weigh more than a test seen twice.

rerun_to_pass_rate = failed attempts that later passed on a retry in the same run
                     / failed attempts that were retried (a later attempt exists) * 100.
                     Counts every attempt, not only final ones, and leaves out outage runs (same
                     rule as above); those retries are reported as outage_retries_excluded.

By dimension (environment, browser, hour_of_day in the viewer's time zone): each test's sequence is split per dimension
value over the whole selected range (not the last N), flips are counted within each
(test, value) sequence, and sequences shorter than flaky_min_runs are excluded.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Float, Integer, String, and_, case, cast, extract, func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.analytics.common import final_attempts_from
from app.api.filters import Filters, apply_run_filters
from app.models import AppSettings, Project, Run, TestCase, TestResult, TestResultStatus

PASS, FAIL = TestResultStatus.PASS, TestResultStatus.FAIL
Dimension = Literal["environment", "browser", "hour_of_day"]


@dataclass(frozen=True)
class FlakinessParams:
    min_runs: int
    threshold_pct: float
    last_n: int
    outage_threshold_pct: float = 50.0


def resolve_params(
    db: Session,
    tenant_id: int,
    min_runs: int | None,
    threshold_pct: float | None,
    last_n: int | None,
    outage_threshold_pct: float | None = None,
) -> FlakinessParams:
    """Tenant app_settings, each overridable per request."""
    s = db.scalars(select(AppSettings).where(AppSettings.tenant_id == tenant_id)).one_or_none()
    return FlakinessParams(
        min_runs=min_runs if min_runs is not None else (s.flaky_min_runs if s else 5),
        threshold_pct=float(threshold_pct if threshold_pct is not None else (s.flaky_threshold_pct if s else 10)),
        last_n=last_n if last_n is not None else (s.flaky_last_n_runs if s else 20),
        outage_threshold_pct=float(
            outage_threshold_pct if outage_threshold_pct is not None else (s.outage_fail_threshold_pct if s else 50)
        ),
    )


def is_outage(p: FlakinessParams) -> Any:
    """SQL predicate on runs: more than outage_threshold_pct of the run's tests failed."""
    return and_(Run.total_test_count > 0, Run.fail_count * 100.0 > Run.total_test_count * p.outage_threshold_pct)


def outage_runs_excluded(db: Session, f: Filters, p: FlakinessParams) -> int:
    return db.scalar(apply_run_filters(select(func.count(Run.id)), f).where(is_outage(p))) or 0


def _final_results(f: Filters, p: FlakinessParams) -> Any:
    """Final attempt per (run, test) for the filtered non-outage runs, pass/fail only."""
    runs = (
        apply_run_filters(select(Run.id, Run.started_at, Run.build_version, Run.environment, Run.browser), f)
        .where(~is_outage(p))
        .cte("flaky_runs")
    )
    return final_attempts_from(runs).where(TestResult.status.in_([PASS, FAIL])).cte("final_results")


def per_test_stats(f: Filters, p: FlakinessParams) -> Any:
    """One row per test: runs, flips, failures, flakiness_rate, same_build_flaky, low_confidence,
    is_flaky, timeline (oldest -> newest)."""
    final = _final_results(f, p)
    # One window pass, newest first: rn = recency rank, and lead() = the result just BEFORE this
    # one in time. A flip between rank k and k+1 is inside the last N only when k+1 <= N, so the
    # chronologically first of the N rows gets prev = NULL.
    newest_first = {
        "partition_by": final.c.test_case_id,
        "order_by": (final.c.started_at.desc(), final.c.run_id.desc()),
    }
    ranked = select(
        final,
        func.row_number().over(**newest_first).label("rn"),
        func.lead(final.c.status).over(**newest_first).label("older_status"),
    ).subquery("ranked")
    last_n = (
        select(ranked, case((ranked.c.rn < p.last_n, ranked.c.older_status), else_=None).label("prev"))
        .where(ranked.c.rn <= p.last_n)
        .cte("last_n")
    )
    same_build = (
        select(last_n.c.test_case_id)
        .where(last_n.c.build_version.is_not(None))
        .group_by(last_n.c.test_case_id, last_n.c.build_version)
        .having(func.count(func.distinct(last_n.c.status)) > 1)
        .distinct()
        .subquery("same_build")
    )
    counts = (
        select(
            last_n.c.test_case_id,
            func.count().label("runs"),
            func.count().filter(and_(last_n.c.prev.is_not(None), last_n.c.status != last_n.c.prev)).label("flips"),
            func.count().filter(last_n.c.status == FAIL).label("failures"),
            func.array_agg(
                aggregate_order_by(cast(last_n.c.status, String), last_n.c.started_at, last_n.c.run_id)
            ).label("timeline"),
            func.min(last_n.c.started_at).label("window_start"),
        )
        .group_by(last_n.c.test_case_id)
        .subquery("counts")
    )
    flake_rate = case(
        (counts.c.runs > 1, cast(counts.c.flips, Float) * 100.0 / (counts.c.runs - 1)), else_=None
    )
    same = same_build.c.test_case_id.is_not(None)  # computed once via LEFT JOIN, not a per-row subplan
    return (
        select(
            counts.c.test_case_id,
            counts.c.runs,
            counts.c.flips,
            counts.c.failures,
            counts.c.timeline,
            counts.c.window_start,
            flake_rate.label("flakiness_rate"),
            same.label("same_build_flaky"),
            (counts.c.runs < p.min_runs).label("low_confidence"),
            or_(func.coalesce(flake_rate, 0) >= p.threshold_pct, same).label("is_flaky"),
        )
        .outerjoin(same_build, same_build.c.test_case_id == counts.c.test_case_id)
        .subquery("per_test")
    )


def rerun_to_pass(db: Session, f: Filters, p: FlakinessParams) -> tuple[int, int, int]:
    """(failed attempts that were retried, of those that later passed in the same run, retried
    failures left out because their run was an outage). Outage runs are excluded with the same rule
    as the flakiness sequences: a broken environment says nothing about whether a retry helps."""
    runs = apply_run_filters(select(Run.id, is_outage(p).label("outage")), f).subquery("rtp_runs")
    window = {"partition_by": (TestResult.run_id, TestResult.test_case_id), "order_by": TestResult.retry_attempt}
    attempts = (
        select(
            TestResult.status,
            runs.c.outage,
            func.lead(TestResult.retry_attempt).over(**window).label("next_attempt"),
            func.bool_or(TestResult.status == PASS).over(**window, rows=(1, None)).label("passed_later"),
        )
        .join(runs, runs.c.id == TestResult.run_id)
        .subquery("attempts")
    )
    retried = and_(attempts.c.status == FAIL, attempts.c.next_attempt.is_not(None))
    normal = attempts.c.outage.is_(False)
    row = db.execute(
        select(
            func.count().filter(retried, normal),
            func.count().filter(attempts.c.status == FAIL, attempts.c.passed_later.is_(True), normal),
            func.count().filter(retried, attempts.c.outage.is_(True)),
        )
    ).one()
    return int(row[0]), int(row[1]), int(row[2])


def _pooled_rate(stats: Any) -> Any:
    confident = stats.c.low_confidence.is_(False)
    return (
        cast(func.sum(stats.c.flips).filter(confident), Float)
        * 100.0
        / func.nullif(func.sum(stats.c.runs - 1).filter(confident), 0)
    )


def summary(db: Session, f: Filters, p: FlakinessParams) -> dict[str, Any]:
    """Overall + per-project in one pass: GROUP BY ROLLUP(project) adds the overall row (id NULL)."""
    stats = per_test_stats(f, p)
    confident = stats.c.low_confidence.is_(False)
    rows = db.execute(
        select(
            Project.id,
            func.max(Project.project_code).label("project_code"),
            func.max(Project.name).label("name"),
            _pooled_rate(stats).label("rate"),
            func.count().filter(and_(confident, stats.c.is_flaky)).label("flaky"),
            func.count().filter(confident).label("evaluated"),
            func.count().filter(stats.c.low_confidence).label("low_conf"),
        )
        .select_from(stats)
        .join(TestCase, TestCase.id == stats.c.test_case_id)
        .join(Project, Project.id == TestCase.project_id)
        .group_by(func.rollup(Project.id))
        .order_by(Project.id.nulls_first())
    ).all()
    overall = next((r for r in rows if r.id is None), None)
    retried, passed_later, outage_retries = rerun_to_pass(db, f, p)
    return {
        "overall": overall,
        "per_project": sorted((r for r in rows if r.id is not None), key=lambda r: r.name),
        "retried_failures": retried,
        "retries_passed": passed_later,
        "outage_retries_excluded": outage_retries,
    }


def top_tests(db: Session, f: Filters, p: FlakinessParams, limit: int, only_flaky: bool = False) -> list[Any]:
    """Confident tests first, then by flakiness rate; low-confidence tests are still listed.
    only_flaky keeps tests above the threshold (or same-build flaky), confident or not."""
    stats = per_test_stats(f, p)
    stmt = (
        select(stats, TestCase.accelq_test_id, TestCase.name, TestCase.project_id, Project.project_code, Project.name.label("project_name"))
        .join(TestCase, TestCase.id == stats.c.test_case_id)
        .join(Project, Project.id == TestCase.project_id)
    )
    if only_flaky:
        stmt = stmt.where(stats.c.is_flaky.is_(True))
    return list(
        db.execute(
            stmt.order_by(
                stats.c.low_confidence,
                stats.c.is_flaky.desc(),
                stats.c.flakiness_rate.desc().nulls_last(),
                stats.c.runs.desc(),
                stats.c.test_case_id,
            )
            .limit(limit)
        ).all()
    )


def timelines(db: Session, f: Filters, p: FlakinessParams, windows: dict[int, datetime]) -> dict[int, list[Any]]:
    """Display timeline per test: every final attempt (any status, outage runs included and
    flagged) from the start of that test's last-N window up to now, oldest -> newest. The squares
    that count towards the rate are exactly the non-outage pass/fail ones."""
    if not windows:
        return {}
    runs = apply_run_filters(
        select(Run.id, Run.started_at, Run.build_version, is_outage(p).label("is_outage")), f
    ).cte("timeline_runs")
    final = final_attempts_from(runs).where(TestResult.test_case_id.in_(list(windows))).subquery("timeline")
    rows = db.execute(
        select(final)
        .where(final.c.started_at >= min(windows.values()))
        .order_by(final.c.test_case_id, final.c.started_at, final.c.run_id)
    ).all()
    out: dict[int, list[Any]] = defaultdict(list)
    for r in rows:
        if r.started_at >= windows[r.test_case_id]:
            out[r.test_case_id].append(r)
    return out


def by_dimension(db: Session, f: Filters, p: FlakinessParams, by: Dimension, tz: str = "UTC") -> list[Any]:
    """hour_of_day buckets use `tz`, a canonical IANA name (the route resolves aliases)."""
    final = _final_results(f, p)
    dim = {
        "environment": final.c.environment,
        "browser": final.c.browser,
        "hour_of_day": cast(cast(extract("hour", func.timezone(tz, final.c.started_at)), Integer), String),
    }[by]
    seq = select(
        final.c.test_case_id,
        dim.label("dim"),
        final.c.status,
        func.lag(final.c.status)
        .over(partition_by=(final.c.test_case_id, dim), order_by=(final.c.started_at, final.c.run_id))
        .label("prev"),
    ).subquery("seq")
    per = (
        select(
            seq.c.dim,
            seq.c.test_case_id,
            func.count().label("runs"),
            func.count().filter(and_(seq.c.prev.is_not(None), seq.c.status != seq.c.prev)).label("flips"),
            func.count().filter(seq.c.status == FAIL).label("failures"),
        )
        .group_by(seq.c.dim, seq.c.test_case_id)
        .subquery("per")
    )
    enough = per.c.runs >= p.min_runs
    return list(
        db.execute(
            select(
                per.c.dim,
                func.count().filter(enough).label("tests_evaluated"),
                func.coalesce(func.sum(per.c.runs), 0).label("results"),
                func.coalesce(func.sum(per.c.failures), 0).label("failures"),
                (
                    cast(func.sum(per.c.flips).filter(enough), Float)
                    * 100.0
                    / func.nullif(func.sum(per.c.runs - 1).filter(enough), 0)
                ).label("rate"),
            )
            .group_by(per.c.dim)
            .order_by(per.c.dim if by != "hour_of_day" else cast(per.c.dim, Integer))
        ).all()
    )
