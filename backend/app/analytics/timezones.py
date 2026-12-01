"""Browser time zones -> canonical IANA names Postgres understands.

Browsers may report legacy aliases (Chrome on some systems says "Asia/Calcutta"). Python's zoneinfo
accepts them, but a Postgres build may not, so we map every alias to the zone it links to, using
the tz database's own link table (tzdata.zi "L <target> <alias>" lines).
"""

from __future__ import annotations

import zoneinfo
from functools import lru_cache
from importlib import resources
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Used only if no tzdata.zi is found (minimal images).
_FALLBACK_LINKS = {
    "Asia/Calcutta": "Asia/Kolkata",
    "Asia/Katmandu": "Asia/Kathmandu",
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
    "Asia/Rangoon": "Asia/Yangon",
    "Europe/Kiev": "Europe/Kyiv",
    "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
    "US/Eastern": "America/New_York",
    "US/Central": "America/Chicago",
    "US/Mountain": "America/Denver",
    "US/Pacific": "America/Los_Angeles",
}


def _read_links(text: str) -> dict[str, str]:
    links: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "L":
            links[parts[2]] = parts[1]
    return links


@lru_cache(maxsize=1)
def _links() -> dict[str, str]:
    for base in zoneinfo.TZPATH:
        path = Path(base) / "tzdata.zi"
        if path.is_file():
            return _read_links(path.read_text(encoding="utf-8"))
    try:
        return _read_links(resources.files("tzdata.zoneinfo").joinpath("tzdata.zi").read_text(encoding="utf-8"))
    except (ModuleNotFoundError, FileNotFoundError):
        return dict(_FALLBACK_LINKS)


class UnknownTimeZoneError(ValueError):
    pass


def canonical_zone(name: str) -> str:
    """The canonical IANA name for `name` (itself if already canonical). Raises UnknownTimeZoneError."""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise UnknownTimeZoneError(name) from exc
    target = _links().get(name, name)
    # Follow a chained link, defensively (tzdata.zi links point at canonical zones).
    for _ in range(3):
        if target not in _links():
            break
        target = _links()[target]
    return target
