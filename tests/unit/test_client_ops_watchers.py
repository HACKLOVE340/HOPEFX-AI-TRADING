"""Client operations: churn signals and reconciliation gaps.

Both read the real tables through app_state.db_session_factory. Windows (30 days,
24 hours) are defaults chosen in the watcher module and pending owner confirmation.
Counts only; no account or payment identity appears in an observation.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai.awareness import watchers
from core.app_state import app_state
from database.models import Base, CryptoPayment
from database.user_models import User, UserSession


@pytest.fixture()
def factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[User.__table__, UserSession.__table__, CryptoPayment.__table__])
    make = sessionmaker(bind=engine)
    monkeypatch.setattr(app_state, "db_session_factory", make, raising=False)
    watchers.reset_for_testing()
    yield make
    watchers.reset_for_testing()
    engine.dispose()


def _user(s, uid, *, plan="pro", status="active"):
    s.add(
        User(
            id=uid,
            email=f"{uid}@example.test",
            username=uid,
            hashed_password="x",
            plan=plan,
            status=status,
        )
    )


def _session(s, uid, created_naive, token):
    s.add(
        UserSession(
            user_id=uid,
            refresh_token_hash=token,
            created_at=created_naive,
            expires_at=created_naive + timedelta(days=30),
        )
    )


def _payment(s, pid, status, created_aware):
    s.add(
        CryptoPayment(
            payment_id=pid,
            user_id="u",
            plan_id="pro",
            currency="BTC",
            network="BTC",
            address=f"addr-{pid}",
            amount_usd=10,
            amount_crypto=0.0001,
            rate_usd=100000,
            status=status,
            confirmations_required=3,
            created_at=created_aware,
            expires_at=created_aware + timedelta(hours=1),
        )
    )


def _now_naive():
    return datetime.now(UTC).replace(tzinfo=None)


def test_churn_unavailable_without_a_factory(monkeypatch):
    monkeypatch.setattr(app_state, "db_session_factory", None, raising=False)
    obs = watchers._watch_client_churn()
    assert obs is not None and obs.severity == "info" and obs.detail == {"available": False}


def test_churn_counts_only_paid_active_accounts_without_recent_session(factory):
    with factory() as s:
        _user(s, "paid_idle")  # counted
        _user(s, "paid_recent")
        _session(s, "paid_recent", _now_naive() - timedelta(days=2), "t1")
        _user(s, "free_idle", plan="free")  # not paid
        _user(s, "suspended_idle", status="suspended")  # not active
        _user(
            s,
            "paid_old",
        )
        _session(s, "paid_old", _now_naive() - timedelta(days=45), "t2")  # outside the window: counted
        s.commit()
    obs = watchers._watch_client_churn()
    assert obs is not None
    assert obs.department == "client_operations" and obs.trigger == "churn signals"
    assert obs.detail["count"] == 2
    assert "no account is named" not in obs.summary  # counts only, no identities
    assert "paid_idle" not in obs.summary and "paid_old" not in obs.summary


def test_churn_is_silent_when_every_paid_account_is_recent(factory):
    with factory() as s:
        _user(s, "paid_recent")
        _session(s, "paid_recent", _now_naive() - timedelta(days=1), "t1")
        s.commit()
    assert watchers._watch_client_churn() is None


def test_reconciliation_unavailable_without_a_factory(monkeypatch):
    monkeypatch.setattr(app_state, "db_session_factory", None, raising=False)
    obs = watchers._watch_reconciliation_gaps()
    assert obs is not None and obs.severity == "info"


def test_reconciliation_counts_old_pending_and_confirming_only(factory):
    old = datetime.now(UTC) - timedelta(hours=48)
    fresh = datetime.now(UTC) - timedelta(hours=1)
    with factory() as s:
        _payment(s, "p_old_pending", "pending", old)  # counted
        _payment(s, "p_old_confirming", "confirming", old)  # counted
        _payment(s, "p_old_complete", "complete", old)  # settled, not a gap
        _payment(s, "p_fresh_pending", "pending", fresh)  # within the window
        s.commit()
    obs = watchers._watch_reconciliation_gaps()
    assert obs is not None
    assert obs.department == "client_operations" and obs.trigger == "reconciliation gaps"
    assert obs.detail["count"] == 2
    assert "p_old" not in obs.summary  # no payment identities


def test_reconciliation_is_silent_when_nothing_is_old(factory):
    with factory() as s:
        _payment(s, "p_complete", "complete", datetime.now(UTC) - timedelta(days=3))
        s.commit()
    assert watchers._watch_reconciliation_gaps() is None


def test_both_watchers_are_registered_for_client_operations():
    watchers.install_default_watchers()
    reg = watchers.registered()
    assert ("client_operations", "churn signals") in reg
    assert ("client_operations", "reconciliation gaps") in reg
