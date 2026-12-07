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
    def __init__(self, extra=()):
        self._extra = list(extra)

    async def get_positions(self):
        return [{"symbol": "XAUUSD", "quantity": 1.0, "side": "BUY", "entry_price": 2000.0}, *self._extra]


# The broker still holds the EURUSD record the position manager could not adopt
# (no usable side): the exposure exists, so the latch must stay set.
_UNUSABLE_EURUSD = {"symbol": "EURUSD", "quantity": 1000.0, "side": None, "entry_price": 1.08}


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


def _run(monkeypatch, unadopted, broker_extra=()):
    import core.position_reconciler as pr
    import execution.position_manager as pm_mod

    monkeypatch.setattr(pm_mod, "position_manager", _PM(unadopted), raising=False)
    rm = _RM()
    rec = pr.PositionReconciler(session_factory=_session, broker=_Broker(broker_extra), risk_manager=rm)
    asyncio.run(rec._reconcile_once())
    return rm


def test_an_unadopted_broker_position_keeps_the_latch_set(monkeypatch):
    rm = _run(monkeypatch, [{"symbol": "EURUSD", "reason": "no side"}], broker_extra=[_UNUSABLE_EURUSD])
    assert rm.cleared == 0
    assert rm.marked and "EURUSD" in rm.marked[-1]


def test_an_unadopted_position_the_broker_later_closed_no_longer_holds_the_latch(monkeypatch):
    """Codex P2, PR #434: the unadopted list is written only at startup restore.
    When the operator closes that position at the broker, the fresh snapshot no
    longer holds it, but the stale list kept the latch set on every cycle and
    entry orders stayed blocked. The live snapshot is the authority."""
    rm = _run(monkeypatch, [{"symbol": "EURUSD", "reason": "no side"}], broker_extra=[])
    assert rm.marked == [], rm.marked
    assert rm.cleared == 1


@pytest.mark.parametrize("spelling", ["EUR_USD", "eurusd", "EUR/USD"])
def test_the_same_instrument_in_another_spelling_still_holds_the_latch(monkeypatch, spelling):
    rm = _run(
        monkeypatch,
        [{"symbol": "EURUSD", "reason": "no side"}],
        broker_extra=[{**_UNUSABLE_EURUSD, "symbol": spelling}],
    )
    assert rm.cleared == 0 and rm.marked


@pytest.mark.parametrize("entry", [{"reason": "no symbol"}, {"symbol": "", "reason": "blank"}, "not-a-dict"])
def test_an_unadopted_entry_without_a_usable_symbol_holds_the_latch(monkeypatch, entry):
    rm = _run(monkeypatch, [entry], broker_extra=[])
    assert rm.cleared == 0 and rm.marked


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
