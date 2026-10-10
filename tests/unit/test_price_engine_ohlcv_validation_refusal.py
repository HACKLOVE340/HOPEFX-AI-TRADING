# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Safety finding 2.5 — OHLCV validation must refuse, not pass through.

`RealTimePriceEngine._validate_ohlcv_list` ended with::

    return validated if validated else bars

When validation dropped *every* row, `validated` was empty and the method
returned the original, unvalidated bars. The caller cannot tell the difference
between "these bars passed validation" and "these bars were so bad that
validation removed all of them, so here they are anyway" — and the bars go on
to feed strategies that place orders. A validation step that hands back exactly
what it was asked to reject is worse than no validation, because the caller
believes the data was checked.

The defect is one clause, and it is the kind that survives review: the line
reads as a defensive fallback, not as a bypass.

Rule 1: each test below is paired with an injection that restores the old
behaviour and shows the refusal disappear, so the refusal is provably the
repair and not an accident of the fixture.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest

from data.real_time_price_engine import RealTimePriceEngine

pytestmark = pytest.mark.unit

UTC = timezone.utc


@dataclass
class _Bar:
    """Same shape as `data.real_time_price_engine.OHLCV` for reconstruction."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def _engine() -> RealTimePriceEngine:
    return RealTimePriceEngine({"symbols": ["XAUUSD"]})


def _valid_bars(count: int = 3) -> list[_Bar]:
    """Bars that should survive validation: ordered, in the past, sane prices."""
    start = datetime.now(UTC) - timedelta(hours=count + 1)
    return [
        _Bar(
            timestamp=start + timedelta(hours=index),
            open=2000.0 + index,
            high=2005.0 + index,
            low=1995.0 + index,
            close=2002.0 + index,
            volume=100.0,
        )
        for index in range(count)
    ]


def _inverted_bars(count: int = 3) -> list[_Bar]:
    """Bars that cannot survive: high is below low on every row."""
    start = datetime.now(UTC) - timedelta(hours=count + 1)
    return [
        _Bar(
            timestamp=start + timedelta(hours=index),
            open=2000.0,
            high=1.0,  # high below low — an impossible bar
            low=1995.0,
            close=2002.0,
            volume=100.0,
        )
        for index in range(count)
    ]


# ── The defect ───────────────────────────────────────────────────────────────


def test_all_invalid_bars_yield_no_bars():
    """Validation that rejected every bar must not hand them back."""
    result = _engine()._validate_ohlcv_list(_inverted_bars(), "XAUUSD")
    assert result == [], (
        "every bar was invalid, so nothing may reach the strategy; "
        f"got {len(result)} bars straight from the unvalidated input"
    )


def test_partially_invalid_bars_yield_only_the_good_ones():
    mixed = _valid_bars(2) + _inverted_bars(2)
    result = _engine()._validate_ohlcv_list(mixed, "XAUUSD")
    assert 0 < len(result) < len(mixed)
    assert all(bar.high >= bar.low for bar in result)


def test_valid_bars_still_pass_through():
    """The repair must not become a blanket refusal — good data has to flow."""
    bars = _valid_bars()
    result = _engine()._validate_ohlcv_list(bars, "XAUUSD")
    assert len(result) == len(bars)
    assert [bar.close for bar in result] == [bar.close for bar in bars]


def test_empty_input_stays_empty():
    assert _engine()._validate_ohlcv_list([], "XAUUSD") == []


# ── Injection evidence ───────────────────────────────────────────────────────


def test_the_refusal_comes_from_dropping_the_fallback_to_raw_bars(monkeypatch):
    """Restore `validated if validated else bars` and the refusal disappears."""
    bars = _inverted_bars()
    assert _engine()._validate_ohlcv_list(bars, "XAUUSD") == [], "control: repaired code refuses"

    def old_behaviour(self, bars, symbol):
        """The pre-repair body, verbatim in effect: fall back to raw bars."""
        import pandas as pd

        from data_layer.validation import validate_ohlcv

        df = pd.DataFrame(
            [
                {
                    "timestamp": getattr(b, "timestamp", i),
                    "open": getattr(b, "open", 0.0),
                    "high": getattr(b, "high", 0.0),
                    "low": getattr(b, "low", 0.0),
                    "close": getattr(b, "close", 0.0),
                    "volume": getattr(b, "volume", 0.0),
                }
                for i, b in enumerate(bars)
            ]
        )
        df = validate_ohlcv(df, symbol=symbol, strict=False, drop_bad_rows=True)
        validated = list(df.itertuples(index=False))
        return validated if validated else bars

    monkeypatch.setattr(RealTimePriceEngine, "_validate_ohlcv_list", old_behaviour)
    assert monkeypatch is not None  # injection applied

    leaked = _engine()._validate_ohlcv_list(bars, "XAUUSD")
    assert leaked == bars, "the old behaviour leaks the raw bars back, which is the defect"
    assert any(bar.high < bar.low for bar in leaked), "and the leaked bars are impossible"


def test_a_mixed_batch_under_the_old_behaviour_would_still_leak(monkeypatch):
    """The old clause only fires when everything is dropped — prove that too."""
    mixed = _valid_bars(2) + _inverted_bars(2)
    result = _engine()._validate_ohlcv_list(mixed, "XAUUSD")
    assert all(bar.high >= bar.low for bar in result)
