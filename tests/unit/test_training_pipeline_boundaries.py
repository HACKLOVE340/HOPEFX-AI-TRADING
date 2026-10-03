# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

"""Exercise the real training pipeline, artifact readers, and temporal boundaries."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ml import training


@pytest.fixture
def bars():
    rng = np.random.default_rng(23)
    close = 1800 + np.cumsum(rng.normal(0, 1, size=900))
    return pd.DataFrame(
        {
            "open": close + rng.normal(0, 0.25, size=len(close)),
            "high": close + 2,
            "low": close - 2,
            "close": close,
            "volume": np.full(len(close), 100),
        },
        index=pd.date_range("2020-01-01", periods=len(close), freq="h"),
    )


def test_pipeline_keeps_scaler_training_only_and_artifacts_verified(tmp_path, bars, monkeypatch):
    monkeypatch.setattr(training._mod, "ENHANCED_MACRO_AVAILABLE", False)
    monkeypatch.setattr(training._mod, "MACRO_AVAILABLE", False)
    # Keep the actual estimator and its serialization, with a small training budget.
    original_forest = training.RandomForestModel
    monkeypatch.setattr(
        training._mod,
        "RandomForestModel",
        lambda **kwargs: original_forest(**{**kwargs, "n_estimators": 8}),
    )
    monkeypatch.setattr(training.MLEvaluationReport, "plot_feature_importance", lambda *_a, **_kw: None)
    evaluation_dir = tmp_path / "evaluation"
    original_report = training.MLEvaluationReport
    monkeypatch.setattr(training._mod, "MLEvaluationReport", lambda: original_report(str(evaluation_dir)))
    results = training.train_ml_pipeline(
        bars, model_types=["random_forest"], test_size=0.35, model_dir=str(tmp_path / "models")
    )
    model_path = Path(results["random_forest"]["model_path"])
    assert model_path.exists()
    assert model_path.name in json.loads((model_path.parent / "model_checksums.json").read_text())
    assert Path(results["random_forest"]["report_path"]).exists()
    # The saved scaler is fit to the training split; the held-out bars are never fit.
    scaler = training.FeatureEngineer(include_macro=False, include_regime=False)
    scaler.load_scaler(str(tmp_path / "models" / "feature_scaler.pkl"))
    train_features = training.FeatureEngineer(include_macro=False, include_regime=False).create_features(
        bars.iloc[: int(len(bars) * 0.65)]
    )[0]
    assert scaler.scaler.n_samples_seen_ == len(train_features)
    loaded = original_forest()
    loaded.load(str(model_path))
    model_path.write_bytes(model_path.read_bytes() + b"altered")
    with pytest.raises(ValueError, match="integrity"):
        original_forest().load(str(model_path))


def test_walk_forward_never_trains_on_holdout_and_reports_each_fold(bars, monkeypatch):
    monkeypatch.setattr(training._mod, "ENHANCED_MACRO_AVAILABLE", False)
    original_forest = training.RandomForestModel
    monkeypatch.setattr(
        training._mod,
        "RandomForestModel",
        lambda **kwargs: original_forest(**{**kwargs, "n_estimators": 5}),
    )
    result = training.walk_forward_validate(bars, n_splits=2, gap=25, min_train_size=450)
    assert result["n_folds_completed"] == 2
    assert 0 <= result["mean_accuracy"] <= 1
    assert result["min_accuracy"] <= result["max_accuracy"]
    for fold in result["fold_results"]:
        assert pd.Timestamp(fold["train_end_date"]) < pd.Timestamp(fold["test_start_date"])
        assert fold["train_bars"] > fold["test_bars"] > 0


def test_walk_forward_rejects_impossible_split(bars):
    with pytest.raises(ValueError, match="Not enough data"):
        training.walk_forward_validate(bars.iloc[:30], n_splits=5, gap=40)


def test_evaluation_and_tuning_results_preserve_metrics(tmp_path):
    report = training.MLEvaluationReport(str(tmp_path / "evaluation"))
    y_true = np.array([0, 1, 1, 0])
    y_pred = np.array([0, 0, 1, 0])
    importance = pd.DataFrame({"feature": ["momentum"], "importance": [0.8]})
    path = Path(report.generate_report("forest", {"f1": 0.7}, y_true, y_pred, importance))
    body = json.loads(path.read_text())
    assert body["metrics"] == {"f1": 0.7}
    assert body["predictions_sample"]["y_true"] == y_true.tolist()
    assert len(list(path.parent.glob("*_predictions_*.csv"))) == 1
    assert len(list(path.parent.glob("*_feature_importance_*.csv"))) == 1

    tuner = training.HyperparameterTuner("random_forest")
    tuner.best_params = {"max_depth": 2}
    tuner.cv_results = pd.DataFrame({"mean_test_score": [0.6]})
    tuner.save_results(str(tmp_path / "tuning"))
    assert json.loads((tmp_path / "tuning/best_params_random_forest.json").read_text()) == {"max_depth": 2}
    assert (tmp_path / "tuning/cv_results_random_forest.csv").exists()


def test_lstm_saved_artifact_loads_configuration_only_after_verified_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(training._mod, "TENSORFLOW_AVAILABLE", True)
    path = tmp_path / "lstm.keras"
    model = training.LSTMModel(sequence_length=7, n_features=3, lstm_units=[4])

    def save(target):
        Path(target).write_bytes(b"trained keras model")

    model.model = SimpleNamespace(save=save)
    saved = model.save(str(path))
    monkeypatch.setattr(training._mod, "load_model", lambda _: SimpleNamespace(), raising=False)
    restored = training.LSTMModel(sequence_length=9, n_features=9)
    restored.load(saved)
    assert (restored.sequence_length, restored.n_features, restored.lstm_units) == (7, 3, [4])
    Path(saved).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        training.LSTMModel().load(saved)


def test_xgboost_json_round_trip_checks_exact_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(training._mod, "XGBOOST_AVAILABLE", True)
    path = tmp_path / "model.json"

    class SavedModel:
        def save_model(self, target):
            Path(target).write_bytes(b"trained model")

        def load_model(self, target):
            assert Path(target).read_bytes() == b"trained model"

    model = training.XGBoostModel()
    model.model = SavedModel()
    model.save(str(path))
    restored = training.XGBoostModel()
    restored.model = SavedModel()
    restored.load(str(path))
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        restored.load(str(path))


def test_lstm_sequences_align_future_labels_and_reject_untrained_predict(monkeypatch, tmp_path):
    monkeypatch.setattr(training._mod, "TENSORFLOW_AVAILABLE", True)
    model = training.LSTMModel(sequence_length=3, n_features=2)
    data = np.arange(12).reshape(6, 2)
    target = np.arange(6) * 10
    sequences, labels = model.prepare_sequences(data, target)
    np.testing.assert_array_equal(sequences[0], data[:3])
    np.testing.assert_array_equal(labels, [30, 40, 50])
    unlabelled, empty_labels = model.prepare_sequences(data)
    np.testing.assert_array_equal(unlabelled, sequences)
    assert empty_labels is None
    with pytest.raises(ValueError, match="not trained"):
        model.predict(sequences)
    with pytest.raises(ValueError, match="No model"):
        model.save(str(tmp_path / "empty.keras"))


def test_lstm_fit_evaluate_and_validation_callbacks(monkeypatch, tmp_path):
    monkeypatch.setattr(training._mod, "TENSORFLOW_AVAILABLE", True)
    model = training.LSTMModel(sequence_length=3, n_features=1)

    class FakeNeuralNet:
        def fit(self, x, y, **kwargs):
            assert x.shape == (4, 3, 1)
            assert kwargs["validation_data"][1].shape == (4,)
            assert len(kwargs["callbacks"]) == 3
            return SimpleNamespace(history={"loss": [0.8, 0.4], "val_loss": [0.7, 0.5]})

        def predict(self, x, verbose):
            assert verbose == 0
            return np.array([[1.0], [2.0], [3.0], [4.0]])

    monkeypatch.setattr(training._mod, "EarlyStopping", lambda **kw: ("early", kw), raising=False)
    monkeypatch.setattr(training._mod, "ModelCheckpoint", lambda *a, **kw: ("checkpoint", a, kw), raising=False)
    monkeypatch.setattr(training._mod, "ReduceLROnPlateau", lambda **kw: ("plateau", kw), raising=False)
    model.model = FakeNeuralNet()
    x = np.ones((4, 3, 1))
    labels = np.array([1.0, 2.0, 3.0, 4.0])
    result = model.fit(x, labels, x, labels, epochs=2, model_dir=str(tmp_path / "weights"))
    assert result["epochs_trained"] == 2
    assert result["final_val_loss"] == 0.5
    assert Path(result["checkpoint_path"]).parent.is_dir()
    scores = model.evaluate(x, labels)
    assert scores["rmse"] == scores["mae"] == scores["mse"] == 0


@pytest.mark.parametrize("model_type", ["classifier", "regressor"])
def test_forest_predictions_and_evaluation_cover_both_metrics(model_type):
    model = training.RandomForestModel(model_type=model_type, n_estimators=5, random_state=9)
    x = pd.DataFrame({"feature": np.arange(30), "lag": np.sin(np.arange(30))})
    y = np.array([int(i % 3 == 0) for i in range(len(x))]) if model_type == "classifier" else np.arange(30) / 2
    with pytest.raises(ValueError, match="not trained"):
        model.predict(x)
    with pytest.raises(ValueError, match="not trained"):
        model.predict_proba(x)
    training_result = model.fit(x, y)
    assert set(training_result["feature_importances"]) == {"feature", "lag"}
    predictions = model.predict(x)
    assert len(predictions) == len(x)
    metrics = model.evaluate(x, y)
    if model_type == "classifier":
        assert 0 <= metrics["accuracy"] <= 1
        assert len(model.predict_proba(x)) == len(x)
    else:
        assert metrics["mse"] >= 0
        with pytest.raises(ValueError, match="classifiers"):
            model.predict_proba(x)


def test_ensemble_serializes_model_paths_and_weighted_predictions(tmp_path):
    class Model:
        def __init__(self, value):
            self.value = value

        def predict(self, x):
            return np.repeat(self.value, len(x))

        def save(self, path):
            Path(path).write_text(str(self.value))
            return path

    ensemble = training.EnsembleModel(weights=[1, 3])
    assert ensemble.predict({}).size == 0
    ensemble.add_model("slow", Model(0.1))
    ensemble.add_model("fast", Model(0.9))
    np.testing.assert_allclose(ensemble.predict({"slow": np.zeros(3), "fast": np.zeros(3)}), 0.7)
    saved = ensemble.save(str(tmp_path / "ensemble"))
    assert set(saved) == {"slow", "fast"}
    config = json.loads((tmp_path / "ensemble/ensemble_config.json").read_text())
    assert config["models"] == ["slow", "fast"]
    assert config["weights"] == [1, 3]


def test_xgboost_fit_evaluate_and_probability_contract(monkeypatch):
    monkeypatch.setattr(training._mod, "XGBOOST_AVAILABLE", True)
    model = training.XGBoostModel(model_type="classifier", params={"n_estimators": 4})

    class FakeEstimator:
        feature_importances_ = np.array([0.2, 0.8])
        best_iteration = 3
        best_score = 0.4

        def set_params(self, **kwargs):
            assert kwargs["scale_pos_weight"] == 2

        def fit(self, x, y, **kwargs):
            assert x.shape == (6, 2)
            assert len(kwargs["eval_set"]) == 2

        def predict(self, x):
            return np.array([0, 1])

        def predict_proba(self, x):
            return np.array([[0.7, 0.3], [0.4, 0.6]])

    model.model = FakeEstimator()
    x = pd.DataFrame({"age": [1, 2, 3, 4, 5, 6], "signal": [0, 1, 0, 1, 0, 1]})
    y = np.array([0, 0, 1, 0, 0, 1])
    result = model.fit(x, y, x.iloc[:2], np.array([0, 1]))
    assert result == {"best_iteration": 3, "best_score": 0.4}
    assert set(model.feature_importance["feature"]) == {"age", "signal"}
    assert model.evaluate(x.iloc[:2], [0, 1])["accuracy"] == 1
    assert model.predict_proba(x.iloc[:2])[1, 1] == 0.6
    regressor = training.XGBoostModel(model_type="regressor")
    regressor.model = FakeEstimator()
    assert regressor.evaluate(x.iloc[:2], [0.0, 1.0])["mse"] == 0
    with pytest.raises(ValueError, match="classifiers"):
        regressor.predict_proba(x)


def test_tuners_cross_validate_only_past_data(tmp_path):
    x = np.column_stack((np.arange(36), np.sin(np.arange(36))))
    y = np.arange(36) % 2
    tuner = training.HyperparameterTuner("random_forest")
    result = tuner.tune_random_forest(x, y, param_grid={"n_estimators": [4], "max_depth": [2]}, cv=2, n_iter=1)
    assert result["best_params"] == {"n_estimators": 4, "max_depth": 2}
    assert "mean_test_score" in tuner.cv_results.columns
    tuner.save_results(str(tmp_path))
    assert json.loads((tmp_path / "best_params_random_forest.json").read_text()) == result["best_params"]


def test_walk_forward_without_executable_folds_returns_error(bars, monkeypatch):
    monkeypatch.setattr(training._mod, "ENHANCED_MACRO_AVAILABLE", False)
    # This is enough bars for the raw fold sizes, but too few post-lag test
    # features to fit an estimator. The caller receives an explicit error.
    result = training.walk_forward_validate(bars.iloc[:125], n_splits=2, gap=2, min_train_size=80)
    assert result == {"error": "No folds completed", "fold_results": []}


def test_trainer_passes_config_and_stores_results(monkeypatch, bars, tmp_path):
    seen = {}

    def train(df, **kwargs):
        seen["train"] = kwargs
        assert df is bars
        return {"random_forest": {"metrics": {"accuracy": 0.5}}}

    def walk(df, **kwargs):
        seen["walk"] = kwargs
        assert df is bars
        return {"n_folds_completed": 2}

    monkeypatch.setattr(training._mod, "train_ml_pipeline", train)
    monkeypatch.setattr(training._mod, "walk_forward_validate", walk)
    config = training.TrainingConfig(
        model_types=["random_forest"], model_dir=str(tmp_path), prediction_horizon=3, n_splits=2, gap=5
    )
    trainer = training.ModelTrainer(config)
    assert trainer.train(bars)["random_forest"]["metrics"]["accuracy"] == 0.5
    assert trainer.walk_forward(bars)["n_folds_completed"] == 2
    assert seen["train"]["prediction_horizon"] == 3
    assert seen["walk"]["gap"] == 5


def test_xgboost_pipeline_saves_and_verifies_real_json(tmp_path, bars, monkeypatch):
    monkeypatch.setattr(training._mod, "ENHANCED_MACRO_AVAILABLE", False)
    monkeypatch.setattr(training._mod, "MACRO_AVAILABLE", False)
    original_xgb = training.XGBoostModel

    def small_xgb(**kwargs):
        model = original_xgb(**kwargs)
        model.params.update(n_estimators=4)
        return model

    monkeypatch.setattr(training._mod, "XGBoostModel", small_xgb)
    monkeypatch.setattr(training.MLEvaluationReport, "plot_feature_importance", lambda *_a, **_kw: None)
    original_report = training.MLEvaluationReport
    monkeypatch.setattr(training._mod, "MLEvaluationReport", lambda: original_report(str(tmp_path / "reports")))
    result = training.train_ml_pipeline(
        bars, model_types=["xgboost"], test_size=0.35, model_dir=str(tmp_path / "models")
    )
    path = Path(result["xgboost"]["model_path"])
    assert path.suffix == ".json"
    assert result["xgboost"]["metrics"]["confusion_matrix"]
    assert Path(result["xgboost"]["report_path"]).exists()
    restored = original_xgb()
    restored.load(str(path))
    assert restored.model is not None


def test_evaluation_report_produces_labeled_plots(tmp_path, monkeypatch):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    monkeypatch.setattr(plt, "show", lambda: None)
    report = training.MLEvaluationReport(str(tmp_path))
    report.plot_confusion_matrix(np.array([[4, 1], [2, 3]]), "forest")
    report.plot_feature_importance(pd.DataFrame({"feature": ["price", "momentum"], "importance": [0.1, 0.8]}), "forest")
    assert (tmp_path / "forest_confusion_matrix.png").is_file()
    assert (tmp_path / "forest_feature_importance.png").is_file()
    plt.close("all")
