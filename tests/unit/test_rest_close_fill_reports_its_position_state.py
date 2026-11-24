# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A REST order the broker proved was a close reports the position state it left.

Lane 2 item 9 taught ``_record_fill`` to POST a reducing/closing fill to the
ledger as a close. The position-manager step above it was left unchanged: it
still called ``position_manager.open_position(...)`` for every fill, close or not.

* When the position had been opened through REST, the manager already held it
  (it is keyed by symbol), so ``open_position`` raised
  ``PositionAlreadyOpenError``, the response said ``position_state:
  "unresolved"`` for a close the ledger had just posted, and the manager kept
  the closed position as open.
* When the position had been opened elsewhere (the manager did not hold it),
  ``open_position`` SUCCEEDED with the closing side: a reduce or close of a long
  recorded a phantom SHORT and reported ``"recorded"``.

A fill the broker's own closed-trade record proves was a close no longer opens
anything. A full close closes the manager's entry and reports ``"closed"``. A
partial reduce reports ``"unresolved"`` with the reason: the manager has no way
to lower a position's quantity, so claiming more would be false.

Same harness as ``test_rest_order_closes_opposite_paper_position.py``: the real
order lifecycle, the real paper broker and the real ``position_manager``
singleton; only gates, notifications and the ledger writer are stubbed.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Response

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

USER = "u-lane2-position-state"


@pytest.fixture(autouse=True)
def _clear_position_manager_xauusd():
    from execution.position_manager import position_manager as _pm

    _pm._positions.pop("XAUUSD", None)
    yield
    _pm._positions.pop("XAUUSD", None)


async def _async_noop(*_a, **_k):
    return None


@pytest.fixture
def harness(monkeypatch):
    from api import trading
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _fn):
        return None

    posted: list[dict] = []
    import finance.fill_posting as fp

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _async_noop)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)

    async def place(side: str, quantity: float):
        order = trading.OrderRequest(symbol="XAUUSD", side=side, quantity=quantity)
        return await trading.place_order(
            order=order,
            response=Response(),
            user=TokenPayload(sub=USER, role="trader"),
            _role=TokenPayload(sub=USER, role="trader"),
            _rl=None,
            idempotency_key=None,
        )

    def open_at_broker(quantity: float):
        """A position the platform's manager never saw (opened outside REST)."""
        from brokers.base import OrderSide, OrderType

        broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, quantity)

    return SimpleNamespace(place=place, open_at_broker=open_at_broker, broker=broker, posted=posted)


def _pm_position():
    from execution.position_manager import position_manager as _pm

    return _pm.get_position("XAUUSD")


def _closes(posted):
    return [p for p in posted if p.get("entry_type") == "trade_close"]


@pytest.mark.asyncio
async def test_a_full_close_of_a_rest_opened_position_reports_closed(harness):
    """Pre-fix: 'unresolved' (PositionAlreadyOpenError), and the manager still held the long."""
    opened = await harness.place("buy", 1.0)
    assert opened["position_state"] == "recorded"
    assert _pm_position() is not None

    harness.broker.update_market_price("XAUUSD", 2010.0)
    closed = await harness.place("sell", 1.0)

    assert closed["accounting_state"] == "posted"
    assert len(_closes(harness.posted)) == 1, "the ledger posted the close"
    assert closed["position_state"] == "closed", closed.get("position_error")
    assert closed["position_error"] is None
    assert _pm_position() is None, "the manager must not keep a position the broker closed"


@pytest.mark.asyncio
async def test_a_full_close_of_a_position_the_manager_never_held_reports_closed(harness):
    """Pre-fix: open_position succeeded with the CLOSING side -- a phantom short."""
    harness.open_at_broker(1.0)
    harness.broker.update_market_price("XAUUSD", 2010.0)

    closed = await harness.place("sell", 1.0)

    assert len(_closes(harness.posted)) == 1
    assert _pm_position() is None, "a close must not open a phantom position in the manager"
    assert closed["position_state"] == "closed"


@pytest.mark.asyncio
async def test_a_reduce_never_opens_a_phantom_position(harness):
    """Pre-fix: the reducing SELL was recorded as a new SHORT and reported 'recorded'."""
    harness.open_at_broker(2.0)
    harness.broker.update_market_price("XAUUSD", 2010.0)

    reduced = await harness.place("sell", 0.5)

    assert len(_closes(harness.posted)) == 1
    assert _pm_position() is None, "a reduce must not open a phantom position in the manager"
    assert reduced["position_state"] == "unresolved", "the broker still holds 1.5 the manager does not track"
    assert "reduce" in (reduced["position_error"] or "").lower()


@pytest.mark.asyncio
async def test_a_reduce_of_a_rest_opened_position_says_why_it_is_unresolved(harness):
    """The manager cannot lower a quantity, so 'unresolved' is the truth -- but it
    must say that, not report the PositionAlreadyOpenError of an open it should
    never have attempted."""
    await harness.place("buy", 2.0)
    harness.broker.update_market_price("XAUUSD", 2010.0)

    reduced = await harness.place("sell", 0.5)

    assert len(_closes(harness.posted)) == 1
    assert reduced["position_state"] == "unresolved"
    error = reduced["position_error"] or ""
    assert "PositionAlreadyOpenError" not in error, error
    assert "reduce" in error.lower()
    held = _pm_position()
    assert held is not None and held.side == "BUY", "the manager's long is left as it was, not replaced"


@pytest.mark.asyncio
async def test_an_opening_order_is_still_recorded(harness):
    """Control: an order with nothing opposite to close still opens, as before."""
    opened = await harness.place("buy", 1.0)

    assert opened["position_state"] == "recorded"
    assert _pm_position() is not None and _pm_position().side == "BUY"


@pytest.mark.asyncio
async def test_a_close_never_closes_a_manager_entry_with_a_different_id(harness):
    """The manager is one process-wide map keyed by symbol, with no user. A
    same-side XAUUSD entry under another id belongs to some other book (another
    user, the engine) or to an id the broker no longer reports; closing it
    would book P&L from the wrong entry. It is left alone and the response says
    the manager does not match."""
    from execution.position_manager import position_manager as _pm

    await _pm.open_position(
        symbol="XAUUSD", side="BUY", quantity=5.0, entry_price=1990.0, position_id="someone-elses-position"
    )
    harness.open_at_broker(1.0)
    harness.broker.update_market_price("XAUUSD", 2010.0)

    closed = await harness.place("sell", 1.0)

    assert len(_closes(harness.posted)) == 1, "the ledger close is unaffected"
    held = _pm_position()
    assert held is not None and held.position_id == "someone-elses-position", "another book's entry must survive"
    assert held.quantity == pytest.approx(5.0)
    assert closed["position_state"] == "unresolved"
    assert "someone-elses-position" in (closed["position_error"] or "")
