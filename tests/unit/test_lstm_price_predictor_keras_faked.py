"""ml/models/lstm.py (LSTMPricePredictor) with TensorFlow/Keras replaced by fakes.

TensorFlow is not installed in CI, so build()/train()/predict() are exercised against
a recording fake of the four keras modules the class imports. Nothing here trains a
network; what is asserted is the architecture the class asks keras for and how it
shapes, scales and reports data around the (fake) model.
"""

from __future__ import annotations

import sys
import types

import numpy as np
import pytest

from ml.models.lstm import LSTMPricePredictor

pytestmark = pytest.mark.unit


class _Layer:
    def __init__(self, kind: str, **kw):
        self.kind, self.kw = kind, kw


class _History:
    def __init__(self, loss, val_loss=None):
        self.history = {"loss": loss, "mae": [0.5] * len(loss)}
        if val_loss is not None:
            self.history["val_loss"] = val_loss
            self.history["val_mae"] = [0.6] * len(val_loss)


class FakeSequential:
    instances: list[FakeSequential] = []
    fail_on_add = False

    def __init__(self):
        self.layers: list[_Layer] = []
        self.compiled: dict | None = None
        self.fit_kwargs: dict | None = None
        self.fit_raises: Exception | None = None
        self.predict_raises: Exception | None = None
        FakeSequential.instances.append(self)

    def add(self, layer):
        if FakeSequential.fail_on_add:
            raise RuntimeError("keras exploded")
        self.layers.append(layer)

    def compile(self, **kw):
        self.compiled = kw

    def fit(self, X, y, **kw):
        if self.fit_raises:
            raise self.fit_raises
        self.fit_kwargs = {"X": X, "y": y, **kw}
        has_val = kw.get("validation_data") is not None
        return _History([0.3, 0.2, 0.1], [0.4, 0.3, 0.25] if has_val else None)

    def predict(self, X, verbose=0):
        if self.predict_raises:
            raise self.predict_raises
        return np.full((len(X), 1), 0.5)

    def summary(self, print_fn=None):
        print_fn("fake summary")


@pytest.fixture
def keras(monkeypatch):
    FakeSequential.instances = []
    FakeSequential.fail_on_add = False

    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, m)
        return m

    mod("tensorflow")
    mod("tensorflow.keras")
    mod(
        "tensorflow.keras.layers",
        LSTM=lambda **kw: _Layer("LSTM", **kw),
        Dense=lambda **kw: _Layer("Dense", **kw),
        Dropout=lambda rate: _Layer("Dropout", rate=rate),
    )
    mod("tensorflow.keras.models", Sequential=FakeSequential)
    mod("tensorflow.keras.optimizers", Adam=lambda learning_rate: ("Adam", learning_rate))
    mod("tensorflow.keras.callbacks", EarlyStopping=lambda **kw: ("EarlyStopping", kw))
    return FakeSequential


def _series(n: int, seed: int = 0) -> np.ndarray:
    return np.cumsum(np.random.default_rng(seed).normal(size=n)) + 100.0


def test_build_stacks_lstm_dropout_layers_and_compiles(keras) -> None:
    p = LSTMPricePredictor(
        config={"sequence_length": 7, "lstm_units": [16, 8, 4], "dropout": 0.3, "learning_rate": 0.01}
    )
    p.build()
    layers = keras.instances[-1].layers
    kinds = [(layer.kind, layer.kw) for layer in layers]
    assert [k for k, _ in kinds] == ["LSTM", "Dropout", "LSTM", "Dropout", "LSTM", "Dropout", "Dense"]
    assert kinds[0][1] == {"units": 16, "return_sequences": True, "input_shape": (7, 1)}
    assert kinds[2][1] == {"units": 8, "return_sequences": True}
    assert kinds[4][1] == {"units": 4, "return_sequences": False}  # only the last LSTM collapses the sequence
    assert all(kw["rate"] == 0.3 for k, kw in kinds if k == "Dropout")
    assert kinds[-1][1] == {"units": 1}
    assert keras.instances[-1].compiled == {
        "optimizer": ("Adam", 0.01),
        "loss": "mean_squared_error",
        "metrics": ["mae"],
    }
    assert p.model is keras.instances[-1]


def test_build_single_lstm_layer_returns_a_vector(keras) -> None:
    p = LSTMPricePredictor(config={"lstm_units": [10]})
    p.build()
    first = keras.instances[-1].layers[0]
    assert first.kw["return_sequences"] is False


def test_build_without_tensorflow_raises_import_error(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "tensorflow.keras.layers", None)  # makes the import raise ImportError
    p = LSTMPricePredictor()
    with pytest.raises(ImportError):
        p.build()
    assert p.model is None


def test_build_reraises_other_keras_failures(keras) -> None:
    keras.fail_on_add = True
    p = LSTMPricePredictor()
    with pytest.raises(RuntimeError, match="keras exploded"):
        p.build()
    assert p.model is None


def test_train_builds_model_scales_and_reports_history(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5, "epochs": 3, "batch_size": 4})
    x, y = _series(40), _series(40, seed=1)
    out = p.train(x, y)
    assert p.is_trained and p.model is not None
    assert out["loss"] == [0.3, 0.2, 0.1]
    assert out["val_loss"] is None and out["mae"] == [0.5, 0.5, 0.5]
    fit = keras.instances[-1].fit_kwargs
    assert fit["X"].shape == (35, 5, 1)  # (n - sequence_length) windows, one feature
    assert fit["epochs"] == 3 and fit["batch_size"] == 4 and fit["verbose"] == 0
    assert fit["validation_data"] is None
    assert fit["callbacks"] == [("EarlyStopping", {"monitor": "loss", "patience": 10, "restore_best_weights": True})]
    assert p.scaler_X is not None and p.scaler_y is not None
    rec = p.training_history[-1]
    assert rec["epochs"] == 3 and rec["final_loss"] == pytest.approx(0.1) and rec["final_val_loss"] is None
    # training data is scaled to [0, 1]
    assert fit["X"].min() >= 0.0 and fit["X"].max() <= 1.0


def test_train_with_validation_monitors_val_loss(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    out = p.train(_series(40), _series(40, 1), X_val=_series(20, 2), y_val=_series(20, 3))
    fit = keras.instances[-1].fit_kwargs
    assert fit["validation_data"][0].shape == (15, 5, 1)
    assert fit["callbacks"][0][1]["monitor"] == "val_loss"
    assert out["val_loss"] == [0.4, 0.3, 0.25] and out["val_mae"] == [0.6, 0.6, 0.6]
    assert p.training_history[-1]["final_val_loss"] == pytest.approx(0.25)


def test_train_reuses_an_existing_model(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    p.build()
    n = len(keras.instances)
    p.train(_series(30), _series(30, 1))
    assert len(keras.instances) == n


def test_train_failure_is_reraised_and_leaves_model_untrained(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    p.build()
    p.model.fit_raises = RuntimeError("diverged")
    with pytest.raises(RuntimeError, match="diverged"):
        p.train(_series(30), _series(30, 1))
    assert p.is_trained is False and p.training_history == []


def test_predict_returns_one_value_per_window_in_original_units(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    x, y = _series(40), _series(40, 1)
    p.train(x, y)
    preds = p.predict(x[:20])
    assert preds.shape == (15,)
    # the fake model emits 0.5 in scaled space -> midpoint of the fitted y range
    assert preds[0] == pytest.approx((y.min() + y.max()) / 2)


def test_predict_failure_is_reraised(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    p.train(_series(30), _series(30, 1))
    p.model.predict_raises = RuntimeError("bad batch")
    with pytest.raises(RuntimeError, match="bad batch"):
        p.predict(_series(12))


def test_predict_next_forecasts_from_the_last_window(keras) -> None:
    """predict_next used to raise IndexError on every input (it handed predict() a window that
    predict() turns into zero sequences). It must forecast from the last sequence_length points
    and roll the window forward onto each forecast."""
    p = LSTMPricePredictor(config={"sequence_length": 5})
    p.train(_series(40), _series(40, 1))
    seen: list[np.ndarray] = []
    real_predict = p.model.predict

    def recording_predict(X, verbose=0):
        seen.append(np.array(X))
        return real_predict(X, verbose=verbose)

    p.model.predict = recording_predict
    recent = _series(8, 9)

    out = p.predict_next(recent, steps=2)

    assert out.shape == (2,)
    assert np.all(np.isfinite(out))
    # the fake model answers 0.5 in scaled space; the forecast is that, un-scaled
    expected = float(p.scaler_y.inverse_transform(np.array([[0.5]]))[0, 0])
    assert out == pytest.approx([expected, expected], rel=1e-12)
    # one window per step, each exactly (1, sequence_length, 1)
    assert [w.shape for w in seen] == [(1, 5, 1), (1, 5, 1)]
    first = p.scaler_X.transform(recent[-5:].reshape(-1, 1)).reshape(1, 5, 1)
    np.testing.assert_allclose(seen[0], first)
    rolled = np.append(recent[-4:], out[0])
    np.testing.assert_allclose(seen[1], p.scaler_X.transform(rolled.reshape(-1, 1)).reshape(1, 5, 1))


def test_predict_next_refuses_an_untrained_model(keras) -> None:
    p = LSTMPricePredictor(config={"sequence_length": 5})
    with pytest.raises(ValueError, match="not trained"):
        p.predict_next(_series(8), steps=1)


def test_get_model_summary_uses_print_fn(keras) -> None:
    p = LSTMPricePredictor()
    p.build()
    assert p.get_model_summary() == "fake summary\n"
