"""``build_mtf_features`` must be causal: appending later bars may not change
the value of any column on an earlier row.

Measured defect (research audit, prefix-truncation test): the MTF-5 block ranked
each weekly/monthly ATR against the WHOLE series (``atr.rank(pct=True)``), so
``mtf_{w,m}_atr_pct`` / ``_high_vol`` / ``_low_vol`` / ``_vol_z20`` on a past day
moved when future bars were appended -- look-ahead bias in model features.

The test checks EVERY column, not only the ones known to fail, so a future
column that reads ahead is caught too.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.mtf_features import build_mtf_features


def _synthetic_daily(n: int = 1500, seed: int = 7) -> pd.DataFrame:
    """Seeded business-day OHLC with time-varying volatility (so ATR ranks move)."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2018-01-01", periods=n)
    vol = 0.006 + 0.012 * (np.sin(np.linspace(0, 14, n)) ** 2)
    close = 1800.0 * np.exp(np.cumsum(rng.normal(0.0002, vol)))
    open_ = np.concatenate([[close[0]], close[:-1]]) * (1 + rng.normal(0, 0.001, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vol / 2)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vol / 2)))
    volume = rng.integers(1_000, 5_000, n).astype(float)
    return pd.DataFrame({"Date": dates, "open": open_, "high": high, "low": low, "close": close, "volume": volume})


CUT_POSITIONS = [320, 640, 801, 1000, 1263, 1499]  # mixed weekdays / mid-month


@pytest.fixture(scope="module")
def full_and_df():
    df = _synthetic_daily()
    return df, build_mtf_features(df)


def _differs(a: np.ndarray, b: np.ndarray) -> int:
    """Number of rows that differ (NaN-aware, 1e-12 tolerance for numerics)."""
    if a.dtype.kind in "fiub" and b.dtype.kind in "fiub":
        a = a.astype(float)
        b = b.astype(float)
        return int((~np.isclose(a, b, rtol=0, atol=1e-12, equal_nan=True)).sum())
    return int((~(pd.Series(a).fillna("<na>").to_numpy() == pd.Series(b).fillna("<na>").to_numpy())).sum())


@pytest.mark.parametrize("cut_pos", CUT_POSITIONS)
def test_every_column_on_or_before_cut_is_unchanged_by_later_bars(full_and_df, cut_pos):
    df, full = full_and_df
    cut_date = df["Date"].iloc[cut_pos]
    prefix = build_mtf_features(df[df["Date"] <= cut_date].copy()).reset_index(drop=True)
    full_head = full[pd.to_datetime(full["Date"]) <= cut_date].reset_index(drop=True)

    assert len(full_head) == len(prefix) == cut_pos + 1
    assert list(full_head.columns) == list(prefix.columns)

    offenders = {}
    for col in full_head.columns:
        n_bad = _differs(full_head[col].to_numpy(), prefix[col].to_numpy())
        if n_bad:
            offenders[col] = n_bad

    assert not offenders, f"look-ahead: columns changed by appending later bars (cut {cut_date.date()}): {offenders}"


def test_the_comparison_can_see_a_future_reading_column():
    """Positive control: a full-sample rank is detected by the same comparison."""
    df = _synthetic_daily(400)
    cut = df["Date"].iloc[300]
    s_full = df["close"].rank(pct=True).iloc[:301].to_numpy()
    s_prefix = df.loc[df["Date"] <= cut, "close"].rank(pct=True).to_numpy()
    assert _differs(s_full, s_prefix) > 0
