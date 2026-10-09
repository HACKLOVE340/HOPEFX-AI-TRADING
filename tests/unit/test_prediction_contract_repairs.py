# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


def test_basic_predictor_refuses_a_model_with_the_wrong_feature_width():
    from core.signal_engine import _predict_basic

    class WrongWidthModel:
        n_features_in_ = 193

        def predict_proba(self, frame):
            raise AssertionError("wrong-width model must never be called")

    data = {
        "open": 2000.0,
        "high": 2002.0,
        "low": 1998.0,
        "close": 2001.0,
        "volume": 100.0,
        "prices": [1980.0 + i for i in range(30)],
    }

    with pytest.raises(ValueError, match="feature contract"):
        _predict_basic(WrongWidthModel(), "advanced_193", data, "XAUUSD", 0.5)


def test_basic_predictor_refuses_mismatched_named_features():
    from core.signal_engine import _predict_basic

    class WrongNamesModel:
        n_features_in_ = 9
        feature_names_in_ = np.array(
            ["a", "b", "c", "d", "e", "f", "g", "h", "i"],
            dtype=object,
        )

        def predict_proba(self, frame):
            raise AssertionError("wrong-named model must never be called")

    data = {
        "open": 2000.0,
        "high": 2002.0,
        "low": 1998.0,
        "close": 2001.0,
        "volume": 100.0,
        "prices": [1980.0 + i for i in range(30)],
    }

    with pytest.raises(ValueError, match="feature contract"):
        _predict_basic(WrongNamesModel(), "wrong_names", data, "XAUUSD", 0.5)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (list(range(1, 31)), 100.0),
        (list(range(30, 0, -1)), 0.0),
        ([10.0] * 30, 50.0),
    ],
)
def test_mtf_rsi_handles_one_sided_and_flat_windows(values, expected):
    from ml.mtf_features import _rsi

    result = _rsi(pd.Series(values, dtype=float), n=14)

    assert result.iloc[-1] == pytest.approx(expected)


def test_final_holdout_purges_the_forward_label_horizon():
    from ml.train_advanced import _purged_holdout_split

    X = pd.DataFrame({"x": np.arange(100, dtype=float)})
    y = pd.Series(np.arange(100) % 2)

    X_train, X_test, y_train, y_test, meta = _purged_holdout_split(
        X,
        y,
        train_pct=0.80,
        horizon=5,
    )

    assert len(X_train) == 75
    assert len(X_test) == 20
    assert X_train.index[-1] == 74
    assert X_test.index[0] == 80
    assert list(X.index[75:80]) == meta["purged_indices"]
    assert len(y_train) == len(X_train)
    assert len(y_test) == len(X_test)


@pytest.mark.parametrize("horizon", [0, -1])
def test_final_holdout_rejects_invalid_horizon(horizon):
    from ml.train_advanced import _purged_holdout_split

    X = pd.DataFrame({"x": np.arange(20, dtype=float)})
    y = pd.Series(np.arange(20) % 2)

    with pytest.raises(ValueError, match="horizon"):
        _purged_holdout_split(X, y, train_pct=0.8, horizon=horizon)
