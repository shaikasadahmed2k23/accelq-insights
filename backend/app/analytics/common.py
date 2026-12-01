from __future__ import annotations

from typing import Any

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import aliased

from app.models import TestResult


def final_attempts_from(runs: Any) -> Select[Any]:
    """Final attempt of each test case in each run of `runs` (a CTE/subquery with an `id`
    column; its other columns are passed through).

    Written as an anti-join ("no later attempt exists") instead of DISTINCT ON: with the covering
    index ix_test_results_final_attempt it runs as an index-only merge anti-join and never sorts
    or touches the wide heap rows (raw JSONB).
    """
    later = aliased(TestResult, name="later_attempt")
    passthrough = [c for c in runs.c if c.name != "id"]
    return (
        select(
            TestResult.run_id,
            TestResult.test_case_id,
            TestResult.status,
            TestResult.failure_category,
            TestResult.duration_seconds,
            *passthrough,
        )
        .join(runs, runs.c.id == TestResult.run_id)
        .where(
            ~exists().where(
                later.run_id == TestResult.run_id,
                later.test_case_id == TestResult.test_case_id,
                later.retry_attempt > TestResult.retry_attempt,
            )
        )
    )
