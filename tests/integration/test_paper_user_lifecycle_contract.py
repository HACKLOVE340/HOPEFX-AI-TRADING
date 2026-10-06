# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.integration


def test_brokerless_paper_trade_lifecycle_feeds_positions_recent_trades_and_performance(monkeypatch):
    """One account: enter -> mark -> partial close -> full close -> reporting.

    This is intentionally below the browser. It proves the backend contract the
    browser consumes without pretending to be deployed-browser evidence.
    """
    from api.auth import TokenPayload
    import api.performance as performance
    import api.trading as trading
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker
    from core.account_registry import AccountResolution

    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    broker = PaperTradingBroker(
        config={"initial_balance": 10_000.0, "slippage_model": "zero"},
        user_id="paper-lifecycle",
        namespace="paper-lifecycle-test",
    )
    # This test is about account semantics, not the separate Redis integration.
    broker._redis_state = None
    asyncio.run(broker.connect())

    resolution = AccountResolution(
        broker,
        isolated=True,
        user_id="paper-lifecycle",
        reason="test isolated paper account",
    )

    class Registry:
        async def resolve(self, _user_id):
            return resolution

    registry = Registry()
    monkeypatch.setattr("core.account_registry.get_account_registry", lambda: registry)

    async def resolve(_user_id):
        return resolution

    monkeypatch.setattr(trading, "_resolve_account", resolve)

    broker.update_market_price("XAUUSD", 2_000.0)
    opened = broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    assert opened.filled_quantity == pytest.approx(2.0)
    [position] = asyncio.run(broker.get_positions())
    assert position.quantity == pytest.approx(2.0)

    broker.update_market_price("XAUUSD", 2_100.0)
    marked = asyncio.run(broker.get_account_info())
    assert marked.balance == pytest.approx(10_000.0)
    assert marked.equity == pytest.approx(10_200.0)
    assert marked.unrealized_pnl == pytest.approx(200.0)

    partial = broker.partial_close_position(position.id or position.symbol, 1.0)
    assert partial["closed_quantity"] == pytest.approx(1.0)
    [remainder] = asyncio.run(broker.get_positions())
    assert remainder.quantity == pytest.approx(1.0)
    assert broker.balance == pytest.approx(10_100.0)

    recent_after_partial = asyncio.run(trading._query_trades("paper-lifecycle", None, 100, 0))
    assert len(recent_after_partial) == 1
    assert recent_after_partial[0].entry_quantity == pytest.approx(1.0)
    assert recent_after_partial[0].realized_pnl == pytest.approx(100.0)

    broker.update_market_price("XAUUSD", 2_200.0)
    assert broker.close_position(remainder.id or remainder.symbol)
    assert asyncio.run(broker.get_positions()) == []
    assert broker.balance == pytest.approx(10_300.0)

    recent = asyncio.run(trading.get_trade_history(
        user=TokenPayload(sub="paper-lifecycle", role="trader"),
        symbol=None,
        limit=100,
        offset=0,
    ))
    assert recent["count"] == 2
    assert sum(row["realized_pnl"] for row in recent["trades"]) == pytest.approx(300.0)
    assert all(row["status"] == "closed" for row in recent["trades"])

    perf = asyncio.run(
        performance.account_performance(TokenPayload(sub="paper-lifecycle", role="trader"))
    )
    assert perf.total_trades == 2
    assert perf.win_rate == pytest.approx(100.0)
    assert perf.avg_return_pct == pytest.approx(1.5)

    curve = asyncio.run(
        performance.account_equity_curve(TokenPayload(sub="paper-lifecycle", role="trader"))
    )
    assert len(curve) >= 4
    assert curve[-1].equity == pytest.approx(10_300.0)
    assert curve[-1].balance == pytest.approx(10_300.0)
