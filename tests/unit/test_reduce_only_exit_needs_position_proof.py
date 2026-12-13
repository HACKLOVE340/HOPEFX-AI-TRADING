# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A ``reduce_only`` flag cannot carry an order past the unreconciled-fill barrier.

PR #442 review (Copilot): the OMS, ExecutionEngine and AsyncExecutionEngine
exempted any order whose metadata said ``reduce_only`` or ``protective_exit``
from the durable fill barrier, without looking at the position. A BUY marked
reduce-only on a frozen symbol with no short position was sent as an ordinary
market BUY, opening new exposure while the symbol was frozen.

These tests run the REAL guard (``ensure_symbol_unblocked``) against the
isolated store from ``tests/unit/conftest.py``, with a persisted unresolved
fill, through each order caller. The flag is honoured only when the venue's
actual positions prove a quantity-bounded reduction.
"""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal

import pytest

pytestmark = pytest.mark.unit


def _freeze(symbol: str = "XAU_USD") -> None:
    """Persist one unresolved broker-confirmed fill through the real store."""
    from finance import unreconciled_fills as store

    store.record_unreconciled_fill(
        account_id="acct-1", order_ref=f"ord-{uuid.uuid4().hex[:6]}", symbol=symbol, side="buy", quantity="0.5"
    )


class _Broker:
    """Records every order; reports the positions it is given."""

    def __init__(self, positions=None, *, unreadable: bool = False):
        self.positions = positions or []
        self.unreadable = unreadable
        self.sent: list[dict] = []

    async def get_positions(self):
        if self.unreadable:
            raise ConnectionError("venue down")
        return self.positions

    async def place_order(self, request):
        self.sent.append(request)
        return {"status": "accepted", "order_id": "b-1"}


def _short(qty: float, symbol: str = "XAUUSD"):
    return {"symbol": symbol, "side": "SELL", "quantity": qty}


def _long(qty: float, symbol: str = "XAUUSD"):
    return {"symbol": symbol, "side": "BUY", "quantity": qty}


# ── The helper ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("side", "qty", "positions", "expected"),
    [
        ("BUY", 1, [_short(2)], True),  # closes part of a short
        ("BUY", 2, [_short(2)], True),  # closes the whole short
        ("BUY", 3, [_short(2)], False),  # would reverse into a long
        ("BUY", 1, [], False),  # nothing held: opens exposure
        ("BUY", 1, [_long(2)], False),  # adds to a long
        ("SELL", 1, [_long(2, "xau/usd")], True),  # canonical symbol match
        ("SELL", 1, [_long(2, "EURUSD")], False),  # other instrument
        ("BUY", 1, [{"symbol": "XAUUSD", "quantity": -2}], True),  # signed net, no side field
        ("BUY", 1, [{"symbol": "XAUUSD", "side": "???", "quantity": 2}], False),  # unreadable row
        ("BUY", 0, [_short(2)], False),
        ("HOLD", 1, [_short(2)], False),
    ],
)
def test_reduction_is_proven_only_by_the_actual_position(side, qty, positions, expected):
    from execution.unreconciled_fills import reduction_is_proven

    assert reduction_is_proven(symbol="XAU_USD", side=side, quantity=qty, positions=positions) is expected


# ── OMS ──────────────────────────────────────────────────────────────────────


def _oms_order(oms, *, side="BUY", qty="1", metadata=None):
    return oms.create_order(
        symbol="XAUUSD",
        side=side,
        order_type="MARKET",
        quantity=Decimal(qty),
        metadata=dict(metadata or {}),
    )


@pytest.mark.asyncio
async def test_oms_refuses_reduce_only_buy_that_would_open_exposure_on_a_frozen_symbol():
    from execution.oms import OrderLifecycleManager, OrderStatus

    _freeze()
    broker = _Broker(positions=[])  # no short to reduce
    oms = OrderLifecycleManager(broker=broker)
    order = _oms_order(oms, metadata={"reduce_only": True})
    oms.submit_order(order.id)
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert broker.sent == []
    assert oms.orders[order.id].status == OrderStatus.REJECTED


@pytest.mark.asyncio
async def test_oms_refuses_protective_exit_that_would_reverse_the_position():
    from execution.oms import OrderLifecycleManager, OrderStatus

    _freeze()
    broker = _Broker(positions=[_short(0.5)])
    oms = OrderLifecycleManager(broker=broker)
    order = _oms_order(oms, qty="1", metadata={"protective_exit": True})
    oms.submit_order(order.id)
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert broker.sent == []
    assert oms.orders[order.id].status == OrderStatus.REJECTED


@pytest.mark.asyncio
async def test_oms_refuses_flagged_exit_when_the_position_cannot_be_read():
    from execution.oms import OrderLifecycleManager, OrderStatus

    _freeze()
    broker = _Broker(unreadable=True)
    oms = OrderLifecycleManager(broker=broker)
    order = _oms_order(oms, metadata={"reduce_only": True})
    oms.submit_order(order.id)
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert broker.sent == []
    assert oms.orders[order.id].status == OrderStatus.REJECTED


@pytest.mark.asyncio
async def test_oms_sends_a_proven_reduction_on_a_frozen_symbol():
    from execution.oms import OrderLifecycleManager, OrderStatus

    _freeze()
    broker = _Broker(positions=[_short(2)])
    oms = OrderLifecycleManager(broker=broker)
    order = _oms_order(oms, qty="1", metadata={"reduce_only": True})
    assert oms.submit_order(order.id) is True
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert len(broker.sent) == 1
    assert oms.orders[order.id].status == OrderStatus.NEW


def test_oms_refuses_an_unflagged_entry_through_the_real_guard():
    from execution.oms import OrderLifecycleManager

    _freeze()
    oms = OrderLifecycleManager(broker=_Broker())
    order = _oms_order(oms)
    assert oms.submit_order(order.id) is False


def test_oms_fails_closed_when_the_real_store_cannot_be_read(monkeypatch):
    import finance.unreconciled_fills as store
    from execution.oms import OrderLifecycleManager

    def broken_factory():
        raise RuntimeError("database down")

    monkeypatch.setattr(store, "_session_factory", broken_factory)
    oms = OrderLifecycleManager(broker=_Broker())
    order = _oms_order(oms)
    assert oms.submit_order(order.id) is False


# ── ExecutionEngine ──────────────────────────────────────────────────────────


async def _engine_with_positions(positions):
    from execution.engine import ExecutionEngine
    from tests.unit.test_execution_engine import _make_broker_manager, _make_risk_manager

    broker = _make_broker_manager()

    async def get_positions():
        return positions

    broker.get_positions = get_positions
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()
    return engine


def _flagged_request(side="BUY", qty=0.1, flag="reduce_only"):
    from execution.engine import ExecutionRequest

    return ExecutionRequest(symbol="XAUUSD", side=side, quantity=qty, price=1950.0, metadata={flag: True})


@pytest.mark.asyncio
async def test_engine_blocks_reduce_only_buy_that_would_open_exposure_on_a_frozen_symbol():
    from execution.engine import ExecutionStatus

    _freeze()
    engine = await _engine_with_positions([])
    report = await engine._check_pre_submission_guards(_flagged_request(), 0.0)
    assert report is not None
    assert report.status == ExecutionStatus.BLOCKED
    assert "UNRECONCILED_FILL" in report.message


@pytest.mark.asyncio
async def test_engine_lets_a_proven_reduction_past_the_barrier():
    _freeze()
    engine = await _engine_with_positions([_short(0.5)])
    report = await engine._check_pre_submission_guards(_flagged_request(qty=0.1), 0.0)
    assert report is None or "UNRECONCILED_FILL" not in report.message


# ── AsyncExecutionEngine ─────────────────────────────────────────────────────


def _async_engine(positions):
    from execution.async_engine import AsyncExecutionEngine

    engine = AsyncExecutionEngine(
        broker_configs=[{"name": "b", "rate_limit": 5, "url": "http://localhost:9999"}],
        paper_mode=True,
        paper_rng_seed=1,
    )

    async def get_positions(*, fresh=False):
        assert fresh, "the exit proof must read the venues, not the 1-second cache"
        return positions

    engine.get_positions = get_positions
    return engine


def _async_order(side="buy", qty=1.0, metadata=None):
    from execution.async_engine import Order, OrderType

    return Order(
        id=str(uuid.uuid4()),
        symbol="XAU/USD",
        side=side,
        quantity=qty,
        order_type=OrderType.MARKET,
        metadata=dict(metadata or {}),
    )


@pytest.mark.asyncio
async def test_async_engine_refuses_reduce_only_buy_that_would_open_exposure():
    _freeze()
    engine = _async_engine([])
    allowed, reason = await engine._pre_trade_check(_async_order(metadata={"reduce_only": True}))
    assert not allowed
    assert "unreconciled_fill_gate_refused" in reason


@pytest.mark.asyncio
async def test_async_engine_allows_a_proven_flatten_on_a_frozen_symbol():
    _freeze()
    engine = _async_engine([{"symbol": "XAU/USD", "quantity": -2.0}])
    allowed, reason = await engine._pre_trade_check(_async_order(qty=2.0, metadata={"flatten": True}))
    assert allowed, reason
