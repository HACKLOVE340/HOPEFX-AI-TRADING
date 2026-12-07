"""ml/train_lstm_signal.py with every heavy collaborator faked.

The feature builder, the serving-width probe, the checksum recorder and the
DeepPredictor are replaced, and MODEL_DIR/MODEL_PATH/META_PATH are redirected to
tmp_path, so nothing under ml/saved_models/ is written and no torch model trains.
"""

from __future__ import annotations

import json
import re
import sys
import types

import numpy as np
import pandas as pd
import pytest

from ml import train_lstm_signal as tls

pytestmark = pytest.mark.unit

N_FEATURES = 5
SEQ = 10


class FakePredictor:
    """Deterministic stand-in for research.pipeline.models_deep.DeepPredictor."""

    corrupt_reload = False
    corrupt_transform = False
    last: FakePredictor | None = None

    def __init__(self, **kw):
        self.kw = kw
        self.scaler = None
        self.feature_names = None
        self.checkpoint_format = 2
        self._reloaded = False
        if kw:  # the trainer's instance; load() builds with no kwargs
            FakePredictor.last = self

    def fit(self, X, y, X_val=None, y_val=None):
        self.fit_shapes = (X.shape, X_val.shape)
        return {"train_loss": [0.7, 0.6, 0.5]}

    def predict_proba(self, X):
        base = 1.0 / (1.0 + np.exp(-np.asarray(X).mean(axis=(1, 2))))
        if self._reloaded and FakePredictor.corrupt_reload:
            return base * 0.5
        return base

    def save(self, path):
        from pathlib import Path

        Path(path).write_bytes(b"fake-checkpoint")

    @classmethod
    def load(cls, path):
        inst = cls()
        inst._reloaded = True
        inst.scaler = FakePredictor.last_scaler
        return inst

    def transform(self, raw):
        out = self.scaler.transform(raw)
        return out + 1.0 if FakePredictor.corrupt_transform else out


def _frame(n: int, *, datetime_index: bool = True) -> pd.DataFrame:
    idx = pd.bdate_range("2018-01-01", periods=n) if datetime_index else pd.RangeIndex(n)
    close = 1900 + np.cumsum(np.random.default_rng(0).normal(0, 1, n))
    return pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1.0}, index=idx)


def _features(ohlcv: pd.DataFrame, y_mode: str = "alternating"):
    rng = np.random.default_rng(1)
    X = pd.DataFrame(
        rng.normal(size=(len(ohlcv), N_FEATURES)), index=ohlcv.index, columns=[f"f{i}" for i in range(N_FEATURES)]
    )
    if y_mode == "alternating":
        y = pd.Series(np.arange(len(X)) % 2, index=X.index, dtype=float)
    elif y_mode == "single":
        y = pd.Series(1.0, index=X.index)
    elif y_mode == "oos_all_ones":
        y = pd.Series(np.arange(len(X)) % 2, index=X.index, dtype=float)
        y.iloc[-300:] = 1.0
    else:  # pragma: no cover
        raise AssertionError(y_mode)
    y.iloc[:3] = np.nan  # unlabelled head must be dropped
    return X, y


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Wire the fakes; returns a dict the test may tweak before calling train()."""
    state = {"frame": _frame(900), "y_mode": "alternating", "width": N_FEATURES}
    FakePredictor.corrupt_reload = False
    FakePredictor.corrupt_transform = False
    FakePredictor.last = None

    monkeypatch.setattr(tls, "MODEL_DIR", tmp_path / "models")
    monkeypatch.setattr(tls, "MODEL_PATH", tmp_path / "models" / "lstm_signal.pt")
    monkeypatch.setattr(tls, "META_PATH", tmp_path / "models" / "lstm_signal_meta.json")
    monkeypatch.setattr(tls, "load_daily_bars", lambda csv_path: state["frame"])

    import ml
    import ml.advanced_features as af
    import ml.lstm_signal_layer as layer

    monkeypatch.setattr(af, "build_advanced_features", lambda ohlcv, **kw: _features(ohlcv, state["y_mode"]))
    monkeypatch.setattr(layer, "_serving_feature_width", lambda ohlcv, macro, seq_len: state["width"])
    recorded: list = []
    monkeypatch.setattr(ml, "_record_checksums", lambda d: recorded.append(d))
    state["recorded"] = recorded

    fake_mod = types.ModuleType("research.pipeline.models_deep")
    fake_mod.DeepPredictor = FakePredictor
    monkeypatch.setitem(sys.modules, "research.pipeline.models_deep", fake_mod)

    # Remember the scaler the trainer attaches so load() can hand it back.
    orig_save = FakePredictor.save

    def save(self, path):
        FakePredictor.last_scaler = self.scaler
        orig_save(self, path)

    monkeypatch.setattr(FakePredictor, "save", save)
    return state


def _train(**kw):
    kw.setdefault("oos_years", 1.0)
    kw.setdefault("seq_len", SEQ)
    kw.setdefault("epochs", 3)
    return tls.train(**kw)


def test_happy_path_writes_checkpoint_and_drift_reference(env, tmp_path) -> None:
    out = _train()
    assert out["model"] == "lstm_signal" and out["epochs_run"] == 3
    assert tls.MODEL_PATH.read_bytes() == b"fake-checkpoint"
    assert env["recorded"] == [tls.MODEL_PATH.parent]

    meta = json.loads(tls.META_PATH.read_text())
    assert meta["model_file"] == "lstm_signal.pt"
    assert meta["scaled"] is True and meta["feature_count"] == N_FEATURES == meta["n_features"]
    assert meta["feature_names"] == [f"f{i}" for i in range(N_FEATURES)]
    assert meta["reference_kind"] == "held_out_oos"
    assert meta["n_reference"] == len(meta["oos_probabilities"]) == meta["oos_size"]
    assert meta["oos_period"].count("→") == 1 and "-" in meta["oos_period"]
    assert len(meta["model_sha256"]) == 64
    assert out["oos_size"] == meta["oos_size"] and 0.0 <= meta["oos_accuracy"] <= 1.0
    # the trainer hands the predictor the scaler it fit on the training slice only
    assert FakePredictor.last.scaler is not None
    assert FakePredictor.last.kw["architecture"] == "lstm" and FakePredictor.last.kw["n_features"] == N_FEATURES


def test_architecture_and_epochs_reach_the_predictor(env) -> None:
    _train(architecture="tcn", epochs=7)
    assert FakePredictor.last.kw["architecture"] == "tcn"
    assert FakePredictor.last.kw["max_epochs"] == 7


def test_too_few_bars_is_refused(env) -> None:
    env["frame"] = _frame(SEQ * 4 - 1)
    with pytest.raises(ValueError, match="need at least"):
        _train()


def test_serving_layer_that_cannot_build_a_sequence_aborts_training(env) -> None:
    env["width"] = None
    with pytest.raises(RuntimeError, match="could not produce a sequence"):
        _train()
    assert not tls.MODEL_PATH.exists()


def test_feature_width_mismatch_names_both_widths(env) -> None:
    env["width"] = N_FEATURES + 3
    with pytest.raises(RuntimeError, match=rf"{N_FEATURES} columns .* {N_FEATURES + 3}"):
        _train()
    assert not tls.MODEL_PATH.exists()


def test_single_class_target_is_refused(env) -> None:
    env["y_mode"] = "single"
    with pytest.raises(ValueError, match="single class"):
        _train()


def test_too_few_sequences_is_refused(env) -> None:
    env["frame"] = _frame(SEQ * 5)
    with pytest.raises(ValueError, match="not enough sequences"):
        _train(oos_years=3.0)


def test_oversized_oos_window_is_shortened_with_a_warning(env, caplog) -> None:
    env["frame"] = _frame(700)
    with caplog.at_level("WARNING", logger=tls.logger.name):
        _train(oos_years=10.0)
    assert re.search(r"OOS window shortened to \d+ bars", caplog.text)


def test_parity_failure_deletes_the_checkpoint(env) -> None:
    FakePredictor.corrupt_reload = True
    with pytest.raises(RuntimeError, match="parity FAILED"):
        _train()
    assert not tls.MODEL_PATH.exists()
    assert not tls.META_PATH.exists()


def test_preprocessing_mismatch_deletes_the_checkpoint(env) -> None:
    FakePredictor.corrupt_transform = True
    with pytest.raises(RuntimeError, match="preprocessing does not reproduce"):
        _train()
    assert not tls.MODEL_PATH.exists()


def test_non_datetime_index_still_reports_an_oos_period(env) -> None:
    env["frame"] = _frame(900, datetime_index=False)  # exercises the non-datetime oos_period branch
    out = _train()
    meta = json.loads(tls.META_PATH.read_text())
    assert out["oos_size"] == meta["oos_size"]
    assert re.fullmatch(r"\d+ → \d+", meta["oos_period"])


def test_build_sequences_aligns_labels_to_the_last_row_of_each_window() -> None:
    feats = np.arange(12, dtype=float).reshape(6, 2)
    labels = np.array([0, 1, 2, 3, 4, 5], dtype=float)
    X, y = tls.build_sequences(feats, labels, seq_len=3)
    assert X.shape == (4, 3, 2) and X.dtype == np.float32
    assert list(y) == [2, 3, 4, 5]
    assert X[0].tolist() == [[0, 1], [2, 3], [4, 5]]
    assert X[-1][-1].tolist() == [10, 11]


def test_build_sequences_too_short_returns_empty() -> None:
    X, y = tls.build_sequences(np.zeros((3, 4)), np.zeros(3), seq_len=3)
    assert X.shape == (0, 3, 4) and y.shape == (0,)


def test_load_daily_bars_uses_the_csv_loader_when_given_a_path(monkeypatch) -> None:
    fake = types.ModuleType("ml.train_with_macro")
    fake.load_gold_ohlcv_from_csv = lambda p: ("csv", p)
    fake.fetch_gold_ohlcv = lambda sym, yrs: ("net", sym, yrs)
    monkeypatch.setitem(sys.modules, "ml.train_with_macro", fake)
    assert tls.load_daily_bars("x.csv") == ("csv", "x.csv")
    assert tls.load_daily_bars(None) == ("net", "GC=F", 50)


def test_main_parses_arguments_and_prints_the_result(monkeypatch, capsys) -> None:
    seen = {}

    def fake_train(**kw):
        seen.update(kw)
        return {"model": "lstm_signal", "oos_accuracy": 0.5}

    monkeypatch.setattr(tls, "train", fake_train)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "train_lstm_signal",
            "--csv",
            "a.csv",
            "--oos-years",
            "2",
            "--seq-len",
            "20",
            "--epochs",
            "4",
            "--architecture",
            "tcn",
            "--verbose",
        ],
    )
    tls.main()
    assert seen == {"csv_path": "a.csv", "oos_years": 2.0, "seq_len": 20, "epochs": 4, "architecture": "tcn"}
    assert json.loads(capsys.readouterr().out)["model"] == "lstm_signal"
