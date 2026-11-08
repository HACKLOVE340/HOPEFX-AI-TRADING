from __future__ import annotations

import numpy as np
import pandas as pd

from ml.multisymbol_adaptive import (
    CausalRegimeEncoder,
    AdaptiveSpecialistEnsemble,
    EXPERT_SPECS,
)


def _panel(n: int = 100, symbols: tuple[str, ...] = ("XAUUSD", "EURUSD")) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    rows = []
    timestamps = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    for j, symbol in enumerate(symbols):
        close = 100 + j * 20 + np.cumsum(rng.normal(0, 0.6, n))
        for i, ts in enumerate(timestamps):
            rows.append(
                {
                    "symbol": symbol,
                    "timestamp": ts,
                    "close": close[i],
                    "high": close[i] + abs(rng.normal(0, 0.3)),
                    "low": close[i] - abs(rng.normal(0, 0.3)),
                    "volume": 1000 + abs(rng.normal(0, 100)),
                }
            )
    return pd.DataFrame(rows)


def test_regime_encoder_is_causal_when_future_bar_is_appended():
    panel = _panel(80)
    y = pd.Series(np.arange(len(panel)) % 2, index=panel.index)
    encoder = CausalRegimeEncoder().fit(panel, y=y)
    before = encoder.transform(panel, y=y)
    future = panel.iloc[-2:].copy()
    future["timestamp"] = [
        panel["timestamp"].max() + pd.Timedelta(days=1),
        panel["timestamp"].max() + pd.Timedelta(days=2),
    ]
    future["close"] += 50
    extended = pd.concat([panel, future], ignore_index=True)
    y_extended = pd.concat([y, pd.Series([0, 1], index=[len(panel), len(panel) + 1])])
    after = encoder.transform(extended, y=y_extended).iloc[: len(panel)]
    pd.testing.assert_frame_equal(before.reset_index(drop=True), after.reset_index(drop=True))


def test_label_maturity_shifts_current_label_out_of_current_regime():
    panel = _panel(80, symbols=("XAUUSD",))
    y = pd.Series(0, index=panel.index, dtype=float)
    y.iloc[40] = 1
    encoder = CausalRegimeEncoder().fit(panel, y=y)
    base = encoder.transform(panel, y=y)
    changed = y.copy()
    changed.iloc[40] = 0
    altered = encoder.transform(panel, y=changed)
    # The row whose label changed cannot use that label in its own prior-shift.
    assert base.loc[40, "prior_shift_score"] == altered.loc[40, "prior_shift_score"]
    # The next row may legitimately observe the newly mature prior label.
    assert base.loc[41, "prior_shift_score"] != altered.loc[41, "prior_shift_score"]


def test_local_regime_features_are_symbol_isolated():
    panel = _panel(80, symbols=("XAUUSD",))
    encoder = CausalRegimeEncoder().fit(panel)
    one = encoder.transform(panel)
    both_panel = pd.concat(
        [panel, _panel(80, symbols=("EURUSD",)).assign(close=lambda x: x.close + 1000)], ignore_index=True
    )
    both = encoder.transform(both_panel)
    local = ["trend_score", "volatility_score", "liquidity_score"]
    pd.testing.assert_frame_equal(
        one[local].reset_index(drop=True), both.loc[: len(panel) - 1, local].reset_index(drop=True)
    )


def test_four_specialists_and_ensemble_output_contract():
    panel = _panel(120)
    regime = CausalRegimeEncoder().fit(panel).transform(panel)
    rng = np.random.default_rng(8)
    X = pd.DataFrame(
        {
            "trend_20": rng.normal(size=len(panel)),
            "momentum_10": rng.normal(size=len(panel)),
            "zscore_20": rng.normal(size=len(panel)),
            "distance_atr": rng.normal(size=len(panel)),
            "rsi_14": rng.normal(size=len(panel)),
            "vol_ratio_10_60": rng.normal(size=len(panel)),
            "atr_20": rng.normal(size=len(panel)),
            "regime_vol": regime["volatility_score"].to_numpy(),
            "volume_z20": rng.normal(size=len(panel)),
            "liquidity_score": regime["liquidity_score"].to_numpy(),
            "entropy_20": rng.random(len(panel)),
        }
    )
    y = (X["trend_20"] + 0.3 * X["vol_ratio_10_60"] > 0).astype(int)
    ensemble = AdaptiveSpecialistEnsemble().fit(X, y, regime=regime)
    assert set(ensemble.experts_) == {spec.name for spec in EXPERT_SPECS}
    assert all(expert.selected_features_ for expert in ensemble.experts_.values())
    proba = ensemble.predict_proba(X, regime=regime)
    signal = ensemble.predict_signal(X, regime=regime)
    assert proba.shape == (len(X), 2)
    assert np.allclose(proba.sum(axis=1), 1.0)
    assert set(signal["signal"].unique()).issubset({-1, 0, 1})
    assert signal["abstain"].dtype == bool
