# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Signal execution must retain the brackets used by risk sizing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from brokers.base import MarketOrderResult, OrderStatus
from brokers.paper_trading import PaperTradingBroker
from core import signal_engine


@pytest.fixture(autouse=True)
def allow_clean_store(monkeypatch):
    from execution import unreconciled_fills

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", lambda _symbol: None)


@pytest.mark.asyncio
@pytest.mark.parametrize("mark,balance", [(1980, 9960), (2050, 10100)])
async def test_signal_fill_keeps_brackets_and_closes_with_realized_outcome(monkeypatch, mark, balance):
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    broker = PaperTradingBroker(initial_balance=10000, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000)
    payload = {"confidence": 0.8, "entry_price": 2000, "stop_loss": 1990, "take_profit": 2040}
    await signal_engine._place_order_and_notify(broker, SimpleNamespace(), "XAUUSD", "BUY", 2, payload)
    assert broker.positions["XAUUSD"].stop_loss == pytest.approx(1990)
    assert broker.positions["XAUUSD"].take_profit == pytest.approx(2040)
    broker.update_market_price("XAUUSD", mark)
    assert not broker.positions
    assert broker.balance == pytest.approx(balance)
    assert len(broker._closed_trades) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [OrderStatus.PENDING, OrderStatus.REJECTED, "accepted", None])
async def test_signal_acknowledgement_never_counts_as_a_fill(monkeypatch, status):
    class Venue:
        async def place_market_order(self, **kwargs):
            return MarketOrderResult("ack", 0, 0, status)

    fills = []
    monkeypatch.setattr(signal_engine, "_record_paper_gate_fill", lambda: fills.append("fill"))
    await signal_engine._place_order_and_notify(
        Venue(), SimpleNamespace(), "XAUUSD", "BUY", 2, {"confidence": 0.8, "entry_price": 2000}
    )
    assert fills == []


@pytest.mark.asyncio
async def test_signal_partial_fill_reports_the_measured_quantity(monkeypatch):
    class Venue:
        async def place_market_order(self, **kwargs):
            return MarketOrderResult("partial", 2000, 0.5, "partial")

    reported = []

    async def capture(state, symbol, direction, quantity, order, payload):
        reported.append(quantity)

    monkeypatch.setattr(signal_engine, "_broadcast_fill", capture)
    await signal_engine._place_order_and_notify(
        Venue(), SimpleNamespace(), "XAUUSD", "BUY", 2, {"confidence": 0.8, "entry_price": 2000}
    )
    assert reported == pytest.approx([0.5])


@pytest.mark.asyncio
@pytest.mark.parametrize("order_id,quantity,price", [("", 0.5, 2000), ("fill", True, 2000), ("fill", 0.5, True)])
async def test_signal_unidentified_or_boolean_fill_never_counts(monkeypatch, order_id, quantity, price):
    class Venue:
        async def place_market_order(self, **kwargs):
            return MarketOrderResult(order_id, price, quantity, "filled")

    fills = []
    monkeypatch.setattr(signal_engine, "_record_paper_gate_fill", lambda: fills.append("fill"))
    await signal_engine._place_order_and_notify(
        Venue(), SimpleNamespace(), "XAUUSD", "BUY", 2, {"confidence": 0.8, "entry_price": 2000}
    )
    assert fills == []
