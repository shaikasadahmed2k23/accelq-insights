"""canonical browser and os names

Data fix, no schema change. Rewrites runs.browser / runs.os to the canonical display form from
app.collector.mapper.CANONICAL ("chrome" -> "Chrome", "msedge" -> "Edge", "win" -> "Windows 10"),
and the same for browser/os values stored in saved view filters. runs.raw is not touched, so the
source spelling is still there. Re-running it is a no-op (the mapping is idempotent).

Downgrade is a no-op: the old spellings were inconsistent, and they remain in runs.raw.

Revision ID: 7c1e2a9b4d10
Revises: 48b4f9de5dce
Create Date: 2026-12-01 09:00:00+00:00

"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.collector.mapper import canonical

# revision identifiers, used by Alembic.
revision: str = '7c1e2a9b4d10'
down_revision: Union[str, None] = '48b4f9de5dce'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    for column, kind in (("browser", "browser"), ("os", "os")):
        values = conn.execute(sa.text(f"SELECT DISTINCT {column} FROM runs")).scalars().all()
        for value in values:
            fixed = canonical(kind, value)
            if fixed and fixed != value:
                conn.execute(sa.text(f"UPDATE runs SET {column} = :new WHERE {column} = :old"), {"new": fixed, "old": value})

    views = conn.execute(sa.text("SELECT id, filters FROM saved_views")).all()
    for view_id, filters in views:
        if not isinstance(filters, dict):
            continue
        changed = dict(filters)
        for key, kind in (("browsers", "browser"), ("os", "os")):
            items = filters.get(key)
            if isinstance(items, list):
                changed[key] = sorted({canonical(kind, v) or v for v in items if isinstance(v, str)})
        if changed != filters:
            conn.execute(
                sa.text("UPDATE saved_views SET filters = CAST(:f AS jsonb) WHERE id = :id"),
                {"f": json.dumps(changed), "id": view_id},
            )


def downgrade() -> None:
    pass
