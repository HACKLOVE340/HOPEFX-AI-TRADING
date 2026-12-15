"""The trend study's accounting and cutoff (scripts/research/trend_vol_2026_12_12)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "research" / "trend_vol_2026_12_12" / "run_study.py"
_spec = importlib.util.spec_from_file_location("trend_vol_run_study", _PATH)
study = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = study  # dataclasses look the module up by name
_spec.loader.exec_module(study)


def _frame(w: list[float], r: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2020-01-01", periods=len(w), freq="D", tz="UTC")
    return pd.DataFrame({"T1": w, "ret": r}, index=idx)


def test_trades_and_bar_pnl_book_the_same_money_when_every_trade_is_closed():
    rng = np.random.default_rng(0)
    w = [0.0, 0.5, 0.7, -0.4, -0.4, 0.0, 0.0, 0.3, 0.3, 0.0, 0.0]
    r = list(rng.normal(0, 0.01, len(w)))
    frame = _frame(w, r)
    cost = 4.106e-4
    total_bar = study.bar_pnl(frame, "T1", cost).sum()
    total_trades = sum(study.trades(frame, "T1", cost))
    assert total_trades == pytest.approx(total_bar, abs=1e-15)
    assert len(study.trades(frame, "T1", cost)) == 3  # long, short (flip), long


def test_a_position_earns_the_next_bars_return_not_its_own():
    frame = _frame([1.0, 0.0, 0.0], [0.5, 0.02, 0.0])  # the 50% move on bar 0 is before the decision
    pnl = study.bar_pnl(frame, "T1", 0.0)
    assert pnl.iloc[0] == pytest.approx(0.02)
    assert pnl.sum() == pytest.approx(0.02)


def test_the_cut_refuses_nothing_on_or_after_the_sealed_start():
    idx = pd.date_range("2024-07-08", periods=4, freq="D", tz="UTC")
    out = study._cut(pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0]}, index=idx))
    assert out.index.max() < pd.Timestamp("2024-07-10", tz="UTC")
    assert len(out) == 2


def test_the_regime_filter_only_removes_exposure():
    close = pd.Series(
        np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.02, 2000))),
        index=pd.date_range("2015-01-01", periods=2000, freq="D", tz="UTC"),
    )
    frame = study.build(study.SERIES[1], close)
    t1, t2 = frame["T1"], frame["T2"]
    assert ((t2 == t1) | (t2 == 0)).all()
    assert (frame["q"] > study.REGIME_SKIP_ABOVE).any()
