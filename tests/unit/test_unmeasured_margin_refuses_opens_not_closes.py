"""Unmeasured margin: refuse new risk, never a close (independent review of #439, (a)).

A held position the contract spec cannot price makes ``margin_available`` 0.0.
1. ``ExecutionEngine._check_margin`` read that as MARGIN_INSUFFICIENT for a
   CLOSE of XAUUSD, so the position could not be closed through the engine.
2. Only the engine read the 0.0: REST, mobile (which posts through REST) and
   the paper router path filled a new XAUUSD position while an XPTUSD one was
   held unmeasured. The refusal now sits in ``PaperTradingBroker.place_order``,
   the one place every paper venue order passes: an order that opens or
   increases exposure is refused (``MarginUnmeasured``, a ``StalePriceError``)
   while any held position's margin is unmeasured; a reduce or close fills.
   REST answers 409 ``margin_unmeasured``.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _broker_with_unspecced_xpt():
    from brokers.base import OrderSide, Position
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero", commission_per_lot=0.0)
    # These tests put positions straight into memory to model a book the spec
    # cannot price. With a reachable Redis (CI has one) every account operation
    # first restores the shared snapshot, which never held them, so they vanish
    # and the test measures an empty book. Margin is under test, not persistence.
    broker._redis_state = None
    broker.connected = True
    broker.update_market_price("XPTUSD", 950.0)
    broker.update_market_price("XAUUSD", 2000.0)
    broker.positions["XPTUSD"] = Position(
        id="r1", symbol="XPTUSD", side=OrderSide.BUY, quantity=1.0, entry_price=900.0,
        current_price=950.0, unrealized_pnl=50.0, timestamp=datetime.now(UTC),
    )  # fmt: skip
    return broker


def test_the_paper_broker_refuses_a_new_position_while_margin_is_unmeasured():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import StalePriceError

    broker = _broker_with_unspecced_xpt()
    with pytest.raises(StalePriceError, match="margin"):
        broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    assert "XAUUSD" not in broker.positions


def test_the_unmeasured_position_itself_can_still_be_closed():
    broker = _broker_with_unspecced_xpt()
    assert broker.close_position("XPTUSD") is True
    assert broker.positions == {}


def test_a_measured_position_can_be_reduced_while_another_is_unmeasured():
    from brokers.base import OrderSide, OrderType, Position

    broker = _broker_with_unspecced_xpt()
    broker.positions["XAUUSD"] = Position(
        id="g1", symbol="XAUUSD", side=OrderSide.BUY, quantity=2.0, entry_price=1990.0,
        current_price=2000.0, unrealized_pnl=20.0, timestamp=datetime.now(UTC),
    )  # fmt: skip
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 1.0)
    assert broker.positions["XAUUSD"].quantity == pytest.approx(1.0)


def test_rest_answers_409_margin_unmeasured():
    from unittest import mock

    from fastapi import HTTPException

    from api import trading

    async def refuse(*_a, **_k):
        from brokers.paper_trading import MarginUnmeasured

        raise MarginUnmeasured("margin of XPTUSD is unmeasured; XAUUSD not filled")

    with mock.patch.object(trading, "_user_broker_call", refuse):
        order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1)
        with pytest.raises(HTTPException) as excinfo:
            asyncio.new_event_loop().run_until_complete(trading._route_to_broker(order, "probe-user"))
    assert excinfo.value.status_code == 409
    assert excinfo.value.detail["error"] == "margin_unmeasured"


def test_the_paper_router_does_not_fill_a_new_position(monkeypatch):
    import execution.fix_router as fr
    from execution.order_gate import AlwaysAllowGate

    monkeypatch.setattr(fr, "_PAPER_MODE", True)
    monkeypatch.setattr(fr.FIXRouter, "_init_paper_broker", lambda self: None)
    fills = []

    async def pub(fill):
        fills.append(fill)

    monkeypatch.setattr(fr.bus, "publish_order", pub)
    router = fr.FIXRouter(gate=AlwaysAllowGate())
    broker = _broker_with_unspecced_xpt()
    router._paper_broker = broker
    order = {
        "symbol": "XAU/USD", "direction": "BUY", "units": 1.0, "mid": 2000.0, "bid": 1999.9,
        "ask": 2000.1, "quote_ts": time.time(), "quote_source": "oanda_rest_poll",
    }  # fmt: skip
    asyncio.run(router._route(order))
    assert fills == [] and "XAUUSD" not in broker.positions


# -- the engine ---------------------------------------------------------------


class _Risk:
    def check_pre_trade(self, *_a, **_k):
        return True, ""


class _Broker:
    def __init__(self, positions):
        self._positions = positions

    async def get_account_info(self):
        return SimpleNamespace(margin_available=0.0, margin_used=0.0, equity=100_000.0, balance=100_000.0)

    async def get_positions(self):
        return self._positions


def _engine(positions):
    from execution.engine import ExecutionEngine

    engine = ExecutionEngine(broker_manager=None, risk_manager=_Risk())
    engine._broker = _Broker(positions)
    return engine


def _req(side, qty=1.0):
    from execution.engine import ExecutionRequest

    return ExecutionRequest(symbol="XAUUSD", side=side, quantity=qty, order_type="MARKET", price=2000.0)


def _held(side="BUY", qty=1.0):
    return [
        SimpleNamespace(symbol="XAU_USD", side=side, quantity=qty),
        SimpleNamespace(symbol="XPTUSD", side="BUY", quantity=1.0),
    ]


def test_the_engine_lets_a_close_through_at_zero_free_margin():
    assert asyncio.run(_engine(_held())._check_margin(_req("SELL"), 0.0)) is None


def test_the_engine_still_refuses_an_open_at_zero_free_margin():
    report = asyncio.run(_engine(_held())._check_margin(_req("BUY"), 0.0))
    assert report is not None and "MARGIN_INSUFFICIENT" in str(report)


def test_the_engine_refuses_a_reversal_and_an_unreadable_book():
    assert asyncio.run(_engine(_held())._check_margin(_req("SELL", qty=2.0), 0.0)) is not None

    class Broken(_Broker):
        async def get_positions(self):
            raise RuntimeError("venue down")

    engine = _engine([])
    engine._broker = Broken([])
    assert asyncio.run(engine._check_margin(_req("SELL"), 0.0)) is not None
