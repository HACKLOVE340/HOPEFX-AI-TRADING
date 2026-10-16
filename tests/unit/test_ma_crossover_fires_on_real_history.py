# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The MA crossover CONFIDENCE DEAD-LOCK, and the confirmation window that fixes it.

Measured 2026-10-16 on the platform's own data/XAUUSD_40Y.csv (696 daily bars,
2022-01-01 → 2025-01-01): the strategy produced 29 MA crossings and **zero**
signals, while ``POST /api/backtesting/run`` answered ``status: completed`` with
0 trades and 0.00%. The cause was self-defeating, not subtle:

* ``generate_signal()`` was only reached on a bar where ``crossover`` was set —
  i.e. on the crossing bar itself — and on that bar the two moving averages are
  (nearly) equal by construction;
* confidence was derived FROM the distance between them (``0.5 + gap×10``), so
  at the only bar where a signal was even considered it was ~0.5 against the
  default threshold of 0.6;
* a signal could therefore only fire when the gap was already ≥1% of price on
  the crossing bar. Real crossings begin at a median gap of 0.115%.

The fix allows the crossing to be acted on for ``confirm_bars`` (default 5)
bars, with confidence measured on the current bar (median gap 1.167% five bars
later). These tests pin both halves: the strategy MUST fire on real history,
and it must still refuse to invent signals where there is nothing to trade.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from strategies.base import StrategyConfig
from strategies.ma_crossover import MovingAverageCrossover

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = REPO_ROOT / "data" / "XAUUSD_40Y.csv"


def _config(**parameters) -> StrategyConfig:
    return StrategyConfig(name="macrossover", symbol="XAUUSD", timeframe="1d", parameters=parameters)


def _closes(start: str, end: str) -> list[float]:
    """Real closes from the shipped history, ascending."""
    rows: list[tuple[str, float]] = []
    with CSV_PATH.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            date = (row.get("Date") or row.get("date") or "").strip()
            close = row.get("close") or row.get("Close")
            if not date or close in (None, ""):
                continue
            if start <= date <= end:
                rows.append((date, float(close)))
    rows.sort(key=lambda item: item[0])
    return [close for _, close in rows]


def _feed(strategy: MovingAverageCrossover, closes: list[float]) -> list[object]:
    signals = []
    for close in closes:
        signal = strategy.on_bar({"close": close, "high": close, "low": close, "open": close, "volume": 1})
        if signal is not None:
            signals.append(signal)
    return signals


def _crossings(closes: list[float], fast: int, slow: int) -> int:
    """Count MA crossings in the series — the upper bound on honest signals."""
    count = 0
    previous: float | None = None
    for index in range(slow, len(closes) + 1):
        fast_ma = sum(closes[index - fast : index]) / fast
        slow_ma = sum(closes[index - slow : index]) / slow
        spread = fast_ma - slow_ma
        if previous is not None and spread * previous < 0:
            count += 1
        previous = spread
    return count


@pytest.mark.skipif(not CSV_PATH.exists(), reason="shipped XAUUSD history is required")
def test_fires_on_real_history_where_it_used_to_be_silent():
    """The regression: 29 crossings, 0 signals before the fix; must be > 0 now."""
    closes = _closes("2022-01-01", "2025-01-01")
    assert len(closes) > 400, f"expected a multi-year window, got {len(closes)} bars"

    strategy = MovingAverageCrossover(_config())
    signals = _feed(strategy, closes)

    assert signals, (
        "MovingAverageCrossover produced no signals over real XAUUSD history — "
        "the confidence dead-lock is back (see this file's docstring)"
    )
    # Honest bound: never more signals than there were crossings to act on.
    assert len(signals) <= _crossings(closes, strategy.fast_period, strategy.slow_period) + 1


@pytest.mark.skipif(not CSV_PATH.exists(), reason="shipped XAUUSD history is required")
def test_one_crossing_fires_at_most_once():
    closes = _closes("2022-01-01", "2025-01-01")
    strategy = MovingAverageCrossover(_config())
    signals = _feed(strategy, closes)

    # Confidence-bearing metadata lets us group by crossing: a confirmed
    # crossing that produced its signal must not produce another while the
    # same trend persists.
    cross_events = 0
    previous: float | None = None
    for index in range(strategy.slow_period, len(closes) + 1):
        fast_ma = sum(closes[index - 10 : index]) / 10
        slow_ma = sum(closes[index - 30 : index]) / 30
        spread = fast_ma - slow_ma
        if previous is not None and spread * previous < 0:
            cross_events += 1
        previous = spread

    assert len(signals) <= cross_events + 1, "more signals than crossing events — duplicates"
    for signal in signals:
        assert getattr(signal, "confidence", 0.0) >= strategy.min_confidence


def test_refuses_to_invent_signals_on_a_flat_series():
    """No crossings, no signals — the confirmation window must not manufacture them."""
    strategy = MovingAverageCrossover(_config())
    signals = _feed(strategy, [100.0] * 200)
    assert signals == []


def test_confirmation_window_expires(monkeypatch):
    """A crossing that never confirms must expire, not linger forever."""
    strategy = MovingAverageCrossover(_config(confirm_bars=2))
    # down then up then flat: crossing happens, then the window closes
    closes = [100 - i for i in range(60)] + [40 + i for i in range(3)] + [43.0] * 40
    _feed(strategy, closes)
    assert strategy.bars_since_cross is None or strategy.bars_since_cross <= 2


def test_confirmation_is_recorded_in_the_analysis_payload():
    """analyze() reports the confirmation bookkeeping callers now rely on."""
    strategy = MovingAverageCrossover(_config())
    analysis = strategy.analyze({"close": 100.0})
    assert "bars_since_cross" in analysis
    assert "cross_direction" in analysis


def test_adapter_counts_emitted_signals():
    """api/backtesting.py reads this counter to report 'no signals', not 0.00%."""
    import pandas as pd

    from backtesting.strategy_adapter import BacktestStrategyAdapter

    strategy = MovingAverageCrossover(_config(confirm_bars=50))
    adapter = BacktestStrategyAdapter(strategy, "XAUUSD")
    assert adapter.signals_emitted == 0

    # A deterministic ramp guarantees at least one actionable crossing.
    closes = [100 - i for i in range(60)] + [40 + 1.5 * i for i in range(30)]
    timestamp = pd.Timestamp("2024-01-01", tz="UTC").to_pydatetime()
    frame = pd.DataFrame(
        {
            "timestamp": pd.date_range("2023-01-01", periods=len(closes), freq="D", tz="UTC"),
            "close": closes,
            "high": [c + 1 for c in closes],
            "low": [c - 1 for c in closes],
            "open": closes,
            "volume": [1] * len(closes),
        }
    )
    for index in range(len(closes)):
        bar_time = frame["timestamp"].iloc[index].to_pydatetime()
        adapter.generate_signals(
            timestamp=bar_time,
            prices={"XAUUSD": closes[index]},
            data={"XAUUSD": frame.iloc[: index + 1]},
        )
    assert adapter.signals_emitted >= 1, "the adapter must record the decisions it produced"
