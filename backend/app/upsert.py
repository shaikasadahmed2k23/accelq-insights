from collections.abc import Sequence
from typing import Any

from sqlalchemy import Row, Table, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db import Base

BATCH_SIZE = 1000


def upsert_rows(
    session: Session,
    model: type[Base],
    rows: Sequence[dict[str, Any]],
    conflict_cols: Sequence[str],
    returning: Sequence[str] = (),
    preserve_cols: Sequence[str] = (),
) -> list[Row[Any]]:
    """Batched INSERT ... ON CONFLICT (natural key) DO UPDATE.

    Every non-key column in the row is overwritten except `preserve_cols` (values only set on
    insert, e.g. client-owned flags). `updated_at` is bumped. All rows must share the same keys
    and must not repeat a conflict key within the call.
    """
    if not rows:
        return []
    table: Table = model.__table__  # type: ignore[assignment]
    skip = set(conflict_cols) | set(preserve_cols)
    out: list[Row[Any]] = []
    for start in range(0, len(rows), BATCH_SIZE):
        chunk = list(rows[start : start + BATCH_SIZE])
        stmt = pg_insert(table).values(chunk)
        set_: dict[str, Any] = {k: stmt.excluded[k] for k in chunk[0] if k not in skip}
        set_["updated_at"] = func.now()
        stmt = stmt.on_conflict_do_update(index_elements=list(conflict_cols), set_=set_)
        if returning:
            out.extend(session.execute(stmt.returning(*(table.c[c] for c in returning))).all())
        else:
            session.execute(stmt)
    return out
