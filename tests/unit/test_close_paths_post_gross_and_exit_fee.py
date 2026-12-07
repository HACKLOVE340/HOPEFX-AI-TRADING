# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every close path hands the books GROSS P&L, the EXIT fee only, and the entry fee apart.

Owner decision (2026-11-23). The executor passed the position tracker's
`commission` — entry fee PLUS exit fee — as the close's fee; with entry fees now
posted at open that counts the entry fee twice. The REST partial close passed the
paper broker's NET P&L with no fee. The REST full close and close-all read P&L
from a bare `True` or a pre-close snapshot, so a paper close posted nothing.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_the_executor_close_posts_gross_pnl_and_only_the_exit_fee():
    from execution.position_tracker import Position, PositionTracker
    from execution.trade_executor import TradeExecutor

    position = Position(
        id="p-1",
        symbol="XAUUSD",
        side="long",
        quantity=1.0,
        entry_price=2000.0,
        current_price=2010.0,
        commission=0.25,
    )
    tracker = PositionTracker()
    await tracker.add_position(position)
    broker = SimpleNamespace(
        close_position=AsyncMock(return_value=True),
        get_last_close_fill_price=lambda _ref: 2010.0,
        get_last_close_commission=lambda _ref: 0.75,
    )
    risk = SimpleNamespace(
        current_balance=10_000.0,
        current_drawdown=0.0,
        _trading_halted=False,
        _halt_reason="",
        notify_position_closed=lambda _symbol: None,
        update_equity=lambda _value: None,
        record_trade_outcome=lambda **_kwargs: None,
    )
    executor = TradeExecutor(broker=broker, risk_manager=risk, position_tracker=tracker)
    posted: list[dict] = []

    def _capture(**kwargs):
        from execution.trade_executor import AccountingState

        posted.append(kwargs)
        return AccountingState.POSTED, None

    executor._post_trade_to_ledger = _capture  # type: ignore[method-assign]
    result = await executor._execute_close({"position_id": "p-1"})

    assert result.success is True
    (close,) = [p for p in posted if p["entry_type"] == "trade_close"]
    assert close["commission"] == pytest.approx(0.75), "the exit fee only — the entry fee was posted at open"
    assert close["entry_commission"] == pytest.approx(0.25), "the entry fee travels apart, for older positions"
    assert close["realized_pnl"] == pytest.approx(10.0), "gross P&L"


def test_the_rest_close_helper_forwards_the_exit_fee_entry_fee_and_basis(monkeypatch):
    import finance.fill_posting as fp
    from api.trading import _post_rest_close_to_ledger

    seen: dict = {}

    def _fake(**kwargs):
        seen.update(kwargs)
        return "posted", None

    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _fake)
    state, _ = asyncio.run(
        _post_rest_close_to_ledger(
            "u1",
            position_id="pos-1",
            closed_quantity=0.5,
            realized_pnl=5.0,
            exit_price=2010.0,
            entry_price=2000.0,
            symbol="XAUUSD",
            side="BUY",
            fill_ref="f1",
            exit_fee=3.5,
            position_entry_fee=14.0,
        )
    )
    assert state == "posted"
    assert seen["commission"] == 3.5 and seen["entry_commission"] == 14.0 and seen["pnl_basis"] == "gross"
    assert seen["realized_pnl"] == 5.0

    # An absent or invalid fee is unknown: None, never 0.0.
    asyncio.run(
        _post_rest_close_to_ledger(
            "u1",
            position_id="pos-1",
            closed_quantity=0.5,
            realized_pnl=-2.0,
            exit_price=2010.0,
            entry_price=2000.0,
            symbol="XAUUSD",
            side="BUY",
            exit_fee="n/a",
            pnl_basis="net",
        )
    )
    assert seen["commission"] is None and seen["entry_commission"] is None and seen["pnl_basis"] == "net"


def test_the_last_close_record_is_read_from_the_paper_broker(monkeypatch):
    from api import trading
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    position_id = broker.positions["XAUUSD"].id
    broker.update_market_price("XAUUSD", 2010.0)
    broker.close_position(position_id)

    async def _resolve(_user):
        return SimpleNamespace(broker=broker, isolated=True)

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    record = asyncio.run(trading._last_close_record("u1", position_id))
    assert record["gross_pnl"] == pytest.approx(10.0)
    assert record["exit_fee"] == pytest.approx(7.0)
    assert asyncio.run(trading._last_close_record("u1", "nothing")) is None

    async def _resolve_plain(_user):
        return SimpleNamespace(broker=SimpleNamespace(), isolated=True)

    monkeypatch.setattr(trading, "_resolve_account", _resolve_plain)
    assert asyncio.run(trading._last_close_record("u1", position_id)) is None, "no accessor -> caller falls back"
