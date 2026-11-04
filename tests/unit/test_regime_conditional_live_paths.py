# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.

"""
Behavioural coverage for the live paths of ml/regime_conditional.py:
``predict_live`` and ``predict_with_orchestrator``, evaluation, persistence
and the module singleton.

Refusal contract (AGENTS.md rule 2): a refused prediction carries
``probability`` / ``probabilities`` of ``None``, never 0.5, and a refused
direction is never a class-0 ("down") label. A model whose ``predict_proba``
raises is a refusal, not a neutral signal.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _ohlcv(n: int = 500, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 2000.0 + np.cumsum(rng.standard_normal(n) * 2)
    return pd.DataFrame(
        {
            "open": close,
            "high": close + np.abs(rng.standard_normal(n)) + 0.5,
            "low": close - np.abs(rng.standard_normal(n)) - 0.5,
            "close": close,
            "volume": rng.integers(500, 5000, n).astype(float),
        },
        index=pd.date_range("2024-01-01", periods=n, freq="h"),
    )


@pytest.fixture(scope="module")
def fitted():
    """A RegimeConditionalModel fitted on regime features built from OHLCV."""
    from ml.regime_conditional import RegimeConditionalModel, add_regime_features

    ohlcv = _ohlcv()
    X = add_regime_features(ohlcv)
    y = pd.Series((ohlcv["close"].shift(-1) > ohlcv["close"]).astype(int).values, index=ohlcv.index)
    # The last bar has no label; drop it from training, keep the frame for prediction.
    model = RegimeConditionalModel().fit(X.iloc[:-1], y.iloc[:-1])
    return model, ohlcv, X


def _tick(confidence: float):
    return SimpleNamespace(confidence=confidence)


@pytest.fixture
def orch():
    from data_layer.orchestrator import orchestrator

    with (
        # A measured, full-confidence tick: scored-path tests need quality to be measured.
        mock.patch.object(orchestrator, "get_latest_tick", return_value=_tick(1.0)),
        mock.patch.object(orchestrator, "get_ml_features", return_value={}),
    ):
        yield orchestrator


# ---------------------------------------------------------------------------
# predict_live
# ---------------------------------------------------------------------------


class TestPredictLive:
    def test_unfitted_raises(self):
        from ml.regime_conditional import RegimeConditionalModel

        with pytest.raises(RuntimeError, match="fit"):
            RegimeConditionalModel().predict_live(_ohlcv(60))

    def test_quality_gate_refuses_with_none(self, fitted, orch):
        model, ohlcv, _ = fitted
        with mock.patch.object(orch, "get_latest_tick", return_value=_tick(0.10)):
            out = model.predict_live(ohlcv, min_data_quality=0.40)
        assert out["probability"] is None, "gated prediction must be absent, never 0.5"
        assert out["direction"] == "neutral"
        assert out["quality_gate_passed"] is False
        assert out["model_used"] == "none"

    def test_live_prediction_on_ohlcv_is_scored(self, fitted, orch):
        model, ohlcv, _ = fitted
        out = model.predict_live(ohlcv)
        assert out["quality_gate_passed"] is True
        assert out["abstain"] is False
        assert out["probability"] is not None
        assert 0.0 < out["probability"] < 1.0
        assert out["direction"] in {"long", "short", "neutral"}
        assert out["model_used"] in {"regime_specific", "global_fallback"}
        assert out["latency_ms"] >= 0

    def test_an_absent_sentiment_reading_is_none_not_neutral(self, fitted, orch):
        """`get_ml_features()` returning {} means no reading arrived.

        The payload used to say `sentiment_score: 0.0` — a neutral news reading,
        which is a measurement — for a key the orchestrator never sent. A
        measured 0.0 still comes through as 0.0; only the absence changed.
        """
        model, ohlcv, _ = fitted
        out = model.predict_live(ohlcv)
        assert out["sentiment_score"] is None
        assert out["macro_impact"] is None
        assert out["sentiment_scale"] == pytest.approx(1.0)

        with mock.patch.object(orch, "get_ml_features", return_value={"news_sentiment_score": 0.0}):
            neutral = model.predict_live(ohlcv)
        assert neutral["sentiment_score"] == pytest.approx(0.0)

    def test_live_prediction_with_extra_features(self, fitted, orch):
        model, _, X = fitted
        out = model.predict_live(X, extra_features=X)
        assert out["probability"] is not None

    def test_direction_thresholds_are_applied(self, fitted, orch):
        model, ohlcv, _ = fitted
        with (
            mock.patch.object(model, "_global_model", new=_FixedProba(0.9)),
            mock.patch.object(model, "_regime_models", new={}),
        ):
            out = model.predict_live(ohlcv)
        assert out["direction"] == "long"

        with (
            mock.patch.object(model, "_global_model", new=_FixedProba(0.1)),
            mock.patch.object(model, "_regime_models", new={}),
        ):
            out = model.predict_live(ohlcv)
        assert out["direction"] == "short"

    def test_high_sentiment_scales_confidence_toward_half(self, fitted, orch):
        model, ohlcv, _ = fitted
        with (
            mock.patch.object(model, "_global_model", new=_FixedProba(0.9)),
            mock.patch.object(model, "_regime_models", new={}),
            mock.patch.object(orch, "get_ml_features", return_value={"news_sentiment_score": 0.9}),
        ):
            out = model.predict_live(ohlcv)
        assert out["sentiment_scale"] == pytest.approx(0.80)
        assert out["probability"] < 0.9

    def test_parabolic_regime_abstains_with_none(self, fitted, orch):
        model, ohlcv, _ = fitted
        with mock.patch("ml.regime_conditional.is_parabolic_bubble_regime", return_value=True):
            out = model.predict_live(ohlcv)
        assert out["abstain"] is True
        assert out["probability"] is None
        assert out["regime"] == "high_vol_parabolic"
        assert "HIGH_VOL_PARABOLIC" in out["abstain_reason"]

    def test_predict_proba_failure_refuses_not_neutral(self, fitted, orch):
        """Regression: a raising model used to fall back to 0.5 and report a
        neutral signal. It must refuse with ``probability is None``."""
        model, ohlcv, _ = fitted
        with (
            mock.patch.object(model, "_global_model", new=_RaisingProba()),
            mock.patch.object(model, "_regime_models", new={}),
        ):
            out = model.predict_live(ohlcv)
        assert out["probability"] is None
        assert out["abstain"] is True
        assert out["model_used"] == "none"
        assert out["abstain_reason"] == "model.predict_proba raised"

    def test_orchestrator_failure_refuses_unmeasured_quality(self, fitted):
        # No measured quality means no prediction. Quality is never assumed to be 1.0.
        from data_layer.orchestrator import orchestrator

        model, ohlcv, _ = fitted
        with mock.patch.object(orchestrator, "get_latest_tick", side_effect=RuntimeError("down")):
            out = model.predict_live(ohlcv)
        assert out["data_quality"] is None
        assert out["quality_gate_passed"] is False
        assert out["probability"] is None
        assert out["direction"] == "neutral"


class _FixedProba:
    def __init__(self, p_up: float):
        self.p_up = p_up

    def predict_proba(self, X):
        return np.tile([1.0 - self.p_up, self.p_up], (len(X), 1))


class _RaisingProba:
    def predict_proba(self, X):
        raise RuntimeError("model broken")


# ---------------------------------------------------------------------------
# predict_with_orchestrator and instrumentation
# ---------------------------------------------------------------------------


class TestPredictWithOrchestrator:
    def test_quality_gate_refusal_is_none_arrays(self, fitted, orch):
        model, _, X = fitted
        with mock.patch.object(orch, "get_latest_tick", return_value=_tick(0.05)):
            out = model.predict_with_orchestrator(X.iloc[-20:])
        assert out["quality_gate_passed"] is False
        assert all(v is None for v in out["probabilities"])
        assert all(v is None for v in out["predictions"]), "a refusal is not a class-0 'down' label"
        assert len(out["probabilities"]) == 20

    def test_parabolic_abstain_is_none_arrays(self, fitted, orch):
        model, _, X = fitted
        with mock.patch("ml.regime_conditional.is_parabolic_bubble_regime", return_value=True):
            out = model.predict_with_orchestrator(X.iloc[-10:])
        assert out["abstain"] is True
        assert all(v is None for v in out["probabilities"])
        assert all(v is None for v in out["predictions"])

    def test_scored_path_returns_labels_and_probabilities(self, fitted, orch):
        model, _, X = fitted
        out = model.predict_with_orchestrator(X.iloc[-10:])
        assert out["quality_gate_passed"] is True
        assert len(out["predictions"]) == 10
        assert set(np.unique(out["predictions"])) <= {0, 1}
        assert np.all((out["probabilities"] >= 0) & (out["probabilities"] <= 1))

    def test_an_absent_sentiment_reading_is_none_not_neutral(self, fitted, orch):
        """`get_ml_features()` returning {} means no reading arrived.

        The payload used to say `sentiment_score: 0.0`, which is a neutral news
        reading — a measurement — for a key the orchestrator never sent. The
        nudge applied is 1.0 either way (no shrink), and that is the honest
        difference: no reading, no nudge, nothing claimed.
        """
        model, _, X = fitted
        out = model.predict_with_orchestrator(X.iloc[-10:])
        assert out["sentiment_score"] is None
        assert out["macro_impact"] is None
        assert out["sentiment_scale"] == pytest.approx(1.0)

    def test_sentiment_nudge_scales_probabilities(self, fitted, orch):
        model, _, X = fitted
        with mock.patch.object(orch, "get_ml_features", return_value={"news_sentiment_score": -0.8}):
            out = model.predict_with_orchestrator(X.iloc[-10:])
        assert out["sentiment_scale"] == pytest.approx(0.80)

    def test_orchestrator_failure_refuses_unmeasured_quality(self, fitted):
        from data_layer.orchestrator import orchestrator

        model, _, X = fitted
        with mock.patch.object(orchestrator, "get_latest_tick", side_effect=RuntimeError("down")):
            out = model.predict_with_orchestrator(X.iloc[-5:])
        assert out["data_quality"] is None
        assert out["quality_gate_passed"] is False
        assert all(p is None for p in out["probabilities"])
        assert all(p is None for p in out["predictions"])

    def test_predict_proba_instrumented_returns_probabilities(self, fitted):
        model, _, X = fitted
        proba = model.predict_proba_instrumented(X.iloc[-15:], symbol="XAU_USD")
        assert proba.shape == (15, 2)


# ---------------------------------------------------------------------------
# Evaluation, persistence, singleton
# ---------------------------------------------------------------------------


class TestEvaluatePersist:
    def test_evaluate_reports_overall_and_per_regime(self, fitted):
        model, ohlcv, X = fitted
        y = pd.Series((ohlcv["close"].shift(-1) > ohlcv["close"]).astype(int).values, index=ohlcv.index)
        out = model.evaluate(X.iloc[:-1], y.iloc[:-1])
        assert set(out) >= {"overall", "mean_reverting", "trending", "mixed", "regime_counts"}
        assert out["overall"]["n"] == len(X) - 1

    def test_evaluate_before_fit_raises(self):
        from ml.regime_conditional import RegimeConditionalModel

        with pytest.raises(RuntimeError, match="fit"):
            RegimeConditionalModel().evaluate(_ohlcv(60), pd.Series(np.zeros(60)))

    def test_save_before_fit_raises(self, tmp_path):
        from ml.regime_conditional import RegimeConditionalModel

        with pytest.raises(RuntimeError, match="fit"):
            RegimeConditionalModel().save(str(tmp_path / "m.joblib"))

    def test_load_refuses_unverified_file(self, fitted, tmp_path):
        from ml.regime_conditional import RegimeConditionalModel

        model, _, _ = fitted
        path = model.save(str(tmp_path / "rcm.joblib"))
        with mock.patch("ml._verify_checksum", return_value=False):
            with pytest.raises(ValueError, match="integrity"):
                RegimeConditionalModel.load(path)

    def test_round_trip_when_verified(self, fitted, tmp_path):
        from ml.regime_conditional import RegimeConditionalModel

        model, ohlcv, X = fitted
        path = model.save(str(tmp_path / "rcm.joblib"))
        with mock.patch("ml._verify_checksum", return_value=True):
            loaded = RegimeConditionalModel.load(path)
        assert loaded._is_fitted
        assert loaded._feature_names == model._feature_names
        np.testing.assert_allclose(loaded.predict_proba(X.iloc[-5:]), model.predict_proba(X.iloc[-5:]))

    def test_singleton_returns_none_without_saved_model(self, tmp_path, monkeypatch):
        from ml import regime_conditional as rc

        monkeypatch.setattr(rc, "_rcm_singleton", None)
        monkeypatch.setattr(rc, "_rcm_path", None)
        assert rc.get_regime_conditional_model(str(tmp_path / "absent.joblib")) is None

    def test_singleton_loads_and_caches(self, fitted, tmp_path, monkeypatch):
        from ml import regime_conditional as rc

        model, _, _ = fitted
        path = model.save(str(tmp_path / "rcm.joblib"))
        monkeypatch.setattr(rc, "_rcm_singleton", None)
        monkeypatch.setattr(rc, "_rcm_path", None)
        with mock.patch("ml._verify_checksum", return_value=True):
            first = rc.get_regime_conditional_model(path)
            second = rc.get_regime_conditional_model(path)
        assert first is not None and first is second

    def test_singleton_returns_none_when_load_fails(self, fitted, tmp_path, monkeypatch):
        from ml import regime_conditional as rc

        model, _, _ = fitted
        path = model.save(str(tmp_path / "rcm.joblib"))
        monkeypatch.setattr(rc, "_rcm_singleton", None)
        monkeypatch.setattr(rc, "_rcm_path", None)
        with mock.patch("ml._verify_checksum", return_value=False):
            assert rc.get_regime_conditional_model(path) is None


class TestWalkForward:
    def test_walk_forward_returns_per_fold_metrics(self, fitted):
        from ml import regime_conditional as rc

        _, ohlcv, X = fitted
        y = pd.Series((ohlcv["close"].shift(-1) > ohlcv["close"]).astype(int).values, index=ohlcv.index)
        out = rc.walk_forward_regime_eval(X.iloc[:-1], y.iloc[:-1], n_splits=3)
        assert isinstance(out, dict)
        assert out
