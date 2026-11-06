from __future__ import annotations

import importlib
import sys
from datetime import timedelta
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd
import pytest


class _Box:
    __slots__ = ("low", "high", "shape", "dtype")

    def __init__(self, low, high, shape, dtype):
        self.low = low
        self.high = high
        self.shape = shape
        self.dtype = dtype


class _Discrete:
    __slots__ = ("n",)

    def __init__(self, count):
        self.n = count


def _rl_module(monkeypatch):
    gym = ModuleType("gymnasium")
    gym.Env = object
    gym.spaces = SimpleNamespace(Box=_Box, Discrete=_Discrete)
    monkeypatch.setitem(sys.modules, "gymnasium", gym)
    try:
        return importlib.import_module("ml.rl_agent")
    except ImportError as exc:
        pytest.fail(f"RL shared-learning state integration is unavailable: {exc}")


def _candles_and_signals(*, missing_index: int | None = None, role: str = "oof"):
    timestamps = pd.date_range("2025-01-01", periods=70, freq="h", tz="UTC")
    candles = [
        {
            "timestamp": timestamp.isoformat(),
            "open": 2000.0 + index,
            "high": 2001.0 + index,
            "low": 1999.0 + index,
            "close": 2000.5 + index,
            "volume": 100.0 + index,
        }
        for index, timestamp in enumerate(timestamps)
    ]
    signals = {}
    for index in range(55, 70):
        if index == missing_index:
            continue
        signals[timestamps[index].isoformat()] = {
            "timestamp": timestamps[index].isoformat(),
            "source_timestamp": timestamps[index - 1].isoformat(),
            "available_at": timestamps[index - 1].isoformat(),
            "role": role,
            "probability": 0.75,
            "uncertainty": 0.8112781244591328,
            "model_sha256": "a" * 64,
            "manifest_id": "b" * 64,
            "fold_id": 1,
        }
    return candles, signals, timestamps


def _patch_market_feature_builder(monkeypatch):
    vector_store = importlib.import_module("research.vector_store")
    monkeypatch.setattr(vector_store, "_WINDOW", 50)
    monkeypatch.setattr(
        vector_store,
        "_compute_features",
        lambda window: np.arange(32, dtype=np.float32),
    )


def test_forex_environment_adds_oof_probability_uncertainty_and_availability_to_state(monkeypatch):
    rl = _rl_module(monkeypatch)
    _patch_market_feature_builder(monkeypatch)
    candles, signals, _ = _candles_and_signals()

    try:
        env = rl.ForexTradingEnv(candles, learning_signals=signals, signal_role="oof")
    except TypeError as exc:
        pytest.fail(f"ForexTradingEnv does not yet accept versioned ML learning signals: {exc}")
    observation, _ = env.reset()

    assert env.observation_space.shape == (38,)
    assert observation.shape == (38,)
    assert observation[35:38] == pytest.approx([0.75, 0.8112781244591328, 1.0])


def test_legacy_forex_environment_keeps_its_35_feature_state(monkeypatch):
    rl = _rl_module(monkeypatch)
    _patch_market_feature_builder(monkeypatch)
    candles, _, _ = _candles_and_signals()

    env = rl.ForexTradingEnv(candles)
    observation, _ = env.reset()

    assert env.observation_space.shape == (35,)
    assert observation.shape == (35,)


def test_oof_environment_rejects_a_missing_signal_inside_its_training_window(monkeypatch):
    rl = _rl_module(monkeypatch)
    _patch_market_feature_builder(monkeypatch)
    candles, signals, _ = _candles_and_signals(missing_index=60)

    with pytest.raises(ValueError, match="missing|gap|coverage"):
        rl.ForexTradingEnv(candles, learning_signals=signals, signal_role="oof")


def test_oof_environment_rejects_holdout_predictions_or_predictions_not_yet_available(monkeypatch):
    rl = _rl_module(monkeypatch)
    _patch_market_feature_builder(monkeypatch)
    candles, signals, timestamps = _candles_and_signals(role="final_oos")

    with pytest.raises(ValueError, match="role|oof"):
        rl.ForexTradingEnv(candles, learning_signals=signals, signal_role="oof")

    late_signals = {
        key: {
            **value,
            "role": "oof",
            "available_at": (timestamps[60] + timedelta(hours=1)).isoformat(),
        }
        for key, value in signals.items()
    }
    with pytest.raises(ValueError, match="available|future|causal"):
        rl.ForexTradingEnv(candles, learning_signals=late_signals, signal_role="oof")
