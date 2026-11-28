# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The dataset audit must fail on the defects the committed CSV actually has.

`data/XAUUSD_40Y.csv` fails two blocking checks — 463 bars with impossible OHLC
geometry and 31 weekend bars — and carries 812 flat bars that a registry caveat
has described for several passes as "priced at the month's mean close". Measured:
0 of 812 match that description. The explanation is false and was never checked.

These tests keep the audit honest in both directions: it must catch a defect that
is planted, and it must NOT fire on a clean frame. A guard that fails everything is
as useless as one that passes everything.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _frame(n: int = 400, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n)
    close = 1800 + np.cumsum(rng.normal(0, 5, n))
    high = close + np.abs(rng.normal(0, 3, n))
    low = close - np.abs(rng.normal(0, 3, n))
    open_ = close + rng.normal(0, 1, n)
    high = np.maximum.reduce([high, open_, close])
    low = np.minimum.reduce([low, open_, close])
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": rng.integers(100, 1000, n)},
        index=idx,
    )


def _audit(df: pd.DataFrame, tmp_path, **kw):
    from scripts.audit_market_dataset import audit

    p = tmp_path / "d.csv"
    df.to_csv(p, index_label="Date")
    return audit(p, **kw)


def test_a_clean_frame_passes(tmp_path):
    """The negative control. Without this the checks prove nothing."""
    result = _audit(_frame(), tmp_path)
    assert result.blocking_failures == [], [c.name for c in result.blocking_failures]


def test_impossible_ohlc_is_caught_and_is_blocking(tmp_path):
    df = _frame()
    df.iloc[5, df.columns.get_loc("high")] = df.iloc[5]["close"] - 10  # high below close
    result = _audit(df, tmp_path)

    names = [c.name for c in result.blocking_failures]
    assert "ohlc_is_internally_consistent" in names
    detail = next(c.detail for c in result.checks if c.name == "ohlc_is_internally_consistent")
    assert "high < max(open, close)" in detail


def test_a_weekend_bar_is_caught_and_is_blocking(tmp_path):
    df = _frame()
    extra = df.iloc[[-1]].copy()
    extra.index = pd.DatetimeIndex(["2021-08-07"])  # a Saturday
    result = _audit(pd.concat([df, extra]), tmp_path)

    names = [c.name for c in result.blocking_failures]
    assert "no_weekend_bars" in names


def test_duplicate_timestamps_are_caught(tmp_path):
    df = _frame()
    df = pd.concat([df, df.iloc[[10]]])
    result = _audit(df, tmp_path)
    assert "timestamps_are_unique" in [c.name for c in result.blocking_failures]


def test_flat_bars_are_flagged_but_not_blocking(tmp_path):
    """A genuine no-trade day is real data. Flagging is right; refusing is not."""
    df = _frame()
    planted = range(10, 40)  # 30 of 400 = 7.5%, over the 5% warning limit
    for i in planted:
        px = df.iloc[i]["close"]
        for col in ("open", "high", "low", "close"):
            df.iloc[i, df.columns.get_loc(col)] = px
    result = _audit(df, tmp_path)

    flat = next(c for c in result.checks if c.name == "flat_bars_are_rare")
    assert not flat.ok, "7.5% flat bars must breach the 5% warning limit"
    assert not flat.blocking, "flat bars are plausible real data; warn, never refuse"


def test_the_audit_records_the_digest_of_what_it_read(tmp_path):
    """A result that cannot be tied to bytes cannot be reproduced."""
    result = _audit(_frame(), tmp_path)
    assert len(result.sha256) == 64
    assert result.rows == 400


def test_the_month_mean_claim_is_measured_at_the_repository_tolerance(tmp_path):
    """The claim is about a tolerance, not exact equality.

    The registry says flat bars are "priced at the month's mean close". The
    repository's detector tests that at SYNTHETIC_MEAN_TOLERANCE = 0.002. An
    earlier version of this audit demanded exact equality, measured 0 of 812, and
    so "disproved" a claim that was substantially true. A bar offset by 0.1% of
    the month mean MUST be counted as sitting on it.
    """
    from data_layer.orchestrator import SYNTHETIC_MEAN_TOLERANCE

    df = _frame()
    # Make the whole month flat at that month's mean close: the gap-fill shape.
    ym = list(zip(df.index.year, df.index.month, strict=True))
    for i in range(10, 40):
        month_rows = [j for j, k in enumerate(ym) if k == ym[i]]
        target = df.iloc[month_rows]["close"].mean() * (1 + SYNTHETIC_MEAN_TOLERANCE * 0.5)
        for col in ("open", "high", "low", "close"):
            df.iloc[i, df.columns.get_loc(col)] = target
    result = _audit(df, tmp_path)

    flat = next(c for c in result.checks if c.name == "flat_bars_are_rare")
    assert "manufactured gap-fill" in flat.detail
    # The decisive part: bars offset by 0.1% must register as matches. Exact
    # equality would report 0 here, which is the bug this test pins.
    matched = int(re.search(r"(\d+) of them", flat.detail).group(1))
    assert matched > 0, (
        "bars within the detector's tolerance were not counted as priced at the "
        "month mean; the audit has gone back to comparing for exact equality"
    )


def test_the_audit_tolerance_is_the_detectors_tolerance(tmp_path):
    """Same constant, not a re-typed 0.002 that can drift."""
    from data_layer.orchestrator import SYNTHETIC_MEAN_TOLERANCE

    import scripts.audit_market_dataset as mod

    assert mod.SYNTHETIC_MEAN_TOLERANCE == SYNTHETIC_MEAN_TOLERANCE


def test_the_committed_dataset_is_measurably_defective():
    """Pinned so a future 'the data is fine' claim has to argue with this."""
    from pathlib import Path

    from scripts.audit_market_dataset import audit

    result = audit(Path(__file__).resolve().parents[2] / "data" / "XAUUSD_40Y.csv")
    names = {c.name for c in result.blocking_failures}
    assert "ohlc_is_internally_consistent" in names
    assert "no_weekend_bars" in names

    ohlc = next(c for c in result.checks if c.name == "ohlc_is_internally_consistent")
    assert "463" in ohlc.detail, (
        "the count of impossible bars changed; the research report cites 463 and "
        "must be updated with the new figure"
    )
