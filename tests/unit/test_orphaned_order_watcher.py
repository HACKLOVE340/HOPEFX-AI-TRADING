"""Orphaned-order flagging: the reconciler's read-only accessor and the markets watcher.

Owner decision 2026-10-23: add a read-only query, then wire a watcher to it. The
accessor reads the reconciler's existing mismatch state and never checks the broker.
"""

from __future__ import annotations

from contextlib import nullcontext

import pytest

from ai.awareness import watchers
from core.position_reconciler import PositionReconciler


@pytest.fixture(autouse=True)
def _fresh():
    watchers.reset_for_testing()
    yield
    watchers.reset_for_testing()


def _reconciler() -> PositionReconciler:
    return PositionReconciler(session_factory=lambda: nullcontext())


def test_accessor_is_empty_when_nothing_is_orphaned():
    assert _reconciler().broker_orphan_symbols() == []


def test_accessor_lists_only_broker_orphan_keys_that_persist():
    r = _reconciler()
    r._consecutive_mismatches.update(
        {"broker-orphan:XAUUSD": 2, "broker-orphan:EURUSD": 1, "XAUUSD": 9, "broker-orphan:GBPUSD": 0}
    )
    assert r.broker_orphan_symbols() == ["EURUSD", "XAUUSD"]


def test_watcher_reports_unavailable_when_no_reconciler(monkeypatch):
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "position_reconciler", None, raising=False)
    obs = watchers._watch_orphaned_orders()
    assert obs is not None and obs.severity == "info"
    assert obs.detail == {"available": False}
    assert "unavailable" in obs.summary


def test_watcher_is_silent_when_no_orphans(monkeypatch):
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "position_reconciler", _reconciler(), raising=False)
    assert watchers._watch_orphaned_orders() is None


def test_watcher_warns_with_the_orphaned_symbols(monkeypatch):
    from core.app_state import app_state

    r = _reconciler()
    r._consecutive_mismatches["broker-orphan:XAUUSD"] = 3
    monkeypatch.setattr(app_state, "position_reconciler", r, raising=False)
    obs = watchers._watch_orphaned_orders()
    assert obs is not None
    assert obs.department == "markets_execution"
    assert obs.trigger == "orphaned-order flagging"
    assert obs.severity == "warning"
    assert obs.detail == {"available": True, "symbols": ["XAUUSD"]}


def test_the_watcher_is_registered_for_markets():
    watchers.install_default_watchers()
    assert ("markets_execution", "orphaned-order flagging") in watchers.registered()
