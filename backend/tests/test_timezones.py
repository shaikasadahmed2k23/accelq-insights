from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.timezones import UnknownTimeZoneError, canonical_zone


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("Asia/Calcutta", "Asia/Kolkata"),
        ("Asia/Kolkata", "Asia/Kolkata"),
        ("US/Eastern", "America/New_York"),
        ("America/New_York", "America/New_York"),
        ("UTC", "Etc/UTC"),
    ],
)
def test_canonical_zone(given: str, expected: str) -> None:
    assert canonical_zone(given) == expected


@pytest.mark.parametrize("bad", ["Mars/Base", "", "../etc/passwd"])
def test_unknown_zone_rejected(bad: str) -> None:
    with pytest.raises(UnknownTimeZoneError):
        canonical_zone(bad)


def test_postgres_applies_dst_for_new_york(db: Session) -> None:
    """Same UTC hour, summer vs winter: New York is UTC-4 in July and UTC-5 in January."""
    zone = canonical_zone("America/New_York")
    summer = db.scalar(select(func.extract("hour", func.timezone(zone, datetime(2026, 7, 1, 12, tzinfo=UTC)))))
    winter = db.scalar(select(func.extract("hour", func.timezone(zone, datetime(2026, 1, 15, 12, tzinfo=UTC)))))
    assert (int(summer), int(winter)) == (8, 7)
    kolkata = db.scalar(select(func.extract("hour", func.timezone(canonical_zone("Asia/Calcutta"), datetime(2026, 7, 1, 12, tzinfo=UTC)))))
    assert int(kolkata) == 17  # +05:30
