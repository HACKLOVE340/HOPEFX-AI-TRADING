"""Overlapping backtests must not disable or strand the pandas shift guard."""

import threading
from types import SimpleNamespace

import pandas as pd
import pytest

from risk.lookahead_guard import LookAheadBiasError, no_lookahead_context


def test_overlapping_guards_keep_patch_until_last_exit_and_restore_originals():
    original_df, original_series = pd.DataFrame.shift, pd.Series.shift
    entered, release = threading.Event(), threading.Event()
    errors = []

    def second():
        try:
            with no_lookahead_context("second"):
                entered.set()
                if not release.wait(5):
                    raise AssertionError("test failed to release worker")
                with pytest.raises(LookAheadBiasError):
                    pd.Series([1, 2]).shift(-1)
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=second)
    try:
        with no_lookahead_context("first"):
            worker.start()
            assert entered.wait(5)
        # The first exited, but the second remains active. The old code
        # restored the real method here, letting this shift go through.
        with pytest.raises(LookAheadBiasError):
            pd.Series([1, 2]).shift(-1)
        with pytest.raises(LookAheadBiasError):
            pd.DataFrame({"x": [1, 2]}).shift(-1)
    finally:
        release.set()
        worker.join(5)
    assert not worker.is_alive()
    assert not errors
    assert pd.DataFrame.shift is original_df
    assert pd.Series.shift is original_series
    assert pd.Series([1, 2]).shift(-1).iloc[0] == 2


def test_nested_guards_restore_after_exception():
    original = pd.Series.shift
    with no_lookahead_context("outer"):
        with pytest.raises(ValueError), no_lookahead_context("inner"):
            raise ValueError("injected")
        with pytest.raises(LookAheadBiasError):
            pd.Series([1, 2]).shift(-1)
    assert pd.Series.shift is original


def test_ml_inference_cannot_disable_guard_in_its_or_other_threads():
    from backtesting.cli_runner import MLInferenceStrategy

    original_df, original_series = pd.DataFrame.shift, pd.Series.shift
    started, finish = threading.Event(), threading.Event()
    errors = []
    index = pd.date_range("2024-01-01", periods=110, freq="D")
    strategy = MLInferenceStrategy.__new__(MLInferenceStrategy)
    strategy._df = pd.DataFrame({"close": range(110)}, index=index)
    strategy.symbol = "XAUUSD"
    strategy._pred_symbol = "XAU_USD"
    strategy.window = 110
    strategy._last_dir = None
    strategy.capital_fraction = 0.5
    strategy.model_bars = strategy.fallback_bars = 0
    strategy.macro_bars = strategy.mtf_bars = strategy.online_bars = 0

    class Engine:
        def predict(self, window, *, symbol):
            # Inference no longer receives an exemption for forward shifts.
            with pytest.raises(LookAheadBiasError):
                window["close"].shift(-1)
            started.set()
            assert finish.wait(5)
            return {"direction": "neutral", "fallback": True}

    strategy._engine = Engine()

    def run_inference():
        try:
            with no_lookahead_context("ml"):
                result = strategy(
                    timestamp=index[-1],
                    symbol="XAUUSD",
                    tick=SimpleNamespace(ask=10),
                    positions=[],
                    capital=100,
                    history=[],
                )
                assert result == []
                with pytest.raises(LookAheadBiasError):
                    pd.Series([1, 2]).shift(-1)
        except BaseException as exc:
            errors.append(exc)

    worker = threading.Thread(target=run_inference)
    worker.start()
    try:
        assert started.wait(5)
        # The concurrent thread remains protected throughout inference.
        with no_lookahead_context("other"):
            with pytest.raises(LookAheadBiasError):
                pd.Series([1, 2]).shift(-1)
    finally:
        finish.set()
        worker.join(5)
    assert not worker.is_alive()
    assert not errors
    assert pd.DataFrame.shift is original_df
    assert pd.Series.shift is original_series
    assert pd.Series([1, 2]).shift(-1).iloc[0] == 2
