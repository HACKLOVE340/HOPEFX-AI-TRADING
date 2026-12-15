# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Paper-mode delayed fills in execution/async_engine.py.

A paper LIMIT order whose price is not reached can be parked and filled later
by ``_delayed_fill_simulation``. That task is held in a module-level set so the
event loop cannot garbage-collect it mid-wait. These tests pin the refusal in
live mode, the no-fill and no-market exits, the fill once the price arrives,
and the spawn itself.

The engine's RNG is scripted and ``_apply_fill`` is mocked, so nothing sleeps
for real and no fill is written to any order book.
"""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from execution.async_engine import AsyncExecutionEngine, Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_PAPER = [{"name": "paper", "rate_limit": 10, "symbols": ["XAUUSD"]}]


class _ScriptedRng:
    """Stands in for the engine's numpy Generator: fixed uniform draws, zero delays."""

    def __init__(self, uniform: float = 0.5):
        self._uniform = uniform

    def exponential(self, scale=1.0):
        return 0.0

    def random(self):
        return self._uniform

    def normal(self, loc=0.0, scale=1.0):
        return 0.0

    def uniform(self, low=0.0, high=1.0):
        return low


def _engine(paper: bool = True) -> AsyncExecutionEngine:
    return AsyncExecutionEngine(broker_configs=_PAPER, paper_mode=paper)


def _limit(side: str, price: float, qty: float = 2.0) -> Order:
    order = Order(
        id="lim-1",
        symbol="XAUUSD",
        side=side,
        quantity=qty,
        order_type=OrderType.LIMIT,
        price=price,
    )
    order.status = OrderStatus.SUBMITTED
    return order


def _market(mid: float, bid: float | None = None, ask: float | None = None) -> dict:
    return {"mid": mid, "bid": bid if bid is not None else mid - 0.5, "ask": ask if ask is not None else mid + 0.5}


@pytest.mark.asyncio
async def test_delayed_fill_refuses_to_run_in_live_mode():
    engine = _engine(paper=False)
    with pytest.raises(RuntimeError, match="live mode"):
        await engine._delayed_fill_simulation(_limit("buy", 2000.0))


@pytest.mark.asyncio
async def test_delayed_fill_does_nothing_once_the_order_has_left_submitted(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.0)
    engine.price_cache["XAUUSD"] = _market(1990.0)
    # The real _apply_fill, observed: if it ran, the order would show it.
    apply = AsyncMock(wraps=engine._apply_fill)
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("buy", 2000.0)
    order.status = OrderStatus.CANCELLED
    await engine._delayed_fill_simulation(order)
    apply.assert_not_awaited()
    # The price is through the limit, yet a cancelled order stays cancelled
    # and unfilled.
    assert order.status == OrderStatus.CANCELLED
    assert (order.filled_qty, order.avg_fill_price) == (0.0, 0.0)


@pytest.mark.asyncio
async def test_delayed_fill_does_nothing_without_market_data(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.0)
    apply = AsyncMock(wraps=engine._apply_fill)
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("buy", 2000.0)
    result = await engine._delayed_fill_simulation(order)
    apply.assert_not_awaited()
    # Even the always-firing chance fill (uniform 0.0) cannot fill without a
    # market: the order is left exactly as it was.
    assert result is None
    assert order.status == OrderStatus.SUBMITTED
    assert order.filled_qty == 0.0


@pytest.mark.asyncio
async def test_delayed_fill_fills_at_the_limit_once_the_market_reaches_it(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.99)  # no chance-fill: only the price can fill it
    engine.price_cache["XAUUSD"] = _market(1995.0)
    apply = AsyncMock()
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("buy", 2000.0, qty=2.0)
    await engine._delayed_fill_simulation(order)

    apply.assert_awaited_once()
    (filled_order, fill), _ = apply.await_args
    assert filled_order is order
    assert fill.price == 2000.0
    assert fill.quantity == 2.0
    assert fill.side == "buy"


@pytest.mark.asyncio
async def test_a_sell_limit_fills_when_the_market_is_at_or_above_it(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.99)
    engine.price_cache["XAUUSD"] = _market(2010.0)
    apply = AsyncMock(wraps=engine._apply_fill)
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("sell", 2000.0, qty=2.0)
    engine.pending_orders.add(order.id)
    await engine._delayed_fill_simulation(order)
    apply.assert_awaited_once()
    # Filled in full at the limit, not at the better market price.
    _, fill = apply.await_args.args
    assert (fill.side, fill.price, fill.quantity) == ("sell", 2000.0, 2.0)
    assert order.status == OrderStatus.FILLED
    assert order.filled_qty == 2.0
    assert order.avg_fill_price == pytest.approx(2000.0, abs=1e-12)
    assert order.id not in engine.pending_orders


@pytest.mark.asyncio
async def test_an_unreached_limit_still_fills_on_the_ten_percent_chance(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.05)  # below 0.1: the chance-fill fires
    engine.price_cache["XAUUSD"] = _market(2050.0)  # far above a buy limit: no price fill
    apply = AsyncMock()
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("buy", 2000.0)
    await engine._delayed_fill_simulation(order)

    apply.assert_awaited_once()
    _, fill = apply.await_args.args
    assert fill.price == 2000.0


@pytest.mark.asyncio
async def test_an_unreached_limit_stays_open_when_the_chance_fill_does_not_fire(monkeypatch):
    engine = _engine()
    engine._rng = _ScriptedRng(uniform=0.5)  # not below 0.1
    engine.price_cache["XAUUSD"] = _market(2050.0)
    apply = AsyncMock(wraps=engine._apply_fill)
    monkeypatch.setattr(engine, "_apply_fill", apply)

    order = _limit("buy", 2000.0)
    engine.pending_orders.add(order.id)
    await engine._delayed_fill_simulation(order)
    apply.assert_not_awaited()
    # Still a working order: submitted, unfilled, and still pending.
    assert order.status == OrderStatus.SUBMITTED
    assert order.filled_qty == 0.0
    assert order.id in engine.pending_orders


@pytest.mark.asyncio
async def test_an_unfilled_limit_is_parked_and_a_delayed_fill_is_spawned(monkeypatch):
    engine = _engine()
    # 0.1 < 0.3 parks the order; the bid/ask make a buy at 1990 unfillable now.
    engine._rng = _ScriptedRng(uniform=0.1)
    engine.price_cache["XAUUSD"] = _market(2000.0, bid=1999.5, ask=2000.5)
    delayed = AsyncMock()
    monkeypatch.setattr(engine, "_delayed_fill_simulation", delayed)

    order = _limit("buy", 1990.0)
    order.status = OrderStatus.PENDING
    await engine._simulate_fill(order)

    assert order.status == OrderStatus.SUBMITTED
    delayed.assert_called_once_with(order)


# ── live submission path (broker session replaced by a fake) ─────────────────


class _Resp:
    def __init__(self, status: int, body: dict | None = None, text: str = ""):
        self.status = status
        self._body = body or {}
        self._text = text

    async def json(self):
        return self._body

    async def text(self):
        return self._text


class _PostCtx:
    def __init__(self, resp):
        self._resp = resp

    async def __aenter__(self):
        return self._resp

    async def __aexit__(self, *exc):
        return False


class _Session:
    def __init__(self, resp):
        self._resp = resp
        self.calls: list[tuple[str, dict]] = []

    def post(self, url, json):
        self.calls.append((url, json))
        return _PostCtx(self._resp)


def _live_engine(resp) -> tuple[AsyncExecutionEngine, _Session]:
    import asyncio

    engine = _engine(paper=False)
    session = _Session(resp)
    engine.brokers["paper"] = {"url": "https://broker.example"}
    engine.sessions["paper"] = cast(Any, session)
    engine.rate_limiters["paper"] = asyncio.Semaphore(1)
    return engine, session


@pytest.mark.asyncio
async def test_live_submit_accepted_marks_the_order_and_starts_fill_monitoring(monkeypatch):
    engine, session = _live_engine(_Resp(200, {"id": "BRK-42"}))
    monitor = AsyncMock()
    monkeypatch.setattr(engine, "_monitor_fills", monitor)

    order = _limit("buy", 2000.0, qty=3.0)
    order.status = OrderStatus.PENDING
    await engine._live_submit(order, "paper")

    assert order.status == OrderStatus.SUBMITTED
    assert order.metadata["broker_id"] == "BRK-42"
    assert session.calls == [
        (
            "https://broker.example/orders",
            {
                "symbol": "XAUUSD",
                "side": "BUY",
                "qty": 3.0,
                "type": "LMT",
                "price": 2000.0,
                "stopPrice": None,
                "tif": order.time_in_force,
            },
        )
    ]
    monitor.assert_called_once_with(order)
    for task in list(engine._tasks):
        await task


@pytest.mark.asyncio
async def test_live_submit_refused_by_the_broker_raises_with_its_reply():
    engine, _ = _live_engine(_Resp(503, text="maintenance"))
    order = _limit("sell", 2000.0)
    order.status = OrderStatus.PENDING
    with pytest.raises(RuntimeError, match=r"Submit failed \(HTTP 503\): maintenance"):
        await engine._live_submit(order, "paper")
    assert order.status == OrderStatus.PENDING


@pytest.mark.asyncio
async def test_submit_to_venue_routes_live_orders_to_the_broker(monkeypatch):
    engine = _engine(paper=False)
    live = AsyncMock()
    monkeypatch.setattr(engine, "_live_submit", live)
    order = _limit("buy", 2000.0)
    await engine._submit_to_venue(order, "paper")
    live.assert_awaited_once_with(order, "paper")
    assert order.metadata["venue"] == "paper"


def test_format_order_maps_each_order_type_to_the_broker_code():
    engine = _engine()
    broker: dict = {}
    market = Order(id="m", symbol="XAUUSD", side="sell", quantity=1.0, order_type=OrderType.MARKET)
    stop = Order(id="s", symbol="XAUUSD", side="buy", quantity=1.0, order_type=OrderType.STOP, stop_price=2100.0)
    assert engine._format_order(market, broker)["type"] == "MKT"
    assert engine._format_order(market, broker)["side"] == "SELL"
    assert engine._format_order(_limit("buy", 2000.0), broker)["type"] == "LMT"
    stop_payload = engine._format_order(stop, broker)
    assert stop_payload["type"] == "STP"
    assert stop_payload["stopPrice"] == 2100.0


@pytest.mark.asyncio
async def test_limit_order_without_price_is_refused_not_raised():
    """A paper LIMIT order with no price used to raise TypeError in the price comparison.

    It must be rejected with a reason and never filled.
    """
    engine = _engine()
    engine._rng = _ScriptedRng()
    engine.price_cache["XAUUSD"] = _market(2000.0)
    engine._apply_fill = AsyncMock()
    order = Order(
        id="lim-noprice",
        symbol="XAUUSD",
        side="buy",
        quantity=2.0,
        order_type=OrderType.LIMIT,
        price=None,
    )
    order.status = OrderStatus.SUBMITTED

    await engine._simulate_fill(order)

    assert order.status == OrderStatus.REJECTED
    assert order.metadata["reject_reason"] == "limit_without_price"
    engine._apply_fill.assert_not_called()
