# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
Unit tests for ml/live_inference.py.
Covers _FeatureCache, AdvancedModelPredictor, LiveInferenceLoop.
"""

from __future__ import annotations

import logging

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
import pytest


def _ohlcv(n: int = 120) -> pd.DataFrame:
    np.random.seed(11)
    idx = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    c = 2000.0 + np.cumsum(np.random.randn(n))
    return pd.DataFrame(
        {
            "open": c - 0.5,
            "high": c + 1.0,
            "low": c - 1.0,
            "close": c,
            "volume": np.ones(n) * 500,
        },
        index=idx,
    )


def _daily_ohlcv(n: int = 120) -> pd.DataFrame:
    """Daily bars: the serving frame the model is trained on.

    Intraday bars are refused for conversion to daily without a proven session
    boundary (ml.daily_aggregator), so tests that must reach scoring use this.
    """
    frame = _ohlcv(n)
    frame.index = pd.date_range("2024-01-01", periods=n, freq="1D", tz="UTC")
    return frame


# ── _FeatureCache ─────────────────────────────────────────────────────────────


class TestFeatureCache:
    def _make_cache(self):
        from ml.live_inference import _FeatureCache

        c = _FeatureCache()
        c._connected = True  # skip real Redis connect
        return c

    def test_get_returns_none_on_miss(self):
        cache = self._make_cache()
        result = cache.get("XAUUSD", "2024-01-01")
        assert result is None

    def test_set_and_get_roundtrip(self):
        cache = self._make_cache()
        df = pd.DataFrame({"f1": [1.0], "f2": [2.0]})
        cache.set("XAUUSD", "2024-01-01", df)
        result = cache.get("XAUUSD", "2024-01-01")
        assert result is not None
        assert "f1" in result.columns

    def test_expired_entry_returns_none(self):
        cache = self._make_cache()
        key = cache._make_key("XAUUSD", "ts1")
        # Set with already-expired time
        cache._mem[key] = (time.monotonic() - 1.0, '{"f1": 1.0}')
        result = cache.get("XAUUSD", "ts1")
        assert result is None
        assert key not in cache._mem  # evicted

    def test_evicts_oldest_when_at_capacity(self):
        cache = self._make_cache()
        cache._MAX_MEM = 2
        df = pd.DataFrame({"f1": [1.0]})
        cache.set("XAUUSD", "ts1", df)
        cache.set("XAUUSD", "ts2", df)
        cache.set("XAUUSD", "ts3", df)  # triggers eviction
        assert len(cache._mem) <= 2

    def test_invalidate_clears_memory(self):
        cache = self._make_cache()
        df = pd.DataFrame({"f1": [1.0]})
        cache.set("XAUUSD", "ts1", df)
        cache.set("XAUUSD", "ts2", df)
        deleted = cache.invalidate("XAUUSD")
        assert deleted == 2
        assert len(cache._mem) == 0

    def test_backend_property_memory(self):
        cache = self._make_cache()
        assert cache.backend == "memory"

    def test_backend_property_redis(self):
        cache = self._make_cache()
        cache._redis = MagicMock()
        assert cache.backend == "redis"

    def test_redis_get_returns_cached_value(self):
        cache = self._make_cache()
        mock_redis = MagicMock()
        mock_redis.get.return_value = b'{"f1": 1.0}'
        cache._redis = mock_redis
        result = cache.get("XAUUSD", "ts1")
        assert result is not None

    def test_redis_set_calls_setex(self):
        cache = self._make_cache()
        mock_redis = MagicMock()
        cache._redis = mock_redis
        df = pd.DataFrame({"f1": [1.0]})
        cache.set("XAUUSD", "ts1", df)
        mock_redis.setex.assert_called_once()

    def test_redis_invalidate_deletes_keys(self):
        cache = self._make_cache()
        mock_redis = MagicMock()
        mock_redis.keys.return_value = [b"key1", b"key2"]
        mock_redis.delete.return_value = 2
        cache._redis = mock_redis
        deleted = cache.invalidate("XAUUSD")
        assert deleted == 2

    def test_handles_get_exception(self):
        cache = self._make_cache()
        cache._redis = MagicMock()
        cache._redis.get.side_effect = RuntimeError("redis down")
        result = cache.get("XAUUSD", "ts1")
        assert result is None

    def test_handles_set_exception(self):
        cache = self._make_cache()
        cache._redis = MagicMock()
        cache._redis.setex.side_effect = RuntimeError("redis down")
        df = pd.DataFrame({"f1": [1.0]})
        cache.set("XAUUSD", "ts1", df)  # must not raise

    def test_make_key_is_deterministic(self):
        k1 = _FeatureCache_make_key("XAUUSD", "ts1")
        k2 = _FeatureCache_make_key("XAUUSD", "ts1")
        assert k1 == k2

    def test_try_connect_handles_redis_unavailable(self, monkeypatch):
        from ml.live_inference import _FeatureCache

        # F-33: "Redis is unavailable" has to mean a URL was configured and did not
        # answer. Before this, an unset REDIS_URL reached here as a loopback default and
        # the test could not tell the two apart.
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
        cache = _FeatureCache()
        with patch.dict("sys.modules", {"redis": None}):
            cache._try_connect()
        assert cache._connected is True  # attempted: the hot path must not retry
        assert cache._redis is None  # and there is no client

    def test_no_url_configured_does_not_dial_at_all(self, monkeypatch):
        """The negative control: unconfigured is not "unavailable", and it is not a call."""
        from ml.live_inference import _FeatureCache

        monkeypatch.delenv("REDIS_URL", raising=False)
        cache = _FeatureCache()
        with patch("redis.from_url", side_effect=AssertionError("dialled an unconfigured Redis")):
            cache._try_connect()
        assert cache._redis is None


def _FeatureCache_make_key(symbol, ts):
    from ml.live_inference import _FeatureCache

    return _FeatureCache._make_key(symbol, ts)


# ── AdvancedModelPredictor ────────────────────────────────────────────────────


class TestAdvancedModelPredictor:
    @pytest.fixture(autouse=True)
    def _eligible_model(self):
        """These tests exercise predict_proba's own gates, not the registry.

        Without a registered active model the eligibility gate refuses first, so
        every test passed on the old neutral 0.5 without reaching its branch. The
        registry gate is patched here, explicitly, so each test reaches the branch
        it names.
        """
        eligible = SimpleNamespace(allowed=True, code="ELIGIBLE", reason="test fixture", model="v1")
        with patch("ml.model_eligibility.active_model_eligibility", return_value=eligible):
            yield

    def _make(self, tmp_path, connected=False):
        from ml.live_inference import _FeatureCache, AdvancedModelPredictor

        cache = _FeatureCache()
        cache._connected = True
        p = AdvancedModelPredictor(
            model_path=tmp_path / "model.pkl",
            min_bars=10,
            cache=cache,
        )
        return p

    def test_is_available_false_when_no_file(self, tmp_path):
        p = self._make(tmp_path)
        assert p.is_available is False

    def test_is_available_true_when_file_exists(self, tmp_path):
        (tmp_path / "model.pkl").write_bytes(b"fake")
        p = self._make(tmp_path)
        assert p.is_available is True

    def test_version_property(self, tmp_path):
        p = self._make(tmp_path)
        assert isinstance(p.version, str)

    def test_load_returns_false_when_file_missing(self, tmp_path):
        p = self._make(tmp_path)
        assert p._load() is False

    def test_load_returns_false_on_bad_pickle(self, tmp_path):
        (tmp_path / "model.pkl").write_bytes(b"not a pickle")
        p = self._make(tmp_path)
        assert p._load() is False

    def test_load_handles_sentry_failure(self, tmp_path):
        p = self._make(tmp_path)
        with patch.dict("sys.modules", {"monitoring.sentry_config": None}):
            result = p._load()
        assert result is False  # file missing

    def test_predict_proba_returns_half_when_model_missing(self, tmp_path):
        p = self._make(tmp_path)
        assert p.predict_proba(_ohlcv(120)) is None  # refused: absent, never 0.5

    def test_predict_proba_returns_half_when_insufficient_bars(self, tmp_path):
        p = self._make(tmp_path)
        p._model = MagicMock()
        assert p.predict_proba(_ohlcv(5)) is None  # refused: absent, never 0.5

    def test_predict_proba_returns_half_when_feature_build_fails(self, tmp_path):
        p = self._make(tmp_path)
        p._model = MagicMock()
        with patch.object(p, "_build_features", return_value=None):
            assert p.predict_proba(_ohlcv(120)) is None  # refused: absent, never 0.5

    def test_predict_proba_returns_float_on_success(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.classes_ = np.array([0, 1])
        mock_model.predict_proba.return_value = np.array([[0.3, 0.7]])
        p._model = mock_model
        X = pd.DataFrame(np.random.randn(1, 5), columns=[f"f{i}" for i in range(5)])
        with patch.object(p, "_build_features", return_value=X):
            result = p.predict_proba(_ohlcv(120))
        assert 0.0 <= result <= 1.0

    def test_predict_proba_handles_model_exception(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.predict_proba.side_effect = RuntimeError("fail")
        p._model = mock_model
        X = pd.DataFrame(np.random.randn(1, 5), columns=[f"f{i}" for i in range(5)])
        with patch.object(p, "_build_features", return_value=X):
            result = p.predict_proba(_ohlcv(120))
        assert result is None  # refused: absent, never 0.5

    def test_predict_proba_aligns_features_to_model(self, tmp_path):
        """Extra columns are dropped; a missing required column is refused, never zero-filled."""
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.classes_ = np.array([0, 1])
        mock_model.predict_proba.return_value = np.array([[0.4, 0.6]])
        mock_model.feature_names_in_ = np.array(["f0", "f1", "f2"])
        p._model = mock_model
        # Extra column "extra" and missing "f2": refused, not scored with a zero.
        X_missing = pd.DataFrame({"f0": [1.0], "f1": [2.0], "extra": [99.0]})
        with patch.object(p, "_build_features", return_value=X_missing):
            assert p.predict_proba(_ohlcv(120)) is None
        # The same frame with "f2" present is scored; "extra" is dropped.
        X_full = pd.DataFrame({"f0": [1.0], "f1": [2.0], "f2": [3.0], "extra": [99.0]})
        with patch.object(p, "_build_features", return_value=X_full):
            result = p.predict_proba(_ohlcv(120))
        assert 0.0 <= result <= 1.0
        scored = mock_model.predict_proba.call_args.args[0]
        assert list(scored.columns) == ["f0", "f1", "f2"]

    def test_predict_proba_refuses_missing_required_features_instead_of_zero_filling(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.feature_names_in_ = np.array(["f0", "f1", "f2"])
        mock_model.predict_proba.return_value = np.array([[0.2, 0.8]])
        p._model = mock_model
        X = pd.DataFrame({"f0": [1.0], "f1": [2.0]})
        eligible = SimpleNamespace(allowed=True, model="v1", code="ELIGIBLE", reason="ok")

        with (
            patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
            patch.object(p, "_build_features", return_value=X),
        ):
            result = p.predict_proba(_ohlcv(120))

        assert result is None  # refused: absent, never 0.5
        mock_model.predict_proba.assert_not_called()
        assert p.last_scored_features is None

    def test_predict_proba_refuses_nonfinite_required_input(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.feature_names_in_ = np.array(["f0", "f1"])
        mock_model.predict_proba.return_value = np.array([[0.2, 0.8]])
        p._model = mock_model
        X = pd.DataFrame({"f0": [1.0], "f1": [np.inf]})
        eligible = SimpleNamespace(allowed=True, model="v1", code="ELIGIBLE", reason="ok")

        with (
            patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
            patch.object(p, "_build_features", return_value=X),
        ):
            result = p.predict_proba(_ohlcv(120))

        assert result is None  # refused: absent, never 0.5
        mock_model.predict_proba.assert_not_called()
        assert p.last_scored_features is None

    def test_predict_proba_scores_only_complete_finite_required_vector(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.classes_ = np.array([0, 1])
        mock_model.feature_names_in_ = np.array(["f0", "f1"])
        mock_model.predict_proba.return_value = np.array([[0.3, 0.7]])
        p._model = mock_model
        X = pd.DataFrame({"f1": [2.0], "f0": [1.0], "extra": [99.0]})
        eligible = SimpleNamespace(allowed=True, model="v1", code="ELIGIBLE", reason="ok")

        with (
            patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
            patch.object(p, "_build_features", return_value=X),
        ):
            result = p.predict_proba(_ohlcv(120))

        assert result == pytest.approx(0.7)
        scored = mock_model.predict_proba.call_args.args[0]
        assert list(scored.columns) == ["f0", "f1"]
        assert np.isfinite(scored.to_numpy(dtype=float)).all()
        assert p.last_scored_features is not None

    def test_predict_proba_resolves_positive_class_from_reversed_labels(self, tmp_path):
        p = self._make(tmp_path)
        model = MagicMock()
        model.classes_ = np.array([1, 0])
        model.predict_proba.return_value = np.array([[0.7, 0.3]])
        p._model = model
        X = pd.DataFrame({"f0": [1.0]})

        with (
            patch.object(p, "_build_features", return_value=X),
            patch(
                "ml.model_eligibility.active_model_eligibility",
                return_value=MagicMock(allowed=True),
            ),
        ):
            probability = p.predict_proba(_ohlcv(120))

        assert probability == pytest.approx(0.7)
        assert p.last_scored_features is not None

    def test_predict_proba_refuses_one_class_output_without_measurement(self, tmp_path):
        p = self._make(tmp_path)
        model = MagicMock()
        model.classes_ = np.array([1])
        model.predict_proba.return_value = np.array([[1.0]])
        p._model = model
        X = pd.DataFrame({"f0": [1.0]})

        with patch.object(p, "_build_features", return_value=X):
            probability = p.predict_proba(_ohlcv(120))

        assert probability is None  # refused: absent, never 0.5
        assert p.last_scored_features is None

    def test_predict_proba_with_mtf_features(self, tmp_path):
        p = self._make(tmp_path)
        mock_model = MagicMock()
        mock_model.classes_ = np.array([0, 1])
        mock_model.predict_proba.return_value = np.array([[0.3, 0.7]])
        p._model = mock_model
        X = pd.DataFrame(np.random.randn(1, 5), columns=[f"f{i}" for i in range(5)])
        mtf = pd.DataFrame({"d_trend": [1.0]}, index=X.index)
        with patch.object(p, "_build_features", return_value=X):
            result = p.predict_proba(_ohlcv(120), mtf_df=mtf)
        assert 0.0 <= result <= 1.0

    def test_predict_signal_long(self, tmp_path):
        p = self._make(tmp_path)
        with patch.object(p, "predict_proba", return_value=0.75):
            sig = p.predict_signal(_ohlcv(120), threshold_long=0.58)
        assert sig["direction"] == "long"
        assert sig["confidence"] > 0

    def test_predict_signal_short(self, tmp_path):
        p = self._make(tmp_path)
        with patch.object(p, "predict_proba", return_value=0.25):
            sig = p.predict_signal(_ohlcv(120), threshold_short=0.42)
        assert sig["direction"] == "short"

    def test_predict_signal_neutral(self, tmp_path):
        p = self._make(tmp_path)
        with patch.object(p, "predict_proba", return_value=0.50):
            sig = p.predict_signal(_ohlcv(120))
        assert sig["direction"] == "neutral"
        assert sig["confidence"] == 0.0

    def test_predict_signal_has_required_keys(self, tmp_path):
        p = self._make(tmp_path)
        with patch.object(p, "predict_proba", return_value=0.60):
            sig = p.predict_signal(_ohlcv(120))
        for k in ["direction", "probability", "confidence", "model_version", "bars_used", "last_close"]:
            assert k in sig

    def test_build_features_uses_cache(self, tmp_path):
        p = self._make(tmp_path)
        ohlcv = _ohlcv(120)
        cached_X = pd.DataFrame({"f1": [1.0]})
        p._cache.set("XAUUSD", ohlcv.index[-1], cached_X)
        result = p._build_features(ohlcv, symbol="XAUUSD")
        assert result is not None
        assert "f1" in result.columns

    def test_build_features_returns_none_on_exception(self, tmp_path):
        p = self._make(tmp_path)
        with patch.dict("sys.modules", {"ml.advanced_features": None}):
            result = p._build_features(_ohlcv(120))
        assert result is None


# ── LiveInferenceLoop ─────────────────────────────────────────────────────────


class TestLiveInferenceLoop:
    def _make_loop(self):
        from ml.live_inference import LiveInferenceLoop

        loop = LiveInferenceLoop(symbol="XAUUSD", interval_seconds=0.01, min_bars=10)
        mock_pred = MagicMock()
        mock_pred.predict_signal.return_value = {
            "direction": "long",
            "probability": 0.70,
            "confidence": 0.40,
            "model_version": "v1",
            "bars_used": 120,
            "last_close": 2000.0,
        }
        loop._predictor = mock_pred
        loop._check_model_eligibility = MagicMock(
            return_value=SimpleNamespace(
                allowed=True,
                code="ELIGIBLE",
                reason="test fixture eligible",
                model="v1",
            )
        )
        return loop

    def test_add_and_remove_callback(self):
        loop = self._make_loop()
        cb = MagicMock()
        loop.add_callback(cb)
        assert cb in loop._callbacks
        loop.remove_callback(cb)
        assert cb not in loop._callbacks

    def test_status_returns_expected_keys(self):
        loop = self._make_loop()
        s = loop.status
        assert "symbol" in s
        assert "running" in s
        assert "tick_count" in s
        assert "error_count" in s
        assert "last_signal" in s

    def test_stop_sets_running_false(self):
        loop = self._make_loop()
        loop._running = True
        loop.stop()
        assert loop._running is False

    @pytest.mark.asyncio
    async def test_tick_logs_a_refused_probability_as_unmeasured(self, caplog):
        """A refused model has probability None. The tick log must say so, not raise in the formatter."""
        loop = self._make_loop()
        loop._predictor.predict_signal.return_value = {
            "direction": "neutral",
            "probability": None,
            "confidence": 0.0,
            "model_version": "none",
            "bars_used": 120,
            "last_close": 2000.0,
        }
        with (
            patch.object(loop, "_fetch_ohlcv", return_value=_ohlcv(120)),
            patch.object(loop, "_fetch_macro", AsyncMock(return_value=None)),
            patch("ml.daily_aggregator.ensure_daily", side_effect=lambda frame, **_kw: frame),
            patch("ml.live_inference.get_advanced_predictor", return_value=loop._predictor),
            caplog.at_level(logging.INFO, logger="ml.live_inference"),
        ):
            await loop._tick()
        messages = [r.getMessage() for r in caplog.records if "LiveInferenceLoop tick" in r.getMessage()]
        assert messages, "the tick did not log"
        assert "prob=unmeasured" in messages[-1]
        assert not [r for r in caplog.records if "Logging error" in r.getMessage()]

    @pytest.mark.asyncio
    async def test_tick_skips_when_no_ohlcv(self):
        loop = self._make_loop()
        with patch.object(loop, "_fetch_ohlcv", return_value=None):
            await loop._tick()
        assert loop._tick_count == 0

    @pytest.mark.asyncio
    async def test_tick_skips_when_insufficient_bars(self):
        loop = self._make_loop()
        with patch.object(loop, "_fetch_ohlcv", return_value=_ohlcv(3)):
            await loop._tick()
        assert loop._tick_count == 0

    @pytest.mark.asyncio
    async def test_tick_calls_callbacks(self):
        loop = self._make_loop()
        cb = MagicMock()
        loop.add_callback(cb)
        with (
            patch.object(loop, "_fetch_ohlcv", return_value=_daily_ohlcv(120)),
            # _tick re-reads the process-wide predictor each tick; hold the fake for this test.
            patch("ml.live_inference.get_advanced_predictor", return_value=loop._predictor),
            patch.object(loop, "_fetch_macro", return_value=None),
            patch.object(loop, "_apply_signal_filter", side_effect=lambda s, o: s),
        ):
            await loop._tick()
        cb.assert_called_once()
        assert loop._tick_count == 1

    @pytest.mark.asyncio
    async def test_tick_never_scores_an_ineligible_active_model(self):
        loop = self._make_loop()
        loop._check_model_eligibility = MagicMock(
            return_value=SimpleNamespace(
                allowed=False,
                code="LEAKAGE_CONTAMINATED",
                reason="active model evidence is leakage contaminated",
                model="xgb_horizon5_v3",
            )
        )
        cb = MagicMock()
        loop.add_callback(cb)

        with (
            patch.object(loop, "_fetch_ohlcv", return_value=_daily_ohlcv(120)),
            # _tick re-reads the process-wide predictor each tick; hold the fake for this test.
            patch("ml.live_inference.get_advanced_predictor", return_value=loop._predictor),
            patch.object(loop, "_fetch_macro", return_value=None),
        ):
            await loop._tick()

        loop._predictor.predict_signal.assert_not_called()
        cb.assert_called_once()
        signal = cb.call_args.args[0]
        assert signal["direction"] == "neutral"
        assert signal["filtered"] is False
        assert signal["filter_gate"] == "model_eligibility"
        assert signal["eligibility_code"] == "LEAKAGE_CONTAMINATED"
        assert loop.status["last_eligibility_code"] == "LEAKAGE_CONTAMINATED"

    @pytest.mark.asyncio
    async def test_tick_handles_predict_exception(self):
        loop = self._make_loop()
        loop._predictor.predict_signal.side_effect = RuntimeError("model crash")
        with (
            patch.object(loop, "_fetch_ohlcv", return_value=_daily_ohlcv(120)),
            # _tick re-reads the process-wide predictor each tick; hold the fake for this test.
            patch("ml.live_inference.get_advanced_predictor", return_value=loop._predictor),
            patch.object(loop, "_fetch_macro", return_value=None),
        ):
            await loop._tick()
        assert loop._error_count == 1

    @pytest.mark.asyncio
    async def test_tick_handles_callback_exception(self):
        loop = self._make_loop()
        bad_cb = MagicMock(side_effect=RuntimeError("cb crash"))
        loop.add_callback(bad_cb)
        with (
            patch.object(loop, "_fetch_ohlcv", return_value=_daily_ohlcv(120)),
            # _tick re-reads the process-wide predictor each tick; hold the fake for this test.
            patch("ml.live_inference.get_advanced_predictor", return_value=loop._predictor),
            patch.object(loop, "_fetch_macro", return_value=None),
            patch.object(loop, "_apply_signal_filter", side_effect=lambda s, o: s),
        ):
            await loop._tick()  # must not raise
        assert loop._tick_count == 1

    @pytest.mark.asyncio
    async def test_run_stops_on_stop_call(self):
        loop = self._make_loop()
        call_count = 0

        async def fake_tick():
            nonlocal call_count
            call_count += 1
            loop.stop()

        with patch.object(loop, "_tick", side_effect=fake_tick), patch("asyncio.sleep", new_callable=AsyncMock):
            await loop.run()

        assert call_count >= 1
        assert loop._running is False

    @pytest.mark.asyncio
    async def test_run_handles_tick_exception(self):
        loop = self._make_loop()

        async def boom():
            # Stop before raising so there's no subsequent successful tick
            # that would reset _error_count back to 0.
            loop.stop()
            raise RuntimeError("tick error")

        with patch.object(loop, "_tick", side_effect=boom), patch("asyncio.sleep", new_callable=AsyncMock):
            await loop.run()

        assert loop._error_count == 1

    @pytest.mark.asyncio
    async def test_fetch_ohlcv_from_broker_store(self):
        loop = self._make_loop()
        mock_store = MagicMock()
        mock_store.get.return_value = _ohlcv(120)
        mock_module = MagicMock(get_ohlcv_store=MagicMock(return_value=mock_store))
        with patch.dict("sys.modules", {"brokers.ohlcv_store": mock_module}):
            result = await loop._fetch_ohlcv()
        assert result is not None

    @pytest.mark.asyncio
    async def test_fetch_ohlcv_returns_none_when_all_fail(self):
        loop = self._make_loop()
        with patch.dict(
            "sys.modules",
            {
                "brokers.ohlcv_store": None,
                "data_layer.orchestrator": None,
            },
        ):
            result = await loop._fetch_ohlcv()
        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_macro_returns_none(self):
        loop = self._make_loop()
        result = await loop._fetch_macro()
        assert result is None

    def test_apply_signal_filter_fails_closed_on_error(self):
        loop = self._make_loop()
        signal = {"direction": "long", "probability": 0.7, "confidence": 0.4}
        with patch.dict("sys.modules", {"ml.signal_filter": None}):
            result = loop._apply_signal_filter(signal, _ohlcv(120))
        assert result["filtered"] is False
        assert result["direction"] == "neutral"
        assert result["probability"] is None  # refused: absent, never 0.5
        assert result["confidence"] == pytest.approx(0.0)
        assert result["filter_reason"] == "filter_unavailable"
        assert result["filter_gate"] == "signal_filter"

    def test_apply_signal_filter_uses_signal_filter(self):
        loop = self._make_loop()
        signal = {"direction": "long", "probability": 0.7}
        mock_result = MagicMock(passed=True, reason="ok", gate="confidence")
        mock_sf = MagicMock()
        mock_sf.check.return_value = mock_result
        mock_module = MagicMock(get_signal_filter=MagicMock(return_value=mock_sf))
        with patch.dict("sys.modules", {"ml.signal_filter": mock_module}):
            result = loop._apply_signal_filter(signal, _ohlcv(120))
        assert result["filtered"] is True
        assert result["filter_reason"] == "ok"


# ── Singleton ─────────────────────────────────────────────────────────────────


class TestSingleton:
    def test_get_advanced_predictor_returns_same_instance(self):
        import ml.live_inference as li

        li._predictor = None
        from ml.live_inference import get_advanced_predictor, AdvancedModelPredictor

        a = get_advanced_predictor()
        b = get_advanced_predictor()
        assert a is b
        assert isinstance(a, AdvancedModelPredictor)

    def test_symbol_predictors_use_only_their_registered_artifacts(self, tmp_path, monkeypatch):
        import ml.live_inference as li

        monkeypatch.setattr(li, "_predictor", None)
        monkeypatch.setattr(li, "_symbol_predictors", {})
        xau_path = tmp_path / "xauusd.pkl"
        eurusd_path = tmp_path / "eurusd.pkl"
        gbpusd_path = tmp_path / "gbpusd.pkl"
        identities = {
            "XAUUSD": (xau_path, "xauusd-v1", 1),
            "EURUSD": (eurusd_path, "eurusd-v2", 1),
            "GBPUSD": (gbpusd_path, "gbpusd-v3", 1),
        }
        with patch.object(
            li,
            "_active_registry_identity",
            side_effect=lambda symbol=None: identities.get(symbol or "XAUUSD"),
        ):
            xau = li.get_advanced_predictor()
            eurusd = li.get_advanced_predictor("EURUSD")
            gbpusd = li.get_advanced_predictor("GBPUSD")
            unknown = li.get_advanced_predictor("USDJPY")
            eurusd_again = li.get_advanced_predictor("EURUSD")

        assert eurusd.model_path == eurusd_path
        assert eurusd.version == "eurusd-v2"
        assert gbpusd.model_path == gbpusd_path
        assert gbpusd.version == "gbpusd-v3"
        assert eurusd is eurusd_again
        assert gbpusd is not eurusd
        assert unknown.version.startswith("unmapped-symbol:")
        assert unknown is not xau
        assert unknown.model_path not in {xau_path, eurusd_path, gbpusd_path}
