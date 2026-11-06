# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from backtesting.engine_config import BacktestConfig, SimulatedBroker


def _config(**overrides: Any) -> BacktestConfig:
    values: dict[str, Any] = {
        "start_date": datetime(2026, 1, 1),
        "end_date": datetime(2026, 1, 10),
        "symbols": ["XAUUSD"],
        "initial_capital": 100_000.0,
        "ticker": "XAUUSD",
        "use_unified_costs": True,
        "slippage_model": "fixed",
        "slippage_pips": 0.0,
        "cost_multiplier": 1.0,
    }
    values.update(overrides)
    return BacktestConfig(**values)


def test_long_round_trip_trade_net_pnl_reconciles_to_account_equity():
    broker = SimulatedBroker(_config())
    entry = broker.place_market_order("XAUUSD", "buy", 1.0, 2000.0)
    exit_ = broker.place_market_order("XAUUSD", "sell", 1.0, 2100.0)

    assert entry["success"] and exit_["success"]
    trade = broker.trades[-1]

    expected_net = 100.0 - entry["commission"] - exit_["commission"]
    assert trade["entry_commission"] == pytest.approx(entry["commission"])
    assert trade["exit_commission"] == pytest.approx(exit_["commission"])
    assert trade["net_pnl"] == pytest.approx(expected_net)
    assert broker.get_equity() == pytest.approx(100_000.0 + expected_net)


def test_short_open_marks_liability_to_market_instead_of_inflating_equity():
    broker = SimulatedBroker(_config())
    entry = broker.place_market_order("XAUUSD", "sell", 1.0, 2000.0)

    assert entry["success"]
    assert broker.positions["XAUUSD"]["side"] == "short"
    assert broker.get_equity() == pytest.approx(100_000.0 - entry["commission"])


def test_short_round_trip_trade_net_pnl_reconciles_to_account_equity():
    broker = SimulatedBroker(_config())
    entry = broker.place_market_order("XAUUSD", "sell", 1.0, 2000.0)
    exit_ = broker.place_market_order("XAUUSD", "buy", 1.0, 1900.0)

    assert entry["success"] and exit_["success"]
    trade = broker.trades[-1]
    expected_net = 100.0 - entry["commission"] - exit_["commission"]

    assert trade["pnl"] == pytest.approx(100.0)
    assert trade["net_pnl"] == pytest.approx(expected_net)
    assert broker.get_equity() == pytest.approx(100_000.0 + expected_net)


def test_overnight_financing_is_attributed_to_closed_trade_and_equity():
    # Reserve cash for entry costs instead of requesting the full cash notional.
    broker = SimulatedBroker(_config())
    entry = broker.place_market_order("XAUUSD", "buy", 90.0, 1000.0)
    assert entry["success"]

    broker.update_time(datetime(2026, 1, 2))
    financing = broker.total_overnight_cost
    assert financing > 0

    exit_ = broker.place_market_order("XAUUSD", "sell", 90.0, 1000.0)
    assert exit_["success"]
    trade = broker.trades[-1]

    expected_net = -(entry["commission"] + exit_["commission"] + financing)
    assert trade["financing"] == pytest.approx(financing)
    assert trade["total_costs"] == pytest.approx(entry["commission"] + exit_["commission"] + financing)
    assert trade["net_pnl"] == pytest.approx(expected_net)
    assert broker.get_equity() == pytest.approx(100_000.0 + expected_net)


def test_partial_close_allocates_entry_commission_and_financing_proportionally():
    broker = SimulatedBroker(_config())
    entry = broker.place_market_order("XAUUSD", "buy", 2.0, 2000.0)
    assert entry["success"]
    broker.update_time(datetime(2026, 1, 2))
    financing_before = broker.total_overnight_cost

    first_exit = broker.place_market_order("XAUUSD", "sell", 1.0, 2050.0)
    assert first_exit["success"]
    first = broker.trades[-1]

    assert first["entry_commission"] == pytest.approx(entry["commission"] / 2.0)
    assert first["financing"] == pytest.approx(financing_before / 2.0)
    assert broker.positions["XAUUSD"]["quantity"] == pytest.approx(1.0)

    second_exit = broker.place_market_order("XAUUSD", "sell", 1.0, 2050.0)
    assert second_exit["success"]
    second = broker.trades[-1]
    assert second["entry_commission"] == pytest.approx(entry["commission"] / 2.0)
    assert second["financing"] == pytest.approx(financing_before / 2.0)
    assert "XAUUSD" not in broker.positions


def test_cost_multiplier_scales_commission_slippage_and_financing():
    base = SimulatedBroker(_config(cost_multiplier=1.0, slippage_pips=3.0))
    stressed = SimulatedBroker(_config(cost_multiplier=3.0, slippage_pips=3.0))

    base_entry = base.place_market_order("XAUUSD", "buy", 1.0, 2000.0)
    stress_entry = stressed.place_market_order("XAUUSD", "buy", 1.0, 2000.0)

    assert stress_entry["commission"] == pytest.approx(base_entry["commission"] * 3.0, rel=1e-3)
    base_slip = base_entry["fill_price"] - 2000.0
    stress_slip = stress_entry["fill_price"] - 2000.0
    assert stress_slip == pytest.approx(base_slip * 3.0)

    base.update_time(datetime(2026, 1, 2))
    stressed.update_time(datetime(2026, 1, 2))
    assert stressed.total_overnight_cost == pytest.approx(base.total_overnight_cost * 3.0)


def test_oversized_close_is_rejected_instead_of_silently_reversing():
    broker = SimulatedBroker(_config())
    assert broker.place_market_order("XAUUSD", "buy", 1.0, 2000.0)["success"]

    result = broker.place_market_order("XAUUSD", "sell", 2.0, 2000.0)

    assert result["success"] is False
    assert "close first" in result["error"]
    assert broker.positions["XAUUSD"]["side"] == "long"
    assert broker.positions["XAUUSD"]["quantity"] == pytest.approx(1.0)


@pytest.mark.parametrize("value", [0.0, -1.0, float("inf"), float("nan")])
def test_cost_multiplier_must_be_finite_and_positive(value):
    with pytest.raises(ValueError):
        _config(cost_multiplier=value)


def test_open_position_at_end_blocks_complete_cost_certification():
    config = _config()
    engine = __import__("backtesting.engine_config", fromlist=["BacktestEngine"]).BacktestEngine(config)

    assert engine.broker.place_market_order("XAUUSD", "buy", 1.0, 2000.0)["success"]
    assert engine.broker.place_market_order("XAUUSD", "sell", 1.0, 2050.0)["success"]
    assert engine.broker.place_market_order("XAUUSD", "buy", 1.0, 2000.0)["success"]
    engine.broker.update_time(datetime(2026, 1, 3))

    result = engine._calculate_results()

    assert result.metrics["open_positions_at_end"] == 1
    assert result.metrics["cost_attribution_complete"] is False
