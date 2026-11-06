# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""shadow.trading_engine: paper fills of live signals, SL/TP closes, paper-vs-live report.

Shadow execution must never touch a broker; these tests exercise only the
in-process simulator. The engine is what execution/hopefx_engine.py runs beside
the live path.
"""

from __future__ import annotations

from typing import Any

import pytest

from shadow.trading_engine import PaperFillSimulator, ShadowTradingEngine


def _engine(balance: float = 10_000.0) -> ShadowTradingEngine:
    return ShadowTradingEngine(initial_balance=balance, seed=7)


def _open(eng: ShadowTradingEngine, signal_id: str = "s1", side: str = "long", **kw: Any):
    params: dict[str, Any] = dict(
        symbol="XAUUSD", side=side, lots=0.5, mid=2000.0, stop_loss=1990.0, take_profit=2020.0
    )
    params.update(kw)
    return eng.on_signal(signal_id=signal_id, **params)


# ── fill simulator ──────────────────────────────────────────────────────────


def test_fill_moves_against_the_trader_for_both_sides():
    sim = PaperFillSimulator(seed=1)
    long_fill, long_bps = sim.simulate("long", 2000.0, 1.0)
    short_fill, short_bps = PaperFillSimulator(seed=1).simulate("short", 2000.0, 1.0)
    assert long_fill > 2000.0 > short_fill
    assert long_bps > 0 and short_bps > 0
    assert long_bps == pytest.approx(short_bps, rel=1e-9)  # same seed -> same cost magnitude


def test_larger_orders_pay_more_impact():
    small_fill, small_bps = PaperFillSimulator(seed=3).simulate("long", 2000.0, 0.01)
    large_fill, large_bps = PaperFillSimulator(seed=3).simulate("long", 2000.0, 500.0)
    assert large_bps > small_bps
    assert large_fill > small_fill


def test_the_simulator_is_deterministic_for_a_seed():
    a = PaperFillSimulator(seed=42).simulate("short", 2350.0, 2.0)
    b = PaperFillSimulator(seed=42).simulate("short", 2350.0, 2.0)
    assert a == b


# ── signal intake ───────────────────────────────────────────────────────────


def test_signals_are_ignored_until_the_engine_is_started():
    eng = _engine()
    assert _open(eng) is None
    assert eng.health()["total_trades"] == 0


@pytest.mark.asyncio
async def test_a_started_engine_fills_and_tracks_an_open_position():
    eng = _engine()
    await eng.start()
    fill = _open(eng)
    assert fill is not None and fill.closed is False
    assert fill.requested == 2000.0 and fill.fill_price != 2000.0
    health = eng.health()
    assert health["started"] is True
    assert health["total_trades"] == 1 and health["open_positions"] == 1


@pytest.mark.asyncio
async def test_non_positive_size_or_price_is_refused():
    eng = _engine()
    await eng.start()
    assert _open(eng, lots=0.0) is None
    assert _open(eng, mid=0.0) is None
    assert eng.health()["total_trades"] == 0


@pytest.mark.asyncio
async def test_stop_marks_the_engine_not_started_and_refuses_new_signals():
    eng = _engine()
    await eng.start()
    await eng.stop()
    assert eng.health()["started"] is False
    assert _open(eng) is None


# ── SL / TP ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_long_hitting_take_profit_closes_with_positive_pnl():
    eng = _engine()
    await eng.start()
    fill = _open(eng, side="long", lots=1.0, mid=2000.0, stop_loss=1990.0, take_profit=2020.0)
    eng.on_tick(2021.0)
    assert fill.closed is True and fill.close_price == 2021.0
    assert fill.pnl > 0
    assert eng.health()["open_positions"] == 0
    assert eng.health()["balance"] > 10_000.0


@pytest.mark.asyncio
async def test_a_long_hitting_stop_loss_closes_with_negative_pnl():
    eng = _engine()
    await eng.start()
    fill = _open(eng, side="long", lots=1.0, stop_loss=1990.0, take_profit=2020.0)
    eng.on_tick(1989.0)
    assert fill.closed is True and fill.pnl < 0


@pytest.mark.asyncio
async def test_a_short_is_closed_on_its_stop_above_and_its_target_below():
    eng = _engine()
    await eng.start()
    stopped = _open(eng, signal_id="a", side="short", stop_loss=2010.0, take_profit=1980.0)
    eng.on_tick(2011.0)
    assert stopped.closed and stopped.pnl < 0

    target = _open(eng, signal_id="b", side="short", stop_loss=2010.0, take_profit=1980.0)
    eng.on_tick(1979.0)
    assert target.closed and target.pnl > 0


@pytest.mark.asyncio
async def test_a_price_between_the_levels_leaves_the_position_open_and_bad_ticks_are_ignored():
    eng = _engine()
    await eng.start()
    fill = _open(eng)
    eng.on_tick(2005.0)
    eng.on_tick(0.0)
    eng.on_tick(-1.0)
    assert fill.closed is False
    assert eng.health()["open_positions"] == 1


@pytest.mark.asyncio
async def test_drawdown_is_measured_from_the_peak_equity():
    eng = _engine(balance=10_000.0)
    await eng.start()
    _open(eng, signal_id="win", lots=1.0, stop_loss=1990.0, take_profit=2020.0)
    eng.on_tick(2021.0)  # equity peaks above start
    _open(eng, signal_id="loss", lots=1.0, stop_loss=1990.0, take_profit=2020.0)
    eng.on_tick(1989.0)  # loss from the new equity
    health = eng.health()
    assert health["drawdown_pct"] > 0
    assert health["equity"] < eng._peak


# ── paper vs live ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_comparison_report_shows_the_gap_to_live():
    eng = _engine()
    await eng.start()
    _open(eng, signal_id="x", lots=1.0, stop_loss=1990.0, take_profit=2020.0)
    eng.on_tick(2021.0)
    shadow_pnl = eng.health()["pnl"]
    eng.on_live_close(signal_id="x", live_pnl=shadow_pnl - 5.0)
    report = eng.get_comparison_report()
    assert report["shadow_trades"] == 1
    assert report["live_trades"] == 1
    assert report["pnl_gap"] == pytest.approx(5.0, abs=0.01)
    assert report["slippage_model_accuracy"] == 0.0  # fewer than two paired observations


@pytest.mark.asyncio
async def test_live_slippage_pairs_feed_an_r_squared_that_rewards_a_good_model():
    eng = _engine()
    await eng.start()
    fills = []
    for i, lots in enumerate((0.5, 1.0, 1.5, 2.0)):
        fills.append(_open(eng, signal_id=f"s{i}", lots=lots))
    for f, live in zip(fills, (f.slippage_bps for f in fills), strict=True):
        eng.on_live_close(signal_id=f.signal_id, live_pnl=0.0, live_slippage_bps=live)
    assert eng.get_comparison_report()["slippage_model_accuracy"] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_a_poor_slippage_model_scores_low_and_never_negative():
    eng = _engine()
    await eng.start()
    for i in range(3):
        _open(eng, signal_id=f"s{i}", lots=1.0)
    for i, live in enumerate((500.0, -300.0, 900.0)):
        eng.on_live_close(signal_id=f"s{i}", live_pnl=0.0, live_slippage_bps=live)
    r2 = eng._slippage_accuracy()
    assert r2 == 0.0  # clamped at zero, not negative


def test_zero_variance_live_slippage_reports_a_perfect_fit_only_when_exact():
    eng = _engine()
    eng._fills.extend(
        [
            _fill("a", 0.0, 0.0),
            _fill("b", 0.0, 0.0),
        ]
    )
    assert eng._slippage_accuracy() == 1.0


def _fill(sig: str, shadow_bps: float, live_bps: float):
    from datetime import UTC, datetime

    from shadow.trading_engine import ShadowFill

    return ShadowFill(
        signal_id=sig,
        symbol="XAUUSD",
        side="long",
        lots=1.0,
        requested=2000.0,
        fill_price=2000.0,
        slippage_bps=shadow_bps,
        timestamp=datetime.now(UTC),
        live_slippage_bps=live_bps,
    )
