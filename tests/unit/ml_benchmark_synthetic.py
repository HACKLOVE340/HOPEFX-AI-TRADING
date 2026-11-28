"""Synthetic approved-format H1 CSVs for the benchmark tests (no market data)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from ml.benchmark.data import FROZEN_TEST_START

SENTINEL_PRICE = 1.0e9


def write_h1(
    raw_dir: Path,
    symbol: str,
    *,
    start: dt.date,
    end: dt.date,
    seed: int = 0,
    poison_after_cutoff: bool = False,
    persistence: float = 0.97,
    shock: float = 0.1,
) -> Path:
    """Weekday H1 bars whose daily volatility follows a persistent log-AR(1).

    ``poison_after_cutoff`` makes every bar on or after the frozen test start
    absurd (price 1e9, enormous range), so any read of them shows up in the
    numbers.
    """
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(start, end, tz="UTC")
    # Draws are interleaved day by day, so a file that ends earlier is an exact
    # prefix of one that ends later with the same seed.
    stamps, opens, highs, lows, closes = [], [], [], [], []
    lv, p = np.log(0.01), 100.0
    for day in days:
        lv = (1 - persistence) * np.log(0.01) + persistence * lv + shock * rng.standard_normal()
        v = float(np.exp(lv))
        for hour in range(24):
            o = p
            p *= float(np.exp(v / np.sqrt(24) * rng.standard_normal()))
            wick = abs(float(rng.standard_normal())) * 0.001 * p
            stamps.append(day + pd.Timedelta(hours=hour))
            opens.append(o)
            closes.append(p)
            highs.append(max(o, p) + wick)
            lows.append(min(o, p) - wick)
    close, open_, high, low = map(np.asarray, (closes, opens, highs, lows))
    ts = pd.DatetimeIndex(stamps)
    if poison_after_cutoff:
        bad = ts >= pd.Timestamp(FROZEN_TEST_START, tz="UTC")
        close = np.where(bad, SENTINEL_PRICE, close)
        open_ = np.where(bad, SENTINEL_PRICE / 3, open_)
        high = np.where(bad, SENTINEL_PRICE * 2, high)
        low = np.where(bad, 1.0, low)
    frame = pd.DataFrame(
        {
            "timestamp": ts.as_unit("ms").asi8.astype(np.int64),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": 1.0,
        }
    )
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{symbol}_H1_raw.csv"
    frame.to_csv(path, index=False)
    return path
