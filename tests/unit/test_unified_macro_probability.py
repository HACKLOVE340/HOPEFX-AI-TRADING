from __future__ import annotations

import numpy as np
import pandas as pd

from ml.macro_features import add_macro_features
from ml.probability_policy import abstention_decision, fit_isotonic_calibrator


def _ohlcv(index: pd.Index) -> pd.DataFrame:
    return (
        pd.DataFrame(
            {
                "datetime": index if not isinstance(index, pd.DatetimeIndex) else None,
                "open": [100.0, 101.0, 102.0],
                "high": [101.0, 102.0, 103.0],
                "low": [99.0, 100.0, 101.0],
                "close": [100.5, 101.5, 102.5],
                "volume": [10.0, 11.0, 12.0],
            },
            index=index,
        ).drop(columns=["datetime"])
        if isinstance(index, pd.DatetimeIndex)
        else pd.DataFrame(
            {
                "datetime": index,
                "open": [100.0, 101.0, 102.0],
                "high": [101.0, 102.0, 103.0],
                "low": [99.0, 100.0, 101.0],
                "close": [100.5, 101.5, 102.5],
                "volume": [10.0, 11.0, 12.0],
            },
            index=pd.RangeIndex(3),
        )
    )


def test_macro_alignment_normalizes_range_index_and_adds_gold_silver_features() -> None:
    dates = pd.date_range("2026-01-01", periods=3, freq="D", tz="UTC")
    macro = pd.DataFrame(
        {
            "dxy": [100.0, 101.0, 102.0],
            "yield_10y": [4.0, 4.1, 4.2],
            "yield_5y": [3.8, 3.9, 4.0],
            "gold": [2000.0, 2020.0, 2040.0],
            "silver": [20.0, 20.2, 20.4],
        },
        index=dates.tz_localize(None),
    )
    result = add_macro_features(_ohlcv(dates), macro)
    assert isinstance(result.index, pd.DatetimeIndex)
    assert str(result.index.tz) == "UTC"
    assert "macro_gold_silver_ratio_ret" in result
    assert "macro_gold_silver_ratio_z20" in result
    # A value reaches a bar only once it was public (ml/macro_alignment.py), and a
    # bar with no public value yet stays NaN rather than a fabricated 0.0. The
    # first return needs two public prints, so it appears on the last bar; the
    # ratio is constant here (100), so that return is exactly zero.
    ret = result["macro_gold_silver_ratio_ret"]
    assert ret.iloc[:-1].isna().all()
    assert ret.iloc[-1] == 0.0


def test_macro_alignment_accepts_datetime_column_instead_of_range_index() -> None:
    dates = pd.date_range("2026-01-01", periods=3, freq="D")
    macro = pd.DataFrame(
        {"dxy": [100, 101, 102], "yield_10y": [4, 4.1, 4.2], "yield_5y": [3.8, 3.9, 4.0]},
        index=dates,
    )
    result = add_macro_features(_ohlcv(dates), macro)
    assert isinstance(result.index, pd.DatetimeIndex)
    # Naive input comes back naive. This used to assert UTC, and a naive caller's
    # join against its own index then raised "Cannot join tz-naive with tz-aware".
    assert result.index.tz == dates.tz
    assert result.index.equals(dates)


def test_probability_policy_abstains_without_calibration_and_in_neutral_band() -> None:
    missing = abstention_decision(0.9, calibration=None)
    assert missing["abstain"] is True
    assert missing["probability"] is None

    low_conf = abstention_decision(0.55, calibration={"passed": True, "score": 0.9})
    assert low_conf["abstain"] is True
    assert low_conf["reason"] == "low_confidence"


def test_isotonic_calibration_requires_both_classes_and_enough_samples() -> None:
    probs = np.linspace(0.05, 0.95, 120)
    labels = (probs > 0.5).astype(int)
    _, report = fit_isotonic_calibrator(probs, labels)
    assert report.samples == 120
    assert 0.0 <= report.ece <= 1.0
    assert 0.0 <= report.score <= 1.0
