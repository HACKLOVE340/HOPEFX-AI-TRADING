# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""AdvancedPredictor.predict refuses a feature-set mismatch by name.

A FeatureSetMismatchError is a refusal (reason ``feature_set_mismatch``). Any
other error raised by the check is fail-closed under its own reason, so it is
never mistaken for a mismatch in the logs or the status surface.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from ml.advanced_predictor import AdvancedPredictor
from ml.feature_set import FeatureSetMismatchError


def _ohlcv(n: int = 120) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=n, freq="1D", tz="UTC")
    c = 2000.0 + np.linspace(0.0, 5.0, n)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.ones(n)}, index=idx)


def _predictor() -> AdvancedPredictor:
    p = AdvancedPredictor(min_bars=10)
    p._model = object()
    p._load = lambda: True  # type: ignore[method-assign]
    p._is_stale = lambda: False  # type: ignore[method-assign]
    return p


def _eligible():
    return SimpleNamespace(allowed=True, code="ELIGIBLE", reason="fixture", model="v1")


def test_a_feature_set_mismatch_is_refused_as_feature_set_mismatch():
    p = _predictor()
    with (
        patch("ml.model_eligibility.active_model_eligibility", return_value=_eligible()),
        patch(
            "ml.feature_set.assert_feature_set_compatible",
            side_effect=FeatureSetMismatchError("model built on feature set 1"),
        ),
    ):
        out = p.predict(_ohlcv(), symbol="XAUUSD")
    assert out["abstain"] is True
    assert out["abstain_reason"] == "feature_set_mismatch"
    assert out["direction"] == "neutral"


def test_an_error_in_the_feature_set_check_fails_closed_under_its_own_reason():
    p = _predictor()
    with (
        patch("ml.model_eligibility.active_model_eligibility", return_value=_eligible()),
        patch("ml.feature_set.assert_feature_set_compatible", side_effect=OSError("disk gone")),
    ):
        out = p.predict(_ohlcv(), symbol="XAUUSD")
    assert out["abstain"] is True
    assert out["abstain_reason"] == "feature_set_check_error"
    assert out["direction"] == "neutral"


@pytest.mark.parametrize("exc", [FeatureSetMismatchError("x"), RuntimeError("y")])
def test_neither_path_scores_the_model(exc):
    p = _predictor()
    with (
        patch("ml.model_eligibility.active_model_eligibility", return_value=_eligible()),
        patch("ml.feature_set.assert_feature_set_compatible", side_effect=exc),
        patch.object(p, "_build_features", side_effect=AssertionError("must not build features")),
    ):
        out = p.predict(_ohlcv(), symbol="XAUUSD")
    assert out["abstain"] is True
