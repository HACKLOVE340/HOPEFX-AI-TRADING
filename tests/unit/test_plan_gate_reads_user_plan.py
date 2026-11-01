"""A25.1 (owner decision 2026-10-24): ``User.plan`` is the authoritative plan.

The plan gate must read the database, not the in-memory subscription manager,
which does not survive a restart. It must also fail closed when the record
cannot be read.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.user_models import User
from monetization import subscription as sub_mod
from monetization.subscription import (
    SubscriptionStatus,
    SubscriptionTier,
    subscription_manager,
)


@pytest.fixture
def user_db(monkeypatch):
    """Real SQL-backed user table; SessionLocal points at it."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    import database.connection as conn

    monkeypatch.setattr(conn, "SessionLocal", factory)

    def add(user_id: str, plan: str | None) -> None:
        s = factory()
        try:
            s.add(
                User(
                    id=user_id,
                    username=user_id,
                    email=f"{user_id}@example.test",
                    hashed_password="x",
                    plan=plan,
                )
            )
            s.commit()
        finally:
            s.close()

    return SimpleNamespace(add=add, factory=factory)


@pytest.fixture
def clean_memory_store():
    """Make sure no in-memory subscription leaks into the gate under test."""
    subs = dict(subscription_manager._subscriptions)
    by_user = dict(subscription_manager._user_subscriptions)
    yield subscription_manager
    subscription_manager._subscriptions.clear()
    subscription_manager._subscriptions.update(subs)
    subscription_manager._user_subscriptions.clear()
    subscription_manager._user_subscriptions.update(by_user)


def _refused(user_id: str, minimum: str, role: str = "user") -> bool:
    user = SimpleNamespace(sub=user_id, role=role)
    try:
        sub_mod._resolve_plan_and_raise(user, minimum)
    except HTTPException as exc:
        assert exc.status_code == 403
        assert isinstance(exc.detail, dict)
        assert exc.detail["error"] == "PLAN_LIMIT_EXCEEDED"
        return True
    return False


def test_user_plan_in_database_passes_the_gate_after_a_restart(user_db, clean_memory_store):
    """The in-memory store is empty (as after a restart); User.plan decides."""
    user_db.add("u-pro", "professional")
    assert not _refused("u-pro", "professional")
    assert _refused("u-pro", "elite")


def test_in_memory_subscription_alone_does_not_grant_a_plan(user_db, clean_memory_store):
    """An active in-memory professional subscription with User.plan free is refused."""
    user_db.add("u-mem", "free")
    sub = subscription_manager.create_subscription("u-mem", SubscriptionTier.PROFESSIONAL, duration_days=30)
    sub.status = SubscriptionStatus.ACTIVE
    assert _refused("u-mem", "professional")


def test_missing_user_row_is_free(user_db, clean_memory_store):
    assert _refused("no-such-user", "starter")


def test_empty_plan_column_is_free(user_db, clean_memory_store):
    user_db.add("u-null", None)
    assert _refused("u-null", "starter")


def test_unreadable_database_fails_closed(monkeypatch, clean_memory_store):
    import database.connection as conn

    def _broken():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(conn, "SessionLocal", _broken)
    assert _refused("u-any", "starter")


def test_admin_bypass_is_unchanged(user_db, clean_memory_store):
    user_db.add("u-admin", "free")
    assert not _refused("u-admin", "elite", role="admin")
    assert not _refused("u-admin", "elite", role="superadmin")


def test_unknown_plan_string_ranks_lowest(user_db, clean_memory_store):
    user_db.add("u-odd", "gold-plated")
    assert _refused("u-odd", "starter")
