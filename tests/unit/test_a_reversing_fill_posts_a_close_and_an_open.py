# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An order that flips a position in one fill is posted as a close plus an open.

Long 2.0 then SELL 3.0 on a netting venue: the broker closes the 2.0 long
(booking its gross P&L and the exit fee) and opens a 1.0 SHORT with the rest.
``_record_fill`` classified a fill as a close only when its quantity did not
exceed the pre-order position, so the flip fell through to the opening branch:
one ``trade_open`` SELL 3.0 in the ledger, and SELL 3.0 in the position manager
(or ``PositionAlreadyOpenError`` -> "unresolved" when the long was tracked),
while the broker held SELL 1.0. The long's close -- its realised P&L, its exit
fee, its margin release -- never reached the books.

Now, when the broker's own closed-trade record proves the close of the
pre-order quantity, the fill is split:

* a CLOSE of the pre-order quantity, through the same writer the close path
  uses (``_post_rest_close_to_ledger``), under the closed position's id, with
  the broker's measured gross P&L and exit fee;
* an OPEN of the remainder (filled - pre-order) as ``trade_open`` under this
  order's id, carrying the rest of the fill's fee.

The two fees are split in ``Decimal`` and sum to the fill's fee exactly.
Harness: the real lifecycle, the real paper broker, the real position manager;
gates and notifications stubbed; the ledger writer is a spy except in the
real-database test.
"""

from __future__ import annotations

import os
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import Response

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

USER = "u-reversal-split"


@pytest.fixture(autouse=True)
def _clear_position_manager_xauusd():
    from core import idempotency
    from execution.position_manager import position_manager as _pm

    idempotency.reset_for_testing()
    _pm._positions.pop("XAUUSD", None)
    yield
    _pm._positions.pop("XAUUSD", None)
    idempotency.reset_for_testing()


async def _async_noop(*_a, **_k):
    return None


def _make_harness(monkeypatch, *, commission_per_lot: float, spy: bool = True):
    from api import trading
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=commission_per_lot, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)

    fills: list = []
    _place = broker.place_market_order

    async def _recording_place(*a, **k):
        result = await _place(*a, **k)
        fills.append(result)
        return result

    broker.place_market_order = _recording_place

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _fn):
        return None

    posted: list[dict] = []
    if spy:
        import finance.fill_posting as fp

        def _spy(**kw):
            posted.append(kw)
            return "posted", None

        monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _async_noop)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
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

    return SimpleNamespace(place=place, broker=broker, posted=posted, fills=fills)


def _opens(posted):
    return [p for p in posted if p.get("entry_type") == "trade_open"]


def _closes(posted):
    return [p for p in posted if p.get("entry_type") == "trade_close"]


def _pm_position():
    from execution.position_manager import position_manager as _pm

    return _pm.get_position("XAUUSD")


def _side(value) -> str:
    from core.side import normalise_side

    return normalise_side(value)


@pytest.mark.asyncio
async def test_a_reversal_posts_a_close_of_the_old_position_and_an_open_of_the_remainder(monkeypatch):
    h = _make_harness(monkeypatch, commission_per_lot=700.0)  # 7.0 per oz: 700 per 100-oz lot (D6/D7)
    opened = await h.place("buy", 2.0)
    long_id = opened["order_id"]
    h.posted.clear()
    h.broker.update_market_price("XAUUSD", 2010.0)

    flipped = await h.place("sell", 3.0)

    (close,) = _closes(h.posted)
    assert close["order_ref"] == long_id, "the close leg is posted against the long it closed"
    assert close["side"] == "SELL"
    assert close["quantity"] == pytest.approx(2.0)
    assert close["price"] == pytest.approx(2010.0)
    assert close["realized_pnl"] == pytest.approx(20.0), "gross: (2010 - 2000) x 2"
    assert close["commission"] == pytest.approx(14.0), "the exit fee of the closed 2.0 only"
    assert close["entry_commission"] == pytest.approx(14.0), "the long's whole outstanding entry fee"

    (reopen,) = _opens(h.posted)
    assert reopen["order_ref"] == flipped["order_id"]
    assert reopen["side"] == "SELL"
    assert reopen["quantity"] == pytest.approx(1.0), "only the remainder opens"
    assert reopen["price"] == pytest.approx(2010.0)
    assert reopen["commission"] == pytest.approx(7.0)

    fill_fee = h.fills[-1].commission
    assert Decimal(str(close["commission"])) + Decimal(str(reopen["commission"])) == Decimal(str(fill_fee))

    held = h.broker.positions["XAUUSD"]
    assert _side(held.side) == "SELL" and held.quantity == pytest.approx(1.0)
    assert str(held.id) == flipped["order_id"]
    pm = _pm_position()
    assert pm is not None, "the manager must track the new short"
    assert _side(pm.side) == "SELL" and pm.quantity == pytest.approx(1.0)
    assert str(pm.position_id) == flipped["order_id"]

    assert flipped["accounting_state"] == "posted"
    assert flipped["position_state"] == "recorded", flipped["position_error"]
    assert flipped["filled_quantity"] == pytest.approx(3.0), "the response still reports the whole fill"


@pytest.mark.asyncio
async def test_a_reversal_of_a_position_opened_outside_rest_records_only_the_remainder(monkeypatch):
    """The manager never saw the long: it must end up with SELL 1.0, not SELL 3.0."""
    from brokers.base import OrderSide, OrderType

    h = _make_harness(monkeypatch, commission_per_lot=700.0)
    h.broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    h.broker.update_market_price("XAUUSD", 1990.0)

    flipped = await h.place("sell", 3.0)

    (close,) = _closes(h.posted)
    assert close["quantity"] == pytest.approx(2.0)
    assert close["realized_pnl"] == pytest.approx(-20.0)
    (reopen,) = _opens(h.posted)
    assert reopen["quantity"] == pytest.approx(1.0)
    pm = _pm_position()
    assert pm is not None and _side(pm.side) == "SELL"
    assert pm.quantity == pytest.approx(1.0), f"the manager holds {pm.quantity}; the broker holds 1.0"
    assert flipped["position_state"] == "recorded"


@pytest.mark.asyncio
async def test_an_uneven_fee_is_split_so_the_legs_sum_to_the_fill_fee_exactly(monkeypatch):
    # 1.00001 per lot: the fill fee for 3.0 lots does not divide evenly by thirds.
    h = _make_harness(monkeypatch, commission_per_lot=100.001)
    await h.place("buy", 2.0)
    h.posted.clear()
    h.broker.update_market_price("XAUUSD", 2005.0)

    await h.place("sell", 3.0)

    (close,) = _closes(h.posted)
    (reopen,) = _opens(h.posted)
    fill_fee = Decimal(str(h.fills[-1].commission))
    close_fee = Decimal(str(close["commission"]))
    open_fee = Decimal(str(reopen["commission"]))
    assert close_fee + open_fee == fill_fee, (close_fee, open_fee, fill_fee)
    assert close_fee > open_fee > 0
    measured_exit = Decimal(str(h.broker._closed_trades[-1].exit_commission))
    assert abs(close_fee - measured_exit) <= Decimal("0.00000001"), "the close leg carries the broker's exit fee"


@pytest.mark.asyncio
async def test_a_fill_equal_to_the_position_is_still_a_plain_full_close(monkeypatch):
    h = _make_harness(monkeypatch, commission_per_lot=700.0)
    await h.place("buy", 2.0)
    h.posted.clear()
    h.broker.update_market_price("XAUUSD", 2010.0)

    closed = await h.place("sell", 2.0)

    assert len(_closes(h.posted)) == 1
    assert not _opens(h.posted)
    assert closed["position_state"] == "closed"


@pytest.fixture
def real_database(tmp_path, monkeypatch):
    import subprocess
    import sys

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    url = f"sqlite:///{tmp_path / 'reversal.db'}"
    result = subprocess.run(  # nosec B603 - fixed argv, test-only migration of a temp database
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=repo,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-600:]
    factory = sessionmaker(bind=create_engine(url))
    import finance.fill_posting as fp

    monkeypatch.setattr(fp, "_default_session_factory", lambda: factory)
    return factory


@pytest.mark.asyncio
async def test_through_the_real_writer_the_trade_rows_agree_with_the_broker(monkeypatch, real_database):
    """The spy cannot see the UNIQUE client_order_id: two legs under one id would
    collide. Through the real writer: the long's row is closed, a new row holds
    SELL 1.0 under this order's id, and both legs report posted."""
    from database.models import Trade

    h = _make_harness(monkeypatch, commission_per_lot=700.0, spy=False)
    opened = await h.place("buy", 2.0)
    assert opened["accounting_state"] == "posted", opened["accounting_error"]
    h.broker.update_market_price("XAUUSD", 2010.0)

    flipped = await h.place("sell", 3.0)

    assert flipped["accounting_state"] == "posted", flipped["accounting_error"]
    session = real_database()
    try:
        long_row = session.query(Trade).filter(Trade.client_order_id == opened["order_id"]).one()
        short_row = session.query(Trade).filter(Trade.client_order_id == flipped["order_id"]).one()
        assert long_row.is_open is False
        assert long_row.exit_quantity == pytest.approx(2.0)
        assert long_row.realized_pnl == pytest.approx(20.0)
        assert short_row.is_open is True
        assert str(short_row.side).upper() == "SELL"
        assert short_row.entry_quantity == pytest.approx(1.0)
        assert short_row.commission == pytest.approx(7.0)
    finally:
        session.close()
    held = h.broker.positions["XAUUSD"]
    assert held.quantity == pytest.approx(1.0) and str(held.id) == flipped["order_id"]
