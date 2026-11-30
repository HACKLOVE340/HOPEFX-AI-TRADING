"""K5: a broker position the PositionManager could not adopt did not block new risk.

`PositionManager.unadopted_broker_positions()` lists real exposure nothing
tracks (no side, no quantity, no entry price), but nothing read it: the
reconciler's successful broker snapshot cleared the RiskManager's
position-state-unknown latch regardless.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest

pytestmark = pytest.mark.unit


class _RM:
    def __init__(self):
        self.marked: list[str] = []
        self.cleared = 0

    def mark_position_state_unknown(self, reason):
        self.marked.append(reason)

    def clear_position_state_unknown(self, positions):
        self.cleared += 1


class _Broker:
    async def get_positions(self):
        return [{"symbol": "XAUUSD", "quantity": 1.0, "side": "BUY", "entry_price": 2000.0}]


class _PM:
    def __init__(self, unadopted):
        self._u = unadopted

    def unadopted_broker_positions(self):
        return list(self._u)


@contextmanager
def _session():
    class Q:
        def filter_by(self, **k):
            return self

        def all(self):
            return []

    class S:
        def query(self, *_):
            return Q()

    yield S()


def _run(monkeypatch, unadopted):
    import core.position_reconciler as pr
    import execution.position_manager as pm_mod

    monkeypatch.setattr(pm_mod, "position_manager", _PM(unadopted), raising=False)
    rm = _RM()
    rec = pr.PositionReconciler(session_factory=_session, broker=_Broker(), risk_manager=rm)
    asyncio.run(rec._reconcile_once())
    return rm


def test_an_unadopted_broker_position_keeps_the_latch_set(monkeypatch):
    rm = _run(monkeypatch, [{"symbol": "EURUSD", "reason": "no side"}])
    assert rm.cleared == 0
    assert rm.marked and "EURUSD" in rm.marked[-1]


def test_with_none_unadopted_the_snapshot_clears_the_latch(monkeypatch):
    rm = _run(monkeypatch, [])
    assert rm.cleared == 1 and rm.marked == []


def test_an_unreadable_position_manager_keeps_the_latch_set(monkeypatch):
    class Broken:
        def unadopted_broker_positions(self):
            raise RuntimeError("boom")

    import core.position_reconciler as pr
    import execution.position_manager as pm_mod

    monkeypatch.setattr(pm_mod, "position_manager", Broken(), raising=False)
    rm = _RM()
    asyncio.run(pr.PositionReconciler(session_factory=_session, broker=_Broker(), risk_manager=rm)._reconcile_once())
    assert rm.cleared == 0 and rm.marked
