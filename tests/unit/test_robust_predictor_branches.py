# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.

"""
Behavioural coverage for ml/robust_predictor.py: training end to end, the
regime-gated prediction branches (including the refusal contract: an
unmeasured probability is None, never 0.5), threshold calibration,
persistence, the drift detector and feature engineering edge cases.

Refusal contract (AGENTS.md rule 2): a prediction the model cannot make is
``probability=None`` with ``direction=0``. These tests assert ``is None``
explicitly so a regression to a neutral 0.5 fails loudly.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from unittest import mock

import numpy as np
import pandas as pd
import pytest


class _ProbaStub:
    """Ensemble member with a fixed P(up)."""

    def __init__(self, p_up: float):
        self.p_up = p_up

    def predict_proba(self, X):
        return np.tile([1.0 - self.p_up, self.p_up], (len(X), 1))


class _PredictOnlyStub:
    """Ensemble member with no predict_proba: hard class output."""

    def __init__(self, label: int):
        self.label = label

    def predict(self, X):
        return np.full(len(X), self.label)


class _RaisingStub:
    def predict_proba(self, X):
        raise RuntimeError("member broken")


def _ohlcv(n: int = 700, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 1800.0 + np.cumsum(rng.standard_normal(n) * 2)
    df = pd.DataFrame(
        {
            "open": close,
            "high": close + np.abs(rng.standard_normal(n)) + 0.5,
            "low": close - np.abs(rng.standard_normal(n)) - 0.5,
            "close": close,
            "volume": rng.integers(500, 5000, n).astype(float),
        },
        index=pd.date_range("2024-01-01", periods=n, freq="1h"),
    )
    return df


@pytest.fixture(scope="module")
def _fitted_base():
    """Fit once per module: training is the expensive part of these tests."""
    from data_layer.orchestrator import orchestrator

    from ml.robust_predictor import ModelConfig, RobustPredictor

    df = _ohlcv()
    y = pd.Series((df["close"].shift(-1) > df["close"]).astype(int)).iloc[:-1]
    rp = RobustPredictor(ModelConfig(n_splits=3, ensemble_methods=["xgb"], min_train_samples=100, min_test_samples=20))
    # The orchestrator injects dl_* features that are NaN on all but the last
    # row; with them present, feature engineering leaves one row. Train without.
    with mock.patch.object(orchestrator, "get_ml_features", return_value={}):
        rp.fit(df.iloc[:-1], y)
    return rp, df


@pytest.fixture
def no_data_layer():
    """Kept for the training tests that call fit() themselves."""
    from data_layer.orchestrator import orchestrator

    with mock.patch.object(orchestrator, "get_ml_features", return_value={}):
        yield


@pytest.fixture
def trained(_fitted_base):
    """A per-test shallow copy: tests reassign ``models`` / ``selected_features``
    rather than mutating them, so the shared fit is not disturbed."""
    rp, df = _fitted_base
    return copy.copy(rp), df


def _stubbed(models: dict, regime=None):
    from ml.robust_predictor import RobustPredictor

    rp = RobustPredictor()
    rp.models = models
    return rp


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFitEndToEnd:
    def test_fit_trains_models_and_reports_metrics(self, trained):
        rp, _ = trained
        assert list(rp.models) == ["xgb"]
        assert rp.selected_features
        assert rp.last_retrain is not None
        assert rp.feature_importance_history

    def test_fit_returns_metrics_dict(self, no_data_layer):
        from ml.robust_predictor import ModelConfig, RobustPredictor

        df = _ohlcv(seed=3)
        y = pd.Series((df["close"].shift(-1) > df["close"]).astype(int)).iloc[:-1]
        rp = RobustPredictor(
            ModelConfig(n_splits=3, ensemble_methods=["xgb"], min_train_samples=100, min_test_samples=20)
        )
        out = rp.fit(df.iloc[:-1], y)
        assert set(out) == {
            "cv_results",
            "overfitting_score",
            "feature_stability",
            "selected_features",
            "regime_distribution",
        }
        assert out["selected_features"] == rp.selected_features

    def test_fit_with_sample_weights_is_aligned_to_feature_rows(self, no_data_layer):
        from ml.robust_predictor import ModelConfig, RobustPredictor

        df = _ohlcv(seed=4)
        y = pd.Series((df["close"].shift(-1) > df["close"]).astype(int)).iloc[:-1]
        w = np.ones(len(df) - 1)
        rp = RobustPredictor(
            ModelConfig(n_splits=3, ensemble_methods=["xgb"], min_train_samples=100, min_test_samples=20)
        )
        out = rp.fit(df.iloc[:-1], y, sample_weights=w)
        assert out["selected_features"]

    def test_high_overfitting_triggers_stronger_regularisation(self, no_data_layer):
        from ml.robust_predictor import ModelConfig, RobustPredictor

        df = _ohlcv(seed=5)
        y = pd.Series((df["close"].shift(-1) > df["close"]).astype(int)).iloc[:-1]
        rp = RobustPredictor(
            ModelConfig(n_splits=3, ensemble_methods=["xgb"], min_train_samples=100, min_test_samples=20)
        )
        with (
            mock.patch.object(RobustPredictor, "_calculate_overfitting", return_value=0.9),
            mock.patch.object(RobustPredictor, "_apply_stronger_regularization") as strong,
        ):
            rp.fit(df.iloc[:-1], y)
        strong.assert_called_once()


# ---------------------------------------------------------------------------
# Prediction: regime gating, refusal, aggregation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPredictGating:
    def test_unfitted_predict_raises(self):
        from ml.robust_predictor import RobustPredictor

        with pytest.raises(ValueError, match="not trained"):
            RobustPredictor().predict(_ohlcv(60))

    def test_high_volatility_refuses_with_none_not_neutral_half(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        res = rp.predict(df, regime=Regime.HIGH_VOLATILITY)
        assert res.probability is None, "refused prediction must be absent, never 0.5"
        assert res.direction == 0
        assert res.confidence == "low"
        assert res.uncertainty == pytest.approx(1.0)
        assert res.regime is Regime.HIGH_VOLATILITY

    def test_all_members_failing_refuses_with_none(self, trained):
        rp, df = trained
        rp.models = {"bad": _RaisingStub()}
        res = rp.predict(df)
        assert res.probability is None
        assert res.direction == 0
        assert res.features_importance == {}

    def test_bullish_consensus_is_high_confidence(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"a": _ProbaStub(0.9), "b": _ProbaStub(0.85)}
        res = rp.predict(df, regime=Regime.TRENDING)
        assert res.direction == 1
        assert res.confidence == "high"
        assert res.probability == pytest.approx(0.875)
        assert res.model_agreement == pytest.approx(1.0)
        assert res.expected_return > 0

    def test_bullish_medium_band(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"a": _ProbaStub(0.65), "b": _ProbaStub(0.65)}
        res = rp.predict(df, regime=Regime.TRENDING)
        assert res.direction == 1
        assert res.confidence == "medium"

    def test_bearish_high_and_medium(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"a": _ProbaStub(0.1), "b": _ProbaStub(0.1)}
        high = rp.predict(df, regime=Regime.TRENDING)
        assert high.direction == -1 and high.confidence == "high"
        assert high.expected_return < 0

        rp.models = {"a": _ProbaStub(0.35), "b": _ProbaStub(0.35)}
        med = rp.predict(df, regime=Regime.TRENDING)
        assert med.direction == -1 and med.confidence == "medium"

    def test_disagreement_below_agreement_threshold_is_neutral(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        # Mean is bullish (0.60 of 1.0 votes weighted), but 4 of 7 members vote up,
        # so agreement 0.571 < 0.60 and the call is withheld.
        rp.models = {
            **{f"up{i}": _ProbaStub(1.0) for i in range(4)},
            **{f"dn{i}": _ProbaStub(0.49) for i in range(3)},
        }
        res = rp.predict(df, regime=Regime.TRENDING)
        assert res.direction == 0
        assert res.confidence == "low"
        assert res.uncertainty > 0

    def test_mean_reverting_tightens_thresholds(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        # 0.62 clears the trending medium band (0.60) but not the tightened
        # mean-reverting band (0.65).
        rp.models = {"a": _ProbaStub(0.62), "b": _ProbaStub(0.62)}
        trending = rp.predict(df, regime=Regime.TRENDING)
        reverting = rp.predict(df, regime=Regime.MEAN_REVERTING)
        assert trending.direction == 1
        assert reverting.direction == 0

    def test_unknown_regime_downgrades_high_to_medium(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"a": _ProbaStub(0.95), "b": _ProbaStub(0.95)}
        res = rp.predict(df, regime=Regime.UNKNOWN)
        assert res.direction == 1
        assert res.confidence == "medium"

    def test_predict_only_member_contributes_hard_label(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"hard": _PredictOnlyStub(1), "soft": _ProbaStub(0.9)}
        res = rp.predict(df, regime=Regime.TRENDING)
        assert res.direction == 1
        assert res.model_agreement == pytest.approx(1.0)

    def test_failing_member_is_excluded_not_fatal(self, trained):
        from ml.robust_predictor import Regime

        rp, df = trained
        rp.models = {"bad": _RaisingStub(), "ok": _ProbaStub(0.9)}
        res = rp.predict(df, regime=Regime.TRENDING)
        assert res.probability == pytest.approx(0.9)

    def test_regime_detected_when_not_supplied(self, trained):
        rp, df = trained
        res = rp.predict(df)
        assert res.regime is not None

    def test_empty_feature_frame_raises(self, trained):
        rp, _ = trained
        with mock.patch.object(rp, "_engineer_features", return_value=pd.DataFrame()):
            with pytest.raises(ValueError):
                rp.predict(pd.DataFrame())

    def test_missing_selected_feature_is_filled_with_zero(self, trained):
        rp, df = trained
        rp.models = {"a": _ProbaStub(0.5)}
        rp.selected_features = [*rp.selected_features, "not_a_real_feature"]
        res = rp.predict(df)
        assert res.probability is not None


# ---------------------------------------------------------------------------
# Thresholds, return estimate, retraining trigger
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestCalibrateAndEstimate:
    def test_too_few_oos_samples_leaves_defaults(self):
        from ml.robust_predictor import RobustPredictor

        rp = RobustPredictor()
        out = rp.calibrate_thresholds(np.linspace(0, 1, 10), np.zeros(10))
        assert out["calibrated"] is False
        assert "insufficient" in out["reason"]
        assert rp._thresholds_calibrated is False

    def test_calibration_moves_thresholds_from_oos_precision(self):
        from ml.robust_predictor import RobustPredictor

        rng = np.random.default_rng(1)
        probs = rng.uniform(0, 1, 2000)
        # Outcomes follow the probability, so high bins are precise bullish
        # and low bins precise bearish.
        outcomes = (rng.uniform(0, 1, 2000) < probs).astype(float)
        rp = RobustPredictor()
        out = rp.calibrate_thresholds(probs, outcomes, n_bins=10, min_precision=0.55)
        assert out["calibrated"] is True
        assert out["n_oos_samples"] == 2000
        assert len(out["bin_stats"]) == 10
        assert rp._thresholds_calibrated is True
        assert rp._bullish_med_threshold >= 0.5
        assert rp._bearish_med_threshold <= 0.5
        assert rp._bullish_high_threshold >= rp._bullish_med_threshold
        assert rp._bearish_high_threshold <= rp._bearish_med_threshold

    def test_calibration_with_empty_bins_records_nan_precision(self):
        from ml.robust_predictor import RobustPredictor

        probs = np.concatenate([np.full(40, 0.05), np.full(40, 0.95)])
        outcomes = np.concatenate([np.zeros(40), np.ones(40)])
        out = RobustPredictor().calibrate_thresholds(probs, outcomes, n_bins=10)
        empty = [b for b in out["bin_stats"] if b["n"] == 0]
        assert empty and all(np.isnan(b["precision"]) for b in empty)

    def test_estimate_return_sign_and_regime_scaling(self):
        from ml.robust_predictor import Regime, RobustPredictor

        rp = RobustPredictor()
        trend = rp._estimate_return(1, 0.8, Regime.TRENDING)
        revert = rp._estimate_return(1, 0.8, Regime.MEAN_REVERTING)
        unknown = rp._estimate_return(1, 0.8, Regime.UNKNOWN)
        assert trend > revert > 0
        assert unknown == pytest.approx(0.0)
        assert rp._estimate_return(-1, 0.2, Regime.TRENDING) < 0

    def test_should_retrain_on_performance_decay(self):
        from ml.robust_predictor import RobustPredictor

        rp = RobustPredictor()
        history = [0.9] * 60 + [0.2] * 30
        assert rp.should_retrain(history) is True

    def test_should_retrain_when_model_is_stale(self):
        from ml.robust_predictor import RobustPredictor

        rp = RobustPredictor()
        rp.last_retrain = datetime.now(UTC) - timedelta(days=10)
        assert rp.should_retrain([0.6] * 30) is True


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestSaveLoad:
    def test_save_writes_members_and_manifest(self, trained, tmp_path):
        rp, _ = trained
        manifest = rp.save(str(tmp_path / "robust"))
        assert manifest.name == "state.joblib"
        assert (tmp_path / "robust" / "xgb.joblib").exists()

    def test_round_trip_restores_features_and_thresholds(self, trained, tmp_path):
        from ml.robust_predictor import RobustPredictor

        rp, df = trained
        rp._bullish_med_threshold = 0.66
        rp.save(str(tmp_path / "robust"))
        fresh = RobustPredictor()
        fresh.load(str(tmp_path / "robust"))
        assert fresh.selected_features == rp.selected_features
        assert fresh._bullish_med_threshold == pytest.approx(0.66)
        assert set(fresh.models) == set(rp.models)
        assert fresh.predict(df).probability is not None


# ---------------------------------------------------------------------------
# Feature engineering and selection edge cases
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestFeatureEdges:
    def test_engineer_features_without_high_low_or_volume(self):
        from ml.robust_predictor import RobustPredictor

        df = _ohlcv(120)[["close"]]
        with mock.patch("data_layer.orchestrator.orchestrator.get_ml_features", return_value={}):
            feats = RobustPredictor()._engineer_features(df)
        assert "atr_14" not in feats.columns
        assert "volume_sma_ratio" not in feats.columns
        assert not feats.isna().any().any()

    def test_engineer_features_injects_data_layer_on_last_bar_only(self):
        from ml.robust_predictor import RobustPredictor

        df = _ohlcv(120)
        with mock.patch(
            "data_layer.orchestrator.orchestrator.get_ml_features",
            return_value={"spread_z": 1.5},
        ):
            feats = RobustPredictor()._engineer_features(df)
        assert "dl_spread_z" in feats.columns
        assert feats["dl_spread_z"].iloc[-1] == pytest.approx(1.5)

    def test_select_features_drops_near_duplicates(self):
        from ml.robust_predictor import RobustPredictor

        rng = np.random.default_rng(2)
        base = rng.standard_normal(300)
        X = pd.DataFrame(
            {
                "a": base,
                "a_copy": base * 1.0001,
                "noise1": rng.standard_normal(300),
                "noise2": rng.standard_normal(300),
            }
        )
        y = pd.Series((base > 0).astype(int))
        rp = RobustPredictor()
        selected = rp._select_features(X, y)
        assert not {"a", "a_copy"} <= set(selected)
        assert selected

    def test_overfitting_and_stability_scores_are_bounded(self, trained):
        rp, _ = trained
        cv = {"train_scores": [0.9, 0.85], "test_scores": [0.6, 0.55]}
        assert 0.0 <= rp._calculate_overfitting(cv) <= 1.0
        assert 0.0 <= rp._check_feature_stability() <= 1.0

    def test_stronger_regularisation_changes_model_config(self):
        from ml.robust_predictor import RobustPredictor

        rp = RobustPredictor()
        before = (rp.config.max_depth, rp.config.learning_rate)
        rp._apply_stronger_regularization()
        assert (rp.config.max_depth, rp.config.learning_rate) != before


# ---------------------------------------------------------------------------
# Regime detector and drift detector
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRegimeAndDrift:
    def test_regime_detect_returns_one_label_per_row(self):
        from ml.robust_predictor import RegimeDetector

        df = _ohlcv(200)
        labels = RegimeDetector().detect(df)
        assert len(labels) == len(df)

    def test_regime_detect_single_returns_enum(self):
        from ml.robust_predictor import Regime, RegimeDetector

        assert isinstance(RegimeDetector().detect_single(_ohlcv(200)), Regime)

    def test_drift_detector_flags_shift_after_reference(self):
        from ml.robust_predictor import DriftDetector

        rng = np.random.default_rng(7)
        det = DriftDetector()
        det.set_reference(rng.normal(0.0, 1.0, 500))
        results = [det.update(v) for v in rng.normal(5.0, 1.0, 200)]
        flagged = [r for r in results if r is not None]
        assert flagged, "a clear mean shift must eventually be reported"
        assert any(r.detected for r in flagged)
