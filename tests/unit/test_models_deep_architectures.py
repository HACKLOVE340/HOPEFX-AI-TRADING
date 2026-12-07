"""Behaviour of research/pipeline/models_deep.py: networks, loss, trainer, checkpoint contract.

Every network here is tiny (a few units, 6-step windows) so the file runs in seconds; what is
asserted does not depend on the network being large. Checkpoint loading goes through the real
`torch.save` / `torch.load` with a real verifier function, never a mocked `DeepPredictor.load`.
"""

from __future__ import annotations

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from research.pipeline import models_deep as md
from research.pipeline.models_deep import (
    DeepPredictor,
    _AttentionPool,
    _LabelSmoothBCE,
    make_sequences,
)

N_FEATURES = 3
SEQ_LEN = 6

TINY_KWARGS = {
    "lstm": dict(hidden=4, n_layers=2, dropout=0.1),
    "transformer": dict(d_model=8, n_heads=2, n_layers=1, dropout=0.0),
    "tcn": dict(channels=4, n_levels=2, dropout=0.0),
    "hybrid": dict(tcn_channels=4, tcn_levels=2, lstm_hidden=4, lstm_layers=2, dropout=0.1, attn_heads=2),
}


def _predictor(arch: str = "lstm", **overrides) -> DeepPredictor:
    params = dict(
        architecture=arch,
        n_features=N_FEATURES,
        seq_len=SEQ_LEN,
        device="cpu",
        batch_size=4,
        max_epochs=3,
        patience=2,
        **TINY_KWARGS[arch],
    )
    params.update(overrides)
    return DeepPredictor(**params)


def _data(n: int = 12, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, SEQ_LEN, N_FEATURES)).astype(np.float32)
    y = (np.arange(n) % 2).astype(np.float32)
    return X, y


class _FakeScaler:
    """A StandardScaler stand-in with the attributes the predictor reads; picklable."""

    def __init__(self, columns: int):
        self.mean_ = np.zeros(columns)
        self.scale_ = np.full(columns, 2.0)

    def transform(self, array: np.ndarray) -> np.ndarray:
        return (array - self.mean_) / self.scale_


@pytest.fixture(autouse=True)
def _single_torch_thread():
    """These networks have 4 hidden units: with every core spinning on them an LSTM step took 0.34 s
    on a busy 4-core host (17 s for two tests against 4 s on one thread), which pushed the file past
    the coverage gate's per-module time cap. One thread changes no result, only the wall time."""
    previous = torch.get_num_threads()
    torch.set_num_threads(1)
    yield
    torch.set_num_threads(previous)


@pytest.fixture
def verifier_installed(monkeypatch):
    """A verifier that accepts everything, installed through the public setter and undone after."""
    monkeypatch.setattr(md, "_INTEGRITY_VERIFIER", None)
    md.install_integrity_verifier(lambda path: True)
    yield
    # monkeypatch restores the module attribute


# ── make_sequences ───────────────────────────────────────────────────────────


def test_make_sequences_windows_and_labels_are_aligned():
    X = np.arange(20, dtype=np.float64).reshape(10, 2)
    y = np.arange(10)
    X_seq, y_seq = make_sequences(X, y, seq_len=4)

    assert X_seq.shape == (6, 4, 2)
    assert X_seq.dtype == np.float32 and y_seq.dtype == np.float32
    # window i is rows i..i+3 and its label is the row AFTER the window (row i+4)
    np.testing.assert_array_equal(X_seq[0], X[0:4])
    np.testing.assert_array_equal(X_seq[5], X[5:9])
    np.testing.assert_array_equal(y_seq, [4, 5, 6, 7, 8, 9])


# ── attention pooling ────────────────────────────────────────────────────────


def test_attention_pool_single_head_is_a_convex_combination_of_steps():
    pool = _AttentionPool(hidden=5)
    x = torch.randn(2, 7, 5)
    out = pool(x)
    assert out.shape == (2, 5)
    # softmax weights sum to 1, so each output coordinate lies within the min/max over time
    assert torch.all(out <= x.max(dim=1).values + 1e-6)
    assert torch.all(out >= x.min(dim=1).values - 1e-6)


def test_attention_pool_multi_head_projects_back_to_hidden_width():
    pool = _AttentionPool(hidden=5, n_heads=3)
    assert isinstance(pool.out_proj, torch.nn.Linear)
    assert pool(torch.randn(2, 7, 5)).shape == (2, 5)


# ── every architecture ───────────────────────────────────────────────────────


@pytest.mark.parametrize("arch", ["lstm", "transformer", "tcn", "hybrid"])
def test_each_architecture_outputs_one_probability_per_row(arch):
    X, _ = _data(5)
    model = _predictor(arch)
    proba = model.predict(X)
    assert proba.shape == (5,)
    assert np.all((proba >= 0.0) & (proba <= 1.0))
    # predict_proba is the same function
    np.testing.assert_array_equal(model.predict_proba(X), proba)
    assert model.parameter_count() > 0


def test_unknown_architecture_is_refused_before_touching_torch():
    with pytest.raises(ValueError, match="Unknown architecture 'gru'"):
        DeepPredictor(architecture="gru")


def test_build_model_refuses_an_architecture_changed_after_construction():
    model = _predictor("lstm")
    model.architecture = "gru"
    with pytest.raises(ValueError, match="Unknown architecture 'gru'"):
        model._build_model(N_FEATURES, SEQ_LEN)


def test_tcn_block_without_padding_is_a_plain_residual_block():
    block = md._TCNBlock(channels=3, kernel=1, dilation=1, dropout=0.0)
    x = torch.randn(2, 3, 5)
    out = block(x)
    assert out.shape == x.shape
    assert torch.all(out >= 0)  # final ReLU


def test_a_dilated_tcn_block_is_causal():
    """Changing a LATER time step must not change an EARLIER output."""
    block = md._TCNBlock(channels=2, kernel=3, dilation=2, dropout=0.0).eval()
    x = torch.randn(1, 2, 10)
    changed = x.clone()
    changed[..., 8:] += 5.0
    base, perturbed = block(x), block(changed)
    torch.testing.assert_close(base[..., :8], perturbed[..., :8])
    assert not torch.allclose(base[..., 8:], perturbed[..., 8:])


# ── loss ─────────────────────────────────────────────────────────────────────


def test_label_smooth_bce_matches_the_closed_form():
    loss = _LabelSmoothBCE(smoothing=0.2)
    pred = torch.tensor([0.9, 0.2])
    target = torch.tensor([1.0, 0.0])
    smooth = torch.tensor([0.9, 0.1])  # t*(1-s) + 0.5*s
    expected = -(smooth * torch.log(pred) + (1 - smooth) * torch.log(1 - pred)).mean()
    assert loss(pred, target).item() == pytest.approx(expected.item(), rel=1e-6)


def test_label_smooth_bce_pos_weight_scales_only_positive_rows():
    pred = torch.tensor([0.7, 0.3])
    target = torch.tensor([1.0, 0.0])
    plain = _LabelSmoothBCE(smoothing=0.0)(pred, target).item()
    weighted = _LabelSmoothBCE(smoothing=0.0, pos_weight=3.0)(pred, target).item()
    pos_term = -np.log(0.7)
    neg_term = -np.log(1 - 0.3)
    assert plain == pytest.approx((pos_term + neg_term) / 2, rel=1e-5)
    assert weighted == pytest.approx((3.0 * pos_term + neg_term) / 2, rel=1e-5)


def test_label_smooth_bce_clamps_saturated_predictions_to_a_finite_loss():
    value = _LabelSmoothBCE(smoothing=0.0)(torch.tensor([0.0, 1.0]), torch.tensor([1.0, 0.0]))
    assert torch.isfinite(value)


# ── training ─────────────────────────────────────────────────────────────────


def test_fit_with_validation_records_history_and_keeps_weights_finite():
    X, y = _data(12)
    Xv, yv = _data(6, seed=1)
    # batch_size 6 puts the whole validation set in one batch, so the recorded val loss is the
    # plain mean over rows and can be reproduced exactly below.
    model = _predictor("lstm", max_epochs=3, patience=5, batch_size=6)
    history = model.fit(X, y, Xv, yv)

    assert len(history["train_loss"]) == 3
    assert len(history["val_loss"]) == 3
    assert len(history["lr"]) == 3
    assert all(np.isfinite(history["train_loss"]))
    # the restored weights are the best-validation weights: re-scoring reproduces the best val loss
    model.model.eval()
    with torch.no_grad():
        rescored = model.criterion(model.model(torch.tensor(Xv)), torch.tensor(yv)).item()
    assert rescored == pytest.approx(min(history["val_loss"]), rel=1e-4)


def test_fit_stops_early_when_validation_never_improves():
    X, y = _data(12)
    Xv, yv = _data(6, seed=1)
    model = _predictor("lstm", max_epochs=50, patience=1, lr=0.0)  # lr 0: nothing can improve
    history = model.fit(X, y, Xv, yv)
    # epoch 0 sets the best; epoch 1 fails to beat it and reaches patience=1
    assert len(history["val_loss"]) == 2


def test_fit_without_validation_trains_every_epoch():
    X, y = _data(8)
    model = _predictor("tcn", max_epochs=2)
    history = model.fit(X, y)
    assert len(history["train_loss"]) == 2
    assert history["val_loss"] == []


def test_fit_derives_a_clipped_positive_weight_from_the_class_balance():
    X = np.zeros((10, SEQ_LEN, N_FEATURES), dtype=np.float32)
    y = np.array([1] + [0] * 9, dtype=np.float32)  # 9:1 -> 9.0, clipped to 5.0
    model = _predictor("lstm", max_epochs=1)
    model.fit(X, y)
    assert model.criterion.pos_weight == 5.0

    y_rare_negative = np.array([0] + [1] * 9, dtype=np.float32)  # 1:9 -> 0.11, clipped up to 0.5
    other = _predictor("lstm", max_epochs=1)
    other.fit(X, y_rare_negative)
    assert other.criterion.pos_weight == 0.5


def test_fit_leaves_the_loss_alone_when_class_weighting_cannot_apply():
    X = np.zeros((6, SEQ_LEN, N_FEATURES), dtype=np.float32)
    single_class = np.ones(6, dtype=np.float32)
    model = _predictor("lstm", max_epochs=1)
    model.fit(X, single_class)  # no negatives: weight undefined, default loss kept
    assert model.criterion.pos_weight is None

    explicit = _predictor("lstm", max_epochs=1, pos_weight=2.0)
    explicit.fit(X, np.array([1, 0] * 3, dtype=np.float32))
    assert explicit.criterion.pos_weight == 2.0  # an explicit weight is never overwritten

    opted_out = _predictor("lstm", max_epochs=1)
    opted_out.fit(X, np.array([1, 0] * 3, dtype=np.float32), class_weight=False)
    assert opted_out.criterion.pos_weight is None


def test_regression_task_uses_mse_and_trains():
    X, _ = _data(8)
    y = np.linspace(-1, 1, 8).astype(np.float32)
    model = _predictor("lstm", task="regression", max_epochs=1)
    history = model.fit(X, y)
    assert isinstance(model.criterion, torch.nn.MSELoss)
    assert len(history["train_loss"]) == 1


def test_init_torch_is_idempotent_and_picks_the_requested_device():
    model = _predictor("lstm")
    model._init_torch()
    first = model.model
    model._init_torch()
    assert model.model is first
    assert model.device.type == "cpu"
    assert model.use_amp is False  # mixed precision is requested but only honoured on CUDA


def test_auto_device_resolves_to_cpu_without_cuda(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    model = _predictor("lstm", device="auto")
    model._init_torch()
    assert model.device.type == "cpu"


def test_predict_covers_every_row_across_batches():
    X, _ = _data(10)
    model = _predictor("lstm", batch_size=3)  # 4 batches: 3+3+3+1
    proba = model.predict(X)
    assert proba.shape == (10,)
    # batching must not change the answer
    single = _predictor("lstm", batch_size=64)
    single.model = None
    single._init_torch()
    single.model.load_state_dict(model.model.state_dict())
    np.testing.assert_allclose(single.predict(X), proba, rtol=1e-5, atol=1e-6)


# ── evaluate ─────────────────────────────────────────────────────────────────


def test_evaluate_reports_accuracy_f1_and_auc_against_known_probabilities(monkeypatch):
    model = _predictor("lstm")
    monkeypatch.setattr(model, "predict", lambda X: np.array([0.9, 0.8, 0.2, 0.4]))
    result = model.evaluate(np.zeros((4, SEQ_LEN, N_FEATURES)), np.array([1, 0, 0, 0]))
    assert result["n_samples"] == 4
    assert result["accuracy"] == pytest.approx(0.75)  # preds [1,1,0,0] vs [1,0,0,0]
    assert result["f1"] == pytest.approx(2 * 0.5 * 1.0 / 1.5)  # precision 0.5, recall 1.0
    assert result["auc"] == pytest.approx(1.0)  # the one positive outranks every negative


def test_evaluate_falls_back_to_chance_auc_when_the_metric_cannot_be_computed(monkeypatch):
    """Older scikit-learn raises on a one-class y; the fallback must report chance, not crash.

    The installed scikit-learn returns NaN there instead of raising (see the report), so the raise
    is simulated on the dependency, `roc_auc_score`, never on `evaluate` itself.
    """
    import sklearn.metrics

    def _raises(*_a, **_k):
        raise ValueError("Only one class present in y_true")

    monkeypatch.setattr(sklearn.metrics, "roc_auc_score", _raises)
    model = _predictor("lstm")
    monkeypatch.setattr(model, "predict", lambda X: np.array([0.9, 0.8]))
    result = model.evaluate(np.zeros((2, SEQ_LEN, N_FEATURES)), np.array([1, 1]))
    assert result["auc"] == 0.5
    assert result["accuracy"] == 1.0


def test_evaluate_threshold_moves_the_decision_boundary(monkeypatch):
    model = _predictor("lstm")
    monkeypatch.setattr(model, "predict", lambda X: np.array([0.6, 0.6]))
    X = np.zeros((2, SEQ_LEN, N_FEATURES))
    y = np.array([1, 0])
    assert model.evaluate(X, y, threshold=0.5)["accuracy"] == 0.5  # both predicted 1
    assert model.evaluate(X, y, threshold=0.7)["accuracy"] == 0.5  # both predicted 0
    assert model.evaluate(X, y, threshold=0.5)["f1"] > model.evaluate(X, y, threshold=0.7)["f1"]


# ── preprocessing contract ───────────────────────────────────────────────────


def test_transform_applies_the_checkpoint_scaler_and_returns_float32():
    model = _predictor("lstm")
    model.scaler = _FakeScaler(N_FEATURES)
    out = model.transform([[2.0, 4.0, 6.0], [0.0, 0.0, 0.0]])
    assert out.dtype == np.float32
    np.testing.assert_allclose(out, [[1.0, 2.0, 3.0], [0.0, 0.0, 0.0]])


def test_transform_refuses_when_the_checkpoint_has_no_scaler():
    model = _predictor("lstm")
    with pytest.raises(RuntimeError, match="records no preprocessing scaler"):
        model.transform(np.zeros((1, N_FEATURES)))


@pytest.mark.parametrize("shape", [(2, N_FEATURES + 1), (N_FEATURES,), (1, 2, N_FEATURES)])
def test_transform_refuses_a_wrong_shape(shape):
    model = _predictor("lstm")
    model.scaler = _FakeScaler(N_FEATURES)
    with pytest.raises(ValueError, match="expected a 2-D array"):
        model.transform(np.zeros(shape))


# ── save / load ──────────────────────────────────────────────────────────────


def test_save_load_round_trip_preserves_weights_scaler_and_predictions(tmp_path, verifier_installed):
    X, y = _data(8)
    # `load` rebuilds the network from architecture/n_features/seq_len only, so a round trip is
    # only faithful for default-sized networks (see the test below that pins the limitation).
    model = DeepPredictor(
        architecture="hybrid", n_features=N_FEATURES, seq_len=SEQ_LEN, device="cpu", batch_size=4, max_epochs=1
    )
    model.scaler = _FakeScaler(N_FEATURES)
    model.feature_names = ["a", "b", "c"]
    model.fit(X, y)
    path = tmp_path / "nested" / "m.pt"  # save creates the parent directory
    model.save(path)

    restored = DeepPredictor.load(path)
    assert restored.architecture == "hybrid"
    assert (restored.n_features, restored.seq_len, restored.task) == (N_FEATURES, SEQ_LEN, "binary")
    assert restored.checkpoint_format == 2
    assert restored.feature_names == ["a", "b", "c"]
    assert restored.scaler is not None
    np.testing.assert_allclose(restored.predict(X), model.predict(X), rtol=1e-5, atol=1e-6)


def test_load_cannot_restore_a_network_built_with_non_default_sizes(tmp_path, verifier_installed):
    """Pinned limitation: `save` does not store the width/depth kwargs, so `load` rebuilds defaults.

    A checkpoint from a non-default network therefore fails loudly with a shape mismatch instead of
    being served wrongly. Production trainers use the defaults, which is why this has not bitten.
    """
    model = _predictor("lstm")  # hidden=4, not the default 128
    path = tmp_path / "small.pt"
    model.save(path)
    with pytest.raises(RuntimeError, match="size mismatch"):
        DeepPredictor.load(path)


def test_load_refuses_a_missing_file(tmp_path, verifier_installed):
    with pytest.raises(FileNotFoundError, match="model not found"):
        DeepPredictor.load(tmp_path / "absent.pt")


def test_load_refuses_when_no_verifier_is_installed(tmp_path, monkeypatch):
    model = _predictor("lstm")
    path = tmp_path / "m.pt"
    model.save(path)
    monkeypatch.setattr(md, "_INTEGRITY_VERIFIER", None)
    with pytest.raises(RuntimeError, match="no artifact integrity verifier is installed"):
        DeepPredictor.load(path)


def test_load_refuses_bytes_the_verifier_rejects_and_never_deserialises_them(tmp_path, monkeypatch):
    path = tmp_path / "m.pt"
    path.write_bytes(b"not a checkpoint")  # torch.load would fail on this; the verifier must stop it first
    monkeypatch.setattr(md, "_INTEGRITY_VERIFIER", lambda p: False)
    with pytest.raises(RuntimeError, match="failed the integrity check"):
        DeepPredictor.load(path)


def test_load_refuses_when_the_verifier_itself_fails(tmp_path, monkeypatch):
    path = tmp_path / "m.pt"
    path.write_bytes(b"x")

    def broken(_p):
        raise OSError("manifest unreadable")

    monkeypatch.setattr(md, "_INTEGRITY_VERIFIER", broken)
    with pytest.raises(RuntimeError, match="baseline could not be consulted.*manifest unreadable"):
        DeepPredictor.load(path)


def _write_checkpoint(path, model: DeepPredictor, **overrides):
    """A checkpoint written with the same keys `save` writes, then edited for the case under test."""
    model._init_torch()
    payload = {
        "state_dict": model.model.state_dict(),
        "architecture": model.architecture,
        "n_features": model.n_features,
        "seq_len": model.seq_len,
        "task": model.task,
        "label_smoothing": model.label_smoothing,
        "pos_weight": model.pos_weight,
        "checkpoint_format": 2,
        "scaler": _FakeScaler(model.n_features),
        "feature_names": None,
    }
    payload.update(overrides)
    torch.save(payload, path)


def test_load_refuses_a_format_one_checkpoint_unless_the_caller_opts_out(tmp_path, verifier_installed):
    model = _predictor("lstm")
    path = tmp_path / "old.pt"
    # Models trained before format 2 have no architecture kwargs saved either; default-built nets
    # must match, so build the checkpoint from a default-sized predictor.
    default = DeepPredictor(architecture="lstm", n_features=N_FEATURES, seq_len=SEQ_LEN, device="cpu")
    _write_checkpoint(path, default, checkpoint_format=1, scaler=None)
    del model

    with pytest.raises(RuntimeError, match="checkpoint format 1.*no preprocessing scaler"):
        DeepPredictor.load(path)

    inspected = DeepPredictor.load(path, strict_scaler=False)
    assert inspected.checkpoint_format == 1
    assert inspected.scaler is None  # the absence is visible, not assumed


def test_load_refuses_a_scaler_that_does_not_match_the_network_width(tmp_path, verifier_installed):
    default = DeepPredictor(architecture="lstm", n_features=N_FEATURES, seq_len=SEQ_LEN, device="cpu")
    path = tmp_path / "mismatch.pt"
    _write_checkpoint(path, default, scaler=_FakeScaler(N_FEATURES + 2), feature_names=["a", "b", "c"])
    with pytest.raises(RuntimeError, match="scaler covers 5 features but the network expects 3"):
        DeepPredictor.load(path)


def test_install_integrity_verifier_is_what_load_consults(monkeypatch):
    monkeypatch.setattr(md, "_INTEGRITY_VERIFIER", None)
    assert md._integrity_verifier() is None

    def verifier(_path):
        return True

    md.install_integrity_verifier(verifier)
    assert md._integrity_verifier() is verifier
