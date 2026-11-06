from __future__ import annotations

from datetime import datetime

import pytest

from backtesting.engine_config import BacktestConfig, SimulatedBroker
from backtesting.source_execution_costs import SourceExecutionCostBook


def test_cost_book_contains_all_approved_source_symbols() -> None:
    book = SourceExecutionCostBook()
    for symbol in ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCHF"):
        assert book.get("Dukascopy", symbol).source == "Dukascopy"
    for symbol in ("BTC/USD", "ETH/USD"):
        assert book.get("Coinbase Exchange", symbol).fee_bps_per_side == pytest.approx(60.0)


def test_coinbase_market_order_applies_spread_slippage_and_taker_fee() -> None:
    config = BacktestConfig(
        start_date=datetime(2026, 11, 1),
        end_date=datetime(2026, 11, 2),
        symbols=["BTC/USD"],
        ticker="BTC/USD",
        initial_capital=1_000_000.0,
        execution_cost_source="Coinbase Exchange",
        slippage_model="none",
        kelly_fraction=0.0,
    )
    broker = SimulatedBroker(config)
    result = broker.place_market_order("BTC/USD", "buy", 1.0, 100_000.0)
    assert result["success"] is True
    # 5 bps half-spread + 10 bps slippage, applied adversely to the fill.
    assert result["fill_price"] == pytest.approx(100_150.0)
    # 60 bps taker fee on the notional after execution costs.
    assert result["commission"] == pytest.approx(600.9, rel=1e-6)


def test_source_profile_uses_symbol_lot_size_for_financing() -> None:
    config = BacktestConfig(
        start_date=datetime(2026, 11, 1),
        end_date=datetime(2026, 11, 3),
        symbols=["EURUSD"],
        ticker="EURUSD",
        initial_capital=1_000_000.0,
        execution_cost_source="Dukascopy",
        slippage_model="none",
        kelly_fraction=0.0,
        bars_per_day=1.0,
    )
    broker = SimulatedBroker(config)
    assert broker.place_market_order("EURUSD", "buy", 100_000.0, 1.10)["success"]
    broker.update_time(datetime(2026, 11, 2))
    assert broker.total_overnight_cost == pytest.approx(3.20)
    assert broker.positions["EURUSD"]["overnight_cost"] == pytest.approx(3.20)


def test_unknown_profile_symbol_fails_closed() -> None:
    config = BacktestConfig(
        start_date=datetime(2026, 11, 1),
        end_date=datetime(2026, 11, 2),
        symbols=["UNKNOWN"],
        ticker="UNKNOWN",
        execution_cost_source="Dukascopy",
        kelly_fraction=0.0,
    )
    broker = SimulatedBroker(config)
    with pytest.raises(KeyError):
        broker.place_market_order("UNKNOWN", "buy", 1.0, 10.0)
