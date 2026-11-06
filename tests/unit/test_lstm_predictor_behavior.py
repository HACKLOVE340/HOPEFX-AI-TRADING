# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Exercise the LSTM's data and prediction contract without requiring TensorFlow."""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

MinMaxScaler = importlib.import_module("sklearn.preprocessing").MinMaxScaler

from ml.models import lstm_predictor as lstm

pytestmark = pytest.mark.unit


@pytest.fixture
def predictor(monkeypatch):
    # TensorFlow is optional in CI; use the real sklearn scalers with a stub
    # neural network so the data transformations remain observable.
    monkeypatch.setattr(lstm, "TENSORFLOW_AVAILABLE", True)
    monkeypatch.setattr(lstm, "MinMaxScaler", MinMaxScaler)
    return lstm.LSTMPredictor(sequence_length=2, features_count=2)


def test_constructor_refuses_missing_tensorflow(monkeypatch):
    monkeypatch.setattr(lstm, "TENSORFLOW_AVAILABLE", False)
    with pytest.raises(ImportError, match="TensorFlow"):
        lstm.LSTMPredictor()


def test_prepare_data_scales_sequences_and_target_price_from_training_window(predictor):
    prices = np.array([[10.0, 100.0], [20.0, 200.0], [30.0, 300.0], [40.0, 400.0]])
    X, y = predictor.prepare_data(prices, target_index=1)

    assert X.shape == (2, 2, 2)
    assert y.shape == (2, 1)
    np.testing.assert_allclose(X[0], [[0.0, 0.0], [1 / 3, 1 / 3]])
    np.testing.assert_allclose(y[:, 0], [2 / 3, 1.0])
    np.testing.assert_allclose(predictor.price_scaler.inverse_transform(y)[:, 0], [300.0, 400.0])


def test_build_model_compiles_the_sequence_architecture(predictor, monkeypatch):
    calls: list[tuple[str, tuple, dict]] = []

    def layer(name):
        def make(*args, **kwargs):
            calls.append((name, args, kwargs))
            return name

        return make

    model = Mock()
    monkeypatch.setattr(lstm, "LSTM", layer("LSTM"), raising=False)
    monkeypatch.setattr(lstm, "Dropout", layer("Dropout"), raising=False)
    monkeypatch.setattr(lstm, "Dense", layer("Dense"), raising=False)
    monkeypatch.setattr(lstm, "Adam", layer("Adam"), raising=False)
    monkeypatch.setattr(lstm, "Sequential", lambda layers: (model.added_layers.extend(layers), model)[1])
    model.added_layers = []

    assert predictor.build_model() is model
    assert model.added_layers == ["LSTM", "Dropout", "LSTM", "Dropout", "Dense", "Dropout", "Dense", "Dense"]
    assert calls[0][2]["input_shape"] == (2, 2)
    assert calls[0][2]["return_sequences"] is True
    assert calls[2][2]["return_sequences"] is False
    model.compile.assert_called_once_with(optimizer="Adam", loss="mse", metrics=["mae"])


@pytest.mark.parametrize("with_validation", [False, True])
def test_train_passes_validation_and_callbacks_to_model(predictor, monkeypatch, with_validation):
    callbacks = []

    def make_callback(**kwargs):
        callbacks.append(kwargs)
        return kwargs

    monkeypatch.setattr(lstm, "EarlyStopping", make_callback, raising=False)
    monkeypatch.setattr(lstm, "ReduceLROnPlateau", make_callback, raising=False)
    network = Mock()
    network.fit.return_value = SimpleNamespace(history={"loss": [0.25]})
    predictor.build_model = lambda: setattr(predictor, "model", network)
    X, y = np.ones((3, 2, 2)), np.ones((3, 1))
    val_X, val_y = (X, y) if with_validation else (None, None)

    assert predictor.train(X, y, val_X, val_y, epochs=2, batch_size=3, verbose=0) == {"loss": [0.25]}
    assert predictor.history.history == {"loss": [0.25]}
    assert network.fit.call_args.kwargs["validation_data"] == ((X, y) if with_validation else None)
    assert network.fit.call_args.kwargs["epochs"] == 2
    assert [callback["monitor"] for callback in callbacks] == ["val_loss" if with_validation else "loss"] * 2


def test_predict_rejects_untrained_model(predictor):
    with pytest.raises(ValueError, match="not trained"):
        predictor.predict(np.zeros((1, 2, 2)))


def test_predict_restores_prices_and_bounds_without_fitting_on_test_data(predictor):
    training_data = np.array([[10.0, 100.0], [20.0, 200.0], [30.0, 300.0], [40.0, 400.0]])
    predictor.prepare_data(training_data, target_index=1)
    predictor.model = SimpleNamespace(predict=lambda _X, verbose: np.array([[0.5], [1.0]]))

    result = predictor.predict(np.zeros((2, 2, 2)))

    assert [p.predicted_price for p in result] == pytest.approx([250.0, 400.0])
    assert [p.upper_bound for p in result] == pytest.approx([255.0, 408.0])
    assert [p.lower_bound for p in result] == pytest.approx([245.0, 392.0])
    assert all(p.confidence == 0.85 and p.trend_direction == "NEUTRAL" for p in result)


def test_walk_forward_runs_each_window_and_reports_errors(predictor):
    data = np.column_stack((np.arange(15, dtype=float), np.arange(15, dtype=float) * 10))
    network = SimpleNamespace(predict=lambda X, verbose: np.zeros((len(X), 1)))
    calls = []

    def build():
        predictor.model = network

    def train(*args, **kwargs):
        calls.append(kwargs)

    predictor.build_model = build
    predictor.train = train
    result = predictor.walk_forward_validation(data, initial_train_size=8, step_size=4)

    assert len(calls) == 2
    assert [len(group) for group in (result["predictions"], result["actuals"])] == [3, 3]
    assert len(result["mae"]) == len(result["rmse"]) == 2
    assert all(np.isfinite(result[metric]).all() for metric in ("mae", "rmse"))


def test_ensemble_trains_each_network_and_averages_predictions(monkeypatch):
    networks = []

    class FakePredictor:
        def __init__(self):
            position = len(networks) + 1.0
            self.model = SimpleNamespace(predict=lambda _X, verbose: np.array([[position]]))
            networks.append(self)
            self.build_model = Mock()
            self.train = Mock()

    monkeypatch.setattr(lstm, "LSTMPredictor", FakePredictor)
    ensemble = lstm.EnsembleLSTMPredictor(num_models=3)
    X, y = np.ones((1, 2, 2)), np.ones((1, 1))
    ensemble.train_ensemble(X, y, X, y)

    assert len(ensemble.models) == 3
    assert all(network.build_model.call_count == 1 and network.train.call_count == 1 for network in networks)
    np.testing.assert_allclose(ensemble.predict(X), [[2.0]])
