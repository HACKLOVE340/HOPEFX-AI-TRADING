# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Brain decision, regime and exposure paths (brain/brain.py).

Covers the regime detector on both numeric backends and its failure exits, the
strategy-decision step (no manager, signals published and executed, timeout
logged once per interval, generic failure), exposure reduction (closes the
worse half, survives a failing close), periodic logging, pause, and the cycle
timing sleep. The broker, price feed and strategy manager are mocks.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import brain.brain as brain_mod
from brain.brain import HOPEFXBrain, MarketRegime, SystemState

pytestmark = pytest.mark.unit


def _bars(n: int, start: float = 1.0, step: float = 0.01):
    return [
        SimpleNamespace(close=start + i * step, high=start + i * step + 0.002, low=start + i * step - 0.002)
        for i in range(n)
    ]


@pytest.fixture
def brain():
    return HOPEFXBrain(config={"max_decision_history": 100})


# ── regime detection ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_regime_is_unknown_without_a_price_feed(brain):
    brain.price_engine = None
    assert await brain._detect_regime("XAUUSD") is MarketRegime.UNKNOWN


@pytest.mark.asyncio
async def test_regime_is_unknown_when_the_feed_raises(brain):
    brain.price_engine = MagicMock(get_ohlcv=AsyncMock(side_effect=ConnectionError("feed down")))
    assert await brain._detect_regime("XAUUSD") is MarketRegime.UNKNOWN


@pytest.mark.asyncio
async def test_regime_is_unknown_with_too_few_bars(brain):
    brain.price_engine = MagicMock(get_ohlcv=AsyncMock(return_value=_bars(5)))
    assert await brain._detect_regime("XAUUSD") is MarketRegime.UNKNOWN


@pytest.mark.asyncio
async def test_regime_is_unknown_when_the_bars_are_malformed(brain):
    malformed = [SimpleNamespace(close=1.0) for _ in range(30)]  # no high/low
    brain.price_engine = MagicMock(get_ohlcv=AsyncMock(return_value=malformed))
    assert await brain._detect_regime("XAUUSD") is MarketRegime.UNKNOWN


@pytest.mark.asyncio
async def test_regime_uses_the_numpy_detector_when_numpy_is_available(brain, monkeypatch):
    brain.price_engine = MagicMock(get_ohlcv=AsyncMock(return_value=_bars(30)))
    monkeypatch.setattr(brain_mod, "NUMPY_AVAILABLE", True)
    result = await brain._detect_regime("XAUUSD")
    assert isinstance(result, MarketRegime)
    assert result is brain._detect_regime_numpy(
        [b.close for b in _bars(30)], [b.high for b in _bars(30)], [b.low for b in _bars(30)]
    )


@pytest.mark.asyncio
async def test_regime_uses_the_python_detector_without_numpy(brain, monkeypatch):
    brain.price_engine = MagicMock(get_ohlcv=AsyncMock(return_value=_bars(30)))
    monkeypatch.setattr(brain_mod, "NUMPY_AVAILABLE", False)
    result = await brain._detect_regime("XAUUSD")
    assert result is brain._detect_regime_python(
        [b.close for b in _bars(30)], [b.high for b in _bars(30)], [b.low for b in _bars(30)]
    )


def test_both_detectors_read_a_steady_rise_as_a_trend(brain):
    closes = [1.0 + i * 0.01 for i in range(30)]
    highs = [c + 0.002 for c in closes]
    lows = [c - 0.002 for c in closes]
    assert brain._detect_regime_numpy(closes, highs, lows) is not MarketRegime.UNKNOWN
    assert brain._detect_regime_python(closes, highs, lows) is not MarketRegime.UNKNOWN


@pytest.mark.asyncio
async def test_analyze_regimes_is_skipped_inside_the_check_interval(brain):
    brain.price_engine = MagicMock(symbols=["XAUUSD"])
    brain._detect_regime = AsyncMock(return_value=MarketRegime.UNKNOWN)
    brain.last_regime_check = time.time()  # just checked
    await brain._analyze_market_regimes()
    brain._detect_regime.assert_not_awaited()


@pytest.mark.asyncio
async def test_analyze_regimes_checks_every_symbol_when_due(brain):
    brain.price_engine = MagicMock(symbols=["XAUUSD", "EURUSD"])
    brain._detect_regime = AsyncMock(return_value=MarketRegime.UNKNOWN)
    brain.last_regime_check = 0.0
    await brain._analyze_market_regimes()
    assert [c.args[0] for c in brain._detect_regime.await_args_list] == ["XAUUSD", "EURUSD"]


# ── strategy decisions ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_strategy_manager_means_no_signals_and_no_orders(brain, caplog):
    brain.strategy_manager = None
    execute = AsyncMock()
    brain._execute_signal = execute
    await brain._make_strategy_decisions()
    execute.assert_not_awaited()
    assert "strategy_manager is None" in caplog.text


@pytest.mark.asyncio
async def test_each_signal_is_published_then_executed_up_to_five(brain):
    signals = [{"id": i} for i in range(7)]
    brain.strategy_manager = MagicMock(generate_signals=AsyncMock(return_value=signals))
    brain._publish_to_signal_service = MagicMock()
    brain._execute_signal = AsyncMock()

    await brain._make_strategy_decisions()

    assert brain._publish_to_signal_service.call_count == 5
    assert brain._execute_signal.await_count == 5
    executed = [c.args[0] for c in brain._execute_signal.await_args_list]
    assert executed == signals[:5]


@pytest.mark.asyncio
async def test_a_strategy_timeout_is_logged_at_info_once_per_interval(brain, monkeypatch, caplog):
    brain.strategy_manager = MagicMock(generate_signals=AsyncMock(side_effect=TimeoutError))
    # -inf, not 0.0: the brain compares against time.monotonic(), which on a
    # freshly booted CI runner can be smaller than the log interval, so a 0.0
    # start would read as "logged recently" and the first timeout would be
    # DEBUG.
    monkeypatch.setattr(brain_mod, "_decision_timeout_last_logged", float("-inf"))
    with caplog.at_level("DEBUG"):
        await brain._make_strategy_decisions()  # first: logged at INFO
        await brain._make_strategy_decisions()  # second, inside the interval: DEBUG only
    info = [r for r in caplog.records if r.levelname == "INFO" and "timeout" in r.getMessage()]
    assert len(info) == 1


@pytest.mark.asyncio
async def test_a_strategy_error_is_logged_and_does_not_stop_the_cycle(brain, caplog):
    brain.strategy_manager = MagicMock(generate_signals=AsyncMock(side_effect=ValueError("bad model")))
    await brain._make_strategy_decisions()
    assert "Strategy decision error" in caplog.text


# ── exposure reduction ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_reduce_exposure_does_nothing_without_a_broker(brain):
    brain.broker = None
    await brain._reduce_exposure()  # must return without error


@pytest.mark.asyncio
async def test_reduce_exposure_closes_the_worse_half_of_the_book(brain):
    positions = {
        "a": {"id": "a", "unrealized_pnl": -50.0},
        "b": {"id": "b", "unrealized_pnl": 20.0},
        "c": {"id": "c", "unrealized_pnl": -10.0},
        "d": {"id": "d", "unrealized_pnl": 5.0},
    }
    brain.state.active_positions = positions
    brain.broker = MagicMock(close_position=AsyncMock(return_value=True))
    await brain._reduce_exposure()
    closed = [c.args[0] for c in brain.broker.close_position.await_args_list]
    assert closed == ["a", "c"]  # the two worst P&L, worst first


@pytest.mark.asyncio
async def test_reduce_exposure_closes_one_position_from_a_single_position_book(brain):
    brain.state.active_positions = {"only": {"id": "only", "unrealized_pnl": -1.0}}
    brain.broker = MagicMock(close_position=AsyncMock(return_value=True))
    await brain._reduce_exposure()
    brain.broker.close_position.assert_awaited_once_with("only")


@pytest.mark.asyncio
async def test_reduce_exposure_keeps_going_when_one_close_fails(brain):
    brain.state.active_positions = {
        "a": {"id": "a", "unrealized_pnl": -5.0},
        "b": {"id": "b", "unrealized_pnl": -4.0},
        "c": {"id": "c", "unrealized_pnl": 9.0},
        "d": {"id": "d", "unrealized_pnl": 8.0},
    }
    broker = MagicMock()
    broker.close_position = AsyncMock(side_effect=[RuntimeError("venue down"), True])
    brain.broker = broker
    await brain._reduce_exposure()  # the first failure is logged; the second close still happens
    assert broker.close_position.await_count == 2


@pytest.mark.asyncio
async def test_reduce_exposure_with_no_positions_closes_nothing(brain):
    brain.state.active_positions = {}
    brain.broker = MagicMock(close_position=AsyncMock())
    await brain._reduce_exposure()
    brain.broker.close_position.assert_not_awaited()


# ── pause and periodic state ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pause_trading_pauses_monitors_and_notifies(brain):
    brain._safe_notify = AsyncMock()
    await brain._pause_trading()
    assert brain._paused is True
    assert brain.state.system_state == SystemState.PAUSED
    brain._safe_notify.assert_awaited_once_with("warning", "Trading paused due to risk limit", {})


@pytest.mark.asyncio
async def test_periodic_state_summary_is_logged(brain, caplog):
    brain._cycle_times.extend([0.01, 0.03])
    with caplog.at_level("INFO"):
        await brain._log_periodic_state()
    assert "State Summary" in caplog.text
    assert "Circuit: CLOSED" in caplog.text


@pytest.mark.asyncio
async def test_periodic_state_summary_survives_a_failing_state_read(brain, caplog):
    brain.state.to_dict = MagicMock(side_effect=RuntimeError("corrupt state"))
    await brain._log_periodic_state()
    assert "Error logging state" in caplog.text


# ── cycle timing ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cycle_timing_records_the_cycle_and_sleeps_out_the_remainder(brain):
    brain._target_cycle_time = 0.05
    started = time.time()
    await brain._maintain_cycle_timing(started)
    assert brain._cycle_times and brain._cycle_times[-1] >= 0
    assert time.time() - started >= 0.04


@pytest.mark.asyncio
async def test_cycle_timing_returns_at_once_when_shutdown_is_already_set(brain):
    brain._target_cycle_time = 5.0
    brain._shutdown_event.set()
    started = time.time()
    await brain._maintain_cycle_timing(started)
    assert time.time() - started < 1.0


@pytest.mark.asyncio
async def test_cycle_timing_does_not_sleep_when_the_cycle_overran(brain):
    brain._target_cycle_time = 0.0
    started = time.time()
    await brain._maintain_cycle_timing(started)
    assert time.time() - started < 0.5
