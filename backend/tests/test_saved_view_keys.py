"""Seeded saved views must restore cleanly: every filter key is an API filter param AND a key the
frontend's URL filter parser reads, and the values build valid Filters."""

from __future__ import annotations

import inspect
import os
import re
from datetime import date
from pathlib import Path

import pytest

from app.api.filters import build_filters, get_filters
from app.api.routes.views import ViewFilters
from scripts.seed import saved_views

# The frontend's filters module (mounted read-only into the api container by docker-compose).
_CANDIDATES = [
    Path(os.environ.get("FRONTEND_FILTERS_DIR", "/frontend-filters")) / "filters.ts",
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "filters" / "filters.ts",
]


def _api_filter_params() -> set[str]:
    """Query param names of the shared filter dependency (aliases where set), minus tenant_id."""
    names = set()
    for name, param in inspect.signature(get_filters).parameters.items():
        alias = getattr(param.default, "alias", None)
        names.add(alias or name)
    return names - {"tenant_id"}


def _frontend_filter_keys() -> set[str]:
    source = next((p for p in _CANDIDATES if p.is_file()), None)
    if source is None:
        pytest.fail(f"frontend filters.ts not found in any of {_CANDIDATES}")
    match = re.search(r"const FILTER_KEYS = \[(.*?)\]", source.read_text(encoding="utf-8"), re.S)
    assert match, "FILTER_KEYS not found in filters.ts"
    return set(re.findall(r'"([a-z_]+)"', match.group(1))) - {"tenant_id"}


def test_api_and_frontend_agree_on_filter_keys() -> None:
    assert _api_filter_params() == _frontend_filter_keys() == {a or n for n, f in ViewFilters.model_fields.items() for a in [f.alias]}


@pytest.mark.parametrize("view", saved_views([11, 12]), ids=lambda v: v["slug"])
def test_seeded_view_round_trips(view: dict[str, object]) -> None:
    filters = view["filters"]
    assert isinstance(filters, dict)
    unknown = set(filters) - _api_filter_params()
    assert not unknown, f"{view['slug']} uses non-API filter keys {unknown}"
    assert not set(filters) - _frontend_filter_keys()

    parsed = ViewFilters.model_validate(filters)  # extra="forbid": raises on unknown keys
    assert parsed.stored() == filters  # nothing lost or renamed on the way in and out
    build_filters(
        tenant_id=1, range_key=parsed.range or "30d", from_date=parsed.from_, to_date=parsed.to,
        compare=bool(parsed.compare), project_ids=parsed.project_ids or (), job_ids=parsed.job_ids or (),
        environments=parsed.environments or (), browsers=parsed.browsers or (), os=parsed.os or (),
        today=date(2026, 12, 1),
    )  # fmt: skip
