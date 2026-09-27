# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Online learning safety and optional torch behavior used by the coverage gate."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from ml import online_learner as learner_mod

pytestmark = pytest.mark.unit


def test_hmac_signature_detects_tampering_and_wrong_key(tmp_path, monkeypatch):
    monkeypatch.setattr(learner_mod, "_MODEL_ROOT", tmp_path)
    model = tmp_path / "learner.pkl"
    model.write_bytes(b"genuine serialized model")
    monkeypatch.setenv("HOPEFX_MODEL_HMAC_KEY", "test-signing-key-A")

    learner_mod._write_model_signature(model)
    learner_mod._verify_model_signature(model)
    assert len(learner_mod._model_sig_path(model).read_text()) == 64

    monkeypatch.setenv("HOPEFX_MODEL_HMAC_KEY", "test-signing-key-B")
    with pytest.raises(RuntimeError, match="integrity"):
        learner_mod._verify_model_signature(model)

    monkeypatch.setenv("HOPEFX_MODEL_HMAC_KEY", "test-signing-key-A")
    model.write_bytes(b"tampered serialized model")
    with pytest.raises(RuntimeError, match="integrity"):
        learner_mod._verify_model_signature(model)


def test_hmac_rejects_missing_signature_and_missing_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(learner_mod, "_MODEL_ROOT", tmp_path)
    model = tmp_path / "learner.pkl"
    model.write_bytes(b"data")
    with pytest.raises(RuntimeError, match="Missing model signature"):
        learner_mod._verify_model_signature(model)
    monkeypatch.delenv("HOPEFX_MODEL_HMAC_KEY", raising=False)
    with pytest.raises(RuntimeError, match="HOPEFX_MODEL_HMAC_KEY"):
        learner_mod._write_model_signature(model)


def test_signature_path_is_also_confined(tmp_path, monkeypatch):
    monkeypatch.setattr(learner_mod, "_MODEL_ROOT", tmp_path)
    with pytest.raises(ValueError, match="outside the permitted directory"):
        learner_mod._model_sig_path(tmp_path.parent / "outside.pkl")


@pytest.fixture
def fake_torch(monkeypatch):
    """Small tensor stand-in for validating control flow without installing torch."""

    class Tensor:
        def __init__(self, value):
            self.value = np.asarray(value, dtype=float)

        def __add__(self, other):
            return Tensor(self.value + _value(other))

        __radd__ = __add__

        def __sub__(self, other):
            return Tensor(self.value - _value(other))

        def __mul__(self, other):
            return Tensor(self.value * _value(other))

        __rmul__ = __mul__

        def __pow__(self, exponent):
            return Tensor(self.value**exponent)

        def __truediv__(self, divisor):
            return Tensor(self.value / divisor)

        def sum(self):
            return Tensor(self.value.sum())

        def clone(self):
            return Tensor(self.value.copy())

        def backward(self):
            pass

        def item(self):
            return float(self.value.item())

    def _value(tensor):
        return tensor.value if isinstance(tensor, Tensor) else tensor

    class Param(Tensor):
        def __init__(self, value, grad):
            super().__init__(value)
            self.data = Tensor(value)
            self.grad = SimpleNamespace(data=Tensor(grad))

    class Network:
        def __init__(self):
            self.weight = Param([2.0], [0.5])
            self.trained = False

        def named_parameters(self):
            return [("weight", self.weight)]

        def parameters(self):
            return [self.weight]

        def eval(self):
            pass

        def train(self):
            self.trained = True

        def zero_grad(self):
            pass

        def __call__(self, X):
            return Tensor([0.75] * len(X.value))

    class Optimizer:
        def __init__(self, *_args, lr, **_kwargs):
            self.param_groups = [{"lr": lr}]
            self.zero_grad = Mock()
            self.step = Mock()

    fake = SimpleNamespace(
        Tensor=Tensor,
        tensor=Tensor,
        FloatTensor=Tensor,
        zeros_like=lambda value: Tensor(np.zeros_like(value.value)),
        nan_to_num=lambda value, nan: Tensor(np.nan_to_num(value.value, nan=nan)),
        optim=SimpleNamespace(
            AdamW=Optimizer,
            lr_scheduler=SimpleNamespace(ReduceLROnPlateau=lambda *_args, **_kwargs: object()),
        ),
        nn=SimpleNamespace(utils=SimpleNamespace(clip_grad_norm_=Mock())),
    )
    monkeypatch.setitem(sys.modules, "torch", fake)
    monkeypatch.setattr(learner_mod, "torch", fake)
    monkeypatch.setattr(
        learner_mod.nn,
        "functional",
        SimpleNamespace(binary_cross_entropy=lambda _pred, _actual: Tensor(0.25)),
        raising=False,
    )
    monkeypatch.setattr(learner_mod, "TensorDataset", lambda X, y: list(zip(X.value, y.value, strict=True)))
    monkeypatch.setattr(
        learner_mod, "DataLoader", lambda values, **_kwargs: [(Tensor([X]), Tensor([y])) for X, y in values]
    )
    return fake, Network


def test_ewc_anchors_weights_and_penalizes_movement(fake_torch):
    fake, Network = fake_torch
    model = Network()
    ewc = learner_mod.EWCRegularizer(model, lambda_ewc=4)
    assert ewc.compute_loss(model).item() == 0.0
    loader = [(fake.Tensor([[1.0]]), fake.Tensor([1.0]))]
    ewc.update_fisher(loader)

    assert ewc.fisher_dict["weight"].item() == pytest.approx(0.25)
    assert ewc.compute_loss(model).item() == 0.0
    model.weight.value[:] += 2.0
    assert ewc.compute_loss(model).item() == pytest.approx(4.0)


def test_online_step_replay_regime_and_diagnostics(fake_torch, monkeypatch):
    fake, Network = fake_torch
    model = Network()
    learner = learner_mod.OnlineLearner(model=model, learning_rate=0.001)
    learner.batch_size = 2
    learner.ewc.update_fisher([(fake.Tensor([[1.0]]), fake.Tensor([1.0]))])

    X = np.array([[1.0], [2.0]])
    y = np.array([1.0, 0.0])
    loss = learner.train_step((X, y), validation_data=(X, y))
    assert loss == pytest.approx(0.25)
    assert model.trained is True
    learner.optimizer.step.assert_called_once()
    assert len(learner.replay_buffer) == 2
    assert learner.ewc.fisher_dict["weight"].item() == pytest.approx(0.25)

    learner.train_step((X, y))
    assert len(learner.replay_buffer) == 4
    learner.adapt_to_regime("volatile", {})
    assert learner.ewc.lambda_ewc == 500
    assert learner.optimizer.param_groups[0]["lr"] == pytest.approx(0.0015)
    learner.adapt_to_regime("ranging", {})
    assert learner.ewc.lambda_ewc == 2000
    assert learner.optimizer.param_groups[0]["lr"] == pytest.approx(0.0012)
    assert learner.get_learning_diagnostics()["buffer_size"] == 4
