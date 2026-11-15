# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A late-listed symbol must not be eaten by the calibration tail.

The trainer reserved a calibration tail with
`groupby("symbol").tail(max(30, int(fraction * len(train_frame))))`, where the
length was the WHOLE frame's. On this repo's panel — gold from 1999, BTCUSD and
ETHUSD from 2019 — the pooled tail was longer than crypto's entire history, so
crypto was consumed by calibration and contributed nothing to the fit. Measured
before the fix, in the final walk-forward fold: BTCUSD and ETHUSD kept 10 rows
each for fitting while XAUUSD kept 4,348.

That is a training bug that reads as a result: the archived per-symbol crypto
accuracy was blamed on crypto's features when the model had barely seen crypto.
"""

from __future__ import annotations

import pandas as pd
import pytest

from scripts.train_multisymbol_adaptive import _calibration_tail


def _panel(rows_per_symbol: dict[str, int]) -> pd.DataFrame:
    """A long panel with a UNIQUE row index — the real one is `DataFrame.loc`-based,
    and a duplicated index makes `.loc[picked]` return a different frame than the
    one that was measured."""
    frames = []
    offset = 0
    for symbol, count in rows_per_symbol.items():
        frames.append(
            pd.DataFrame(
                {
                    "symbol": [symbol] * count,
                    "timestamp": pd.date_range("2020-01-01", periods=count, freq="D", tz="UTC"),
                    "row_index": range(offset, offset + count),
                }
            )
        )
        offset += count
    return pd.concat(frames, ignore_index=True).set_index("row_index", drop=False)


def test_a_short_history_keeps_a_fit_share():
    """The defect: 900 rows of crypto against 4,500 of gold must not equal zero fit rows."""
    frame = _panel({"XAUUSD": 4500, "BTCUSD": 900})
    picked = _calibration_tail(frame, 0.20)
    btc_picked = frame.loc[picked][frame.loc[picked, "symbol"] == "BTCUSD"]
    btc_kept_for_fit = 900 - len(btc_picked)
    assert len(btc_picked) >= 30
    assert btc_kept_for_fit >= 450, f"crypto kept only {btc_kept_for_fit} rows for fitting"


def test_the_tail_is_the_chronological_end_of_each_symbol():
    """It must be a tail, not a sample: a calibration set drawn at random from
    the fit window would calibrate on the regime the fold is about to test."""
    frame = _panel({"XAUUSD": 500, "BTCUSD": 500})
    picked = frame.loc[_calibration_tail(frame, 0.20)]
    for symbol, group in frame.groupby("symbol"):
        ordered = group["timestamp"].sort_values().reset_index(drop=True)
        chosen = picked[picked["symbol"] == symbol]["timestamp"].sort_values()
        assert len(chosen) == 100  # 20% of 500
        assert chosen.reset_index(drop=True).equals(ordered.iloc[-100:].reset_index(drop=True))


def test_the_floor_applies_and_never_exceeds_a_symbol_s_history():
    frame = _panel({"TINY": 12, "OTHER": 4000})
    picked = frame.loc[_calibration_tail(frame, 0.20)]
    assert len(picked[picked["symbol"] == "TINY"]) == 12


def test_a_symbol_is_never_consumed_entirely_when_it_has_more_than_the_floor():
    frame = _panel({"SHORT": 200})
    picked = frame.loc[_calibration_tail(frame, 0.90)]
    assert len(picked) < 200, "a 90% tail must still leave a fit share"


@pytest.mark.parametrize("fraction", [0.0, 1.0, -0.1, 1.5])
def test_an_impossible_fraction_is_refused(fraction):
    with pytest.raises(ValueError):
        _calibration_tail(_panel({"XAUUSD": 100}), fraction)


def test_the_fit_and_calibration_sets_are_disjoint_and_cover_the_frame():
    frame = _panel({"XAUUSD": 500, "BTCUSD": 300})
    cal = set(_calibration_tail(frame, 0.2))
    fit = set(frame.index) - cal
    assert not (cal & fit)
    assert cal | fit == set(frame.index)
    assert fit, "an empty fit set is how this bug hid"
