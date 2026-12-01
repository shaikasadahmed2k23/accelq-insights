"""Flakiness definitions, checked against hand-written status sequences stored in Postgres (the
SQL implementation is the one under test)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.analytics import flakiness as fl
from app.api.filters import build_filters
from app.models import Project, Run, RunStatus, Tenant, TestCase, TestResult, TestResultStatus
from tests.conftest import make_tenant

STATUS = {"P": TestResultStatus.PASS, "F": TestResultStatus.FAIL, "N": TestResultStatus.NOT_RUN}
PARAMS = fl.FlakinessParams(min_runs=5, threshold_pct=10, last_n=20)


class Builder:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.tenant: Tenant = make_tenant(db, codes=("PAY",))
        self.project = db.query(Project).filter(Project.tenant_id == self.tenant.id).one()
        self.now = datetime.now(UTC)
        self._run_seq = 0

    def test_case(self, code: str) -> TestCase:
        tc = TestCase(tenant_id=self.tenant.id, project_id=self.project.id, accelq_test_id=code, name=code)
        self.db.add(tc)
        self.db.flush()
        return tc

    def run(self, started_at: datetime, build: str | None = None) -> Run:
        self._run_seq += 1
        run = Run(
            tenant_id=self.tenant.id, project_id=self.project.id, accelq_run_id=f"r{self._run_seq}",
            scenario_name="s", environment="qa", browser="chrome", os="linux", status=RunStatus.PASSED,
            started_at=started_at, build_version=build, raw={},
        )  # fmt: skip
        self.db.add(run)
        self.db.flush()
        return run

    def sequence(self, statuses: str, code: str = "T1", builds: list[str | None] | None = None) -> TestCase:
        """One run per status, oldest first, one hour apart, ending an hour ago."""
        tc = self.test_case(code)
        for i, s in enumerate(statuses):
            run = self.run(self.now - timedelta(hours=len(statuses) - i), builds[i] if builds else None)
            self.db.add(TestResult(run_id=run.id, test_case_id=tc.id, status=STATUS[s], retry_attempt=0, raw={}))
        self.db.commit()
        return tc

    def tests(self, params: fl.FlakinessParams = PARAMS) -> dict[str, Any]:
        rows = fl.top_tests(self.db, build_filters(self.tenant.id, "7d"), params, 100)
        return {r.accelq_test_id: r for r in rows}


@pytest.fixture
def b(db: Session) -> Builder:
    return Builder(db)


@pytest.mark.parametrize(
    ("sequence", "expected_rate", "expected_flips"),
    [("PPPPP", 0.0, 0), ("PFPFP", 100.0, 4), ("PPPPF", 25.0, 1), ("FFFFF", 0.0, 0), ("PPFFPP", 40.0, 2)],
)
def test_flakiness_rate_from_sequence(b: Builder, sequence: str, expected_rate: float, expected_flips: int) -> None:
    b.sequence(sequence)
    t = b.tests()["T1"]
    assert t.flakiness_rate == pytest.approx(expected_rate)
    assert t.flips == expected_flips
    assert t.runs == len(sequence)
    assert list(t.timeline) == [STATUS[s].value for s in sequence]  # oldest -> newest
    assert t.low_confidence is False


def test_below_min_runs_is_low_confidence_and_excluded_from_overall(b: Builder) -> None:
    b.sequence("PFP", code="SHORT")  # 100% flip rate but only 3 runs
    b.sequence("PPPPPPPPPF", code="LONG")  # 1 flip / 9 transitions
    tests = b.tests()
    assert tests["SHORT"].low_confidence is True
    assert tests["LONG"].low_confidence is False

    s = fl.summary(b.db, build_filters(b.tenant.id, "7d"), PARAMS)
    assert s["overall"].evaluated == 1 and s["overall"].low_conf == 1
    assert s["overall"].rate == pytest.approx(100 / 9)  # SHORT does not pull the rate up


def test_only_last_n_results_count(b: Builder) -> None:
    b.sequence("PFPFPFPFPF" + "P" * 20)
    t = b.tests()["T1"]
    assert t.runs == 20 and t.flips == 0 and t.flakiness_rate == 0.0
    t5 = b.tests(fl.FlakinessParams(min_runs=5, threshold_pct=10, last_n=25))["T1"]
    assert t5.runs == 25 and t5.flips == 5  # ...F, P, F, P, F | P... -> 4 flips inside + 1 into the P streak


def test_not_run_and_skipped_are_ignored(b: Builder) -> None:
    b.sequence("PNPNP")
    t = b.tests()["T1"]
    assert t.runs == 3 and t.flips == 0


def test_same_build_pass_and_fail_is_flaky_even_below_threshold(b: Builder) -> None:
    params = fl.FlakinessParams(min_runs=5, threshold_pct=50, last_n=20)
    b.sequence("PPPPF", code="SAME", builds=["1.0", "1.0", "1.1", "1.2", "1.2"])
    b.sequence("PPPPF", code="DIFF", builds=["1.0", "1.0", "1.1", "1.2", "1.3"])
    tests = b.tests(params)
    assert tests["SAME"].flakiness_rate == 25.0 and tests["SAME"].same_build_flaky and tests["SAME"].is_flaky
    assert tests["DIFF"].flakiness_rate == 25.0 and not tests["DIFF"].same_build_flaky and not tests["DIFF"].is_flaky


def test_threshold_decides_is_flaky(b: Builder) -> None:
    b.sequence("PPPPF")  # 25%
    assert b.tests(fl.FlakinessParams(5, 25, 20))["T1"].is_flaky is True
    assert b.tests(fl.FlakinessParams(5, 25.01, 20))["T1"].is_flaky is False


def test_final_attempt_is_used_for_the_sequence(b: Builder) -> None:
    tc = b.sequence("PPPP")
    run = b.run(b.now - timedelta(minutes=30))
    b.db.add_all([
        TestResult(run_id=run.id, test_case_id=tc.id, status=TestResultStatus.FAIL, retry_attempt=0, raw={}),
        TestResult(run_id=run.id, test_case_id=tc.id, status=TestResultStatus.PASS, retry_attempt=1, raw={}),
    ])  # fmt: skip
    b.db.commit()
    t = b.tests()["T1"]
    assert t.runs == 5 and t.flips == 0  # the retried run counts as its final attempt: pass


def test_rerun_to_pass_rate(b: Builder) -> None:
    """A: F->P   B: F->F   C: F (never retried)   D: F->F->P
    Failed attempts that were retried: A0, B0, D0, D1 = 4 (B1 and C0 have no later attempt).
    Of those, later passed in the same run: A0, D0, D1 = 3  ->  75%."""
    run = b.run(b.now - timedelta(hours=1))
    attempts = {"A": "FP", "B": "FF", "C": "F", "D": "FFP"}
    for code, seq in attempts.items():
        tc = b.test_case(code)
        for attempt, s in enumerate(seq):
            b.db.add(TestResult(run_id=run.id, test_case_id=tc.id, status=STATUS[s], retry_attempt=attempt, raw={}))
    b.db.commit()
    retried, passed, outage = fl.rerun_to_pass(b.db, build_filters(b.tenant.id, "7d"), PARAMS)
    assert (retried, passed, outage) == (4, 3, 0)


def test_rerun_to_pass_excludes_outage_runs(b: Builder) -> None:
    """The same F->P retry inside an outage run (3 of 4 tests failed, > 50%) is left out and counted
    separately; a normal run's retries still count."""
    normal = b.run(b.now - timedelta(hours=2))
    outage = b.run(b.now - timedelta(hours=1))
    outage.total_test_count, outage.fail_count = 4, 3
    tc = b.test_case("A")
    for run in (normal, outage):
        b.db.add(TestResult(run_id=run.id, test_case_id=tc.id, status=STATUS["F"], retry_attempt=0, raw={}))
        b.db.add(TestResult(run_id=run.id, test_case_id=tc.id, status=STATUS["P"], retry_attempt=1, raw={}))
    b.db.commit()
    assert fl.rerun_to_pass(b.db, build_filters(b.tenant.id, "7d"), PARAMS) == (1, 1, 1)
    # A higher outage threshold no longer treats the run as an outage.
    lenient = fl.FlakinessParams(min_runs=5, threshold_pct=10, last_n=20, outage_threshold_pct=80)
    assert fl.rerun_to_pass(b.db, build_filters(b.tenant.id, "7d"), lenient) == (2, 2, 0)
