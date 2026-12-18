"""Inference must not create forward labels or bypass the shift guard."""

import numpy as np
import pandas as pd
import pytest

from ml.advanced_features import build_advanced_features
from ml.features_extended import build_extended_features
from risk.lookahead_guard import LookAheadBiasError, no_lookahead_context


def _bars():
    rng = np.random.default_rng(31)
    close = 1800 * np.exp(np.cumsum(rng.normal(0, 0.008, 220)))
    opening = close * (1 + rng.normal(0, 0.002, len(close)))
    return pd.DataFrame(
        {
            "open": opening,
            "high": np.maximum(opening, close) * 1.003,
            "low": np.minimum(opening, close) * 0.997,
            "close": close,
            "volume": rng.uniform(1000, 5000, len(close)),
        },
        index=pd.bdate_range("2020-01-01", periods=len(close)),
    )


@pytest.mark.parametrize("builder", [build_advanced_features, build_extended_features])
def test_target_free_inference_matches_features_and_keeps_newest_bar(builder):
    data = _bars()
    kwargs = {"use_filtered_target": False, "drop_unlabelled": False, "smoke": True}
    expected, labels = builder(data, **kwargs)
    assert not expected.empty and not labels.empty
    with no_lookahead_context("inference"):
        result, no_labels = builder(data, compute_target=False, **kwargs)
    pd.testing.assert_frame_equal(expected, result)
    assert result.index[-1] == data.index[-1]
    assert no_labels.empty


@pytest.mark.parametrize("builder", [build_advanced_features, build_extended_features])
def test_target_free_with_training_drop_refuses(builder):
    with pytest.raises(ValueError, match="drop_unlabelled=False"):
        builder(_bars(), compute_target=False)


def test_injected_future_shift_in_feature_layer_is_refused(monkeypatch):
    import ml.advanced_features as features

    original = features.add_price_action_features

    def leak(data):
        result = original(data)
        result["injected_future_close"] = data["close"].shift(-1)
        return result

    monkeypatch.setattr(features, "add_price_action_features", leak)
    with no_lookahead_context("injected leak"), pytest.raises(LookAheadBiasError):
        build_extended_features(_bars(), compute_target=False, drop_unlabelled=False, smoke=True)


def test_inference_engine_builds_real_features_under_guard(monkeypatch):
    from ml.inference_engine import InferenceEngine
    import ml.features_extended as features

    # This test exercises the real OHLCV builder, not external data feeds.
    monkeypatch.setattr(features, "add_data_layer_features", lambda X, **kwargs: X)
    engine = InferenceEngine.__new__(InferenceEngine)
    data = _bars()
    with no_lookahead_context("real inference feature build"):
        result = engine._build_features(data, None, None, "XAUUSD")
    assert result is not None and len(result) == 1
    assert result.index[-1] == data.index[-1]
