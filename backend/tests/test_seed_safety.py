from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ActivityType, User, UserActivityEvent
from scripts.seed import NotDemoTenantError, prune_stale_demo_rows
from tests.conftest import make_tenant


def _add_event(db: Session, tenant_id: int) -> None:
    user = User(tenant_id=tenant_id, accelq_user_id=f"u-{tenant_id}")
    db.add(user)
    db.flush()
    db.add(
        UserActivityEvent(
            tenant_id=tenant_id, user_id=user.id, activity_type=ActivityType.LOGIN, occurred_at=datetime.now(UTC)
        )
    )
    db.commit()


def _events(db: Session, tenant_id: int) -> int:
    return db.scalar(select(func.count()).where(UserActivityEvent.tenant_id == tenant_id)) or 0


def test_seed_cleanup_refuses_non_demo_tenant(db: Session) -> None:
    real = make_tenant(db, is_demo=False)
    _add_event(db, real.id)

    with pytest.raises(NotDemoTenantError):
        prune_stale_demo_rows(db, real.id)
    db.rollback()
    assert _events(db, real.id) == 1


def test_seed_cleanup_only_prunes_stale_demo_rows(db: Session) -> None:
    demo = make_tenant(db, is_demo=True)
    _add_event(db, demo.id)  # committed in an earlier transaction -> stale for the next one

    prune_stale_demo_rows(db, demo.id)
    db.commit()
    assert _events(db, demo.id) == 0


def test_null_entity_events_still_dedupe(db: Session) -> None:
    tenant = make_tenant(db)
    user = User(tenant_id=tenant.id, accelq_user_id="u-1")
    db.add(user)
    db.commit()
    at = datetime(2026, 11, 30, 9, tzinfo=UTC)
    db.add(UserActivityEvent(tenant_id=tenant.id, user_id=user.id, activity_type=ActivityType.LOGIN, occurred_at=at))
    db.commit()
    db.add(UserActivityEvent(tenant_id=tenant.id, user_id=user.id, activity_type=ActivityType.LOGIN, occurred_at=at))
    with pytest.raises(Exception, match="uq_user_activity_events_natural_key"):
        db.commit()
