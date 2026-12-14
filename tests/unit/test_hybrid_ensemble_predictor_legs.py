"""HybridEnsemblePredictor (ml/advanced_predictor.py): component probing, legs and blending.

Every leg is faked: no xgboost model, torch network or RL agent is loaded, and the
meta-blender pickle is written to tmp_path. What is asserted is the decision logic —
which legs may score, how weights are redistributed, and when a result is refused.
"""

from __future__ import annotations

import pickle
import sys
import threading
import types
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import ml.advanced_predictor as ap
from ml.advanced_predictor import HybridEnsemblePredictor

pytestmark = pytest.mark.unit


def _bare(*, xgb=True, lstm=True, rl=True, **kw) -> HybridEnsemblePredictor:
    """An instance built without probing the environment or reading hybrid_meta.pkl."""
    h = HybridEnsemblePredictor.__new__(HybridEnsemblePredictor)
    h._xgb_weight, h._lstm_weight, h._rl_weight = kw.get("w", (0.5, 0.3, 0.2))
    h._seq_len = kw.get("seq_len", 4)
    h._meta_blend = kw.get("meta_blend", True)
    h._has_xgb, h._has_lstm, h._has_rl = xgb, lstm, rl
    h._meta = None
    h._meta_scaler = None
    h._meta_trained = False
    h._lock = threading.Lock()
    h._predict_count = 0
    return h


# ---- construction / probing -------------------------------------------------


def test_constructor_probes_components_and_loads_meta(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(HybridEnsemblePredictor, "_check_components", lambda self: calls.append("check"))
    monkeypatch.setattr(HybridEnsemblePredictor, "_load_meta", lambda self: calls.append("meta"))
    h = HybridEnsemblePredictor(xgb_weight=0.4, lstm_weight=0.4, rl_weight=0.2, seq_len=7, meta_blend=False)
    assert calls == ["check", "meta"]
    assert (h._xgb_weight, h._lstm_weight, h._rl_weight, h._seq_len, h._meta_blend) == (0.4, 0.4, 0.2, 7, False)
    assert h.component_status["predict_count"] == 0


def test_check_components_marks_missing_packages_unavailable(monkeypatch) -> None:
    for name in ("xgboost", "torch", "stable_baselines3"):
        monkeypatch.setitem(sys.modules, name, None)  # import raises ImportError
    h = _bare()
    h._check_components()
    assert (h._has_xgb, h._has_lstm, h._has_rl) == (False, False, False)
    assert h._effective_weights() == (1.0, 0.0, 0.0)  # nothing available: fall back to the xgb slot


def test_check_components_marks_present_packages_available(monkeypatch) -> None:
    for name in ("xgboost", "torch", "stable_baselines3"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    h = _bare(xgb=False, lstm=False, rl=False)
    h._check_components()
    assert (h._has_xgb, h._has_lstm, h._has_rl) == (True, True, True)


def test_effective_weights_redistribute_over_available_legs() -> None:
    w = _bare(rl=False)._effective_weights()
    assert w == pytest.approx((0.5 / 0.8, 0.3 / 0.8, 0.0))
    assert sum(w) == pytest.approx(1.0)


# ---- hybrid_meta.pkl --------------------------------------------------------


@pytest.fixture
def meta_dir(tmp_path, monkeypatch):
    """Point _load_meta at tmp_path/saved_models via the module's __file__."""
    (tmp_path / "saved_models").mkdir()
    monkeypatch.setattr(ap, "__file__", str(tmp_path / "advanced_predictor.py"))
    return tmp_path / "saved_models"


def test_load_meta_without_a_file_leaves_blender_untrained(meta_dir) -> None:
    h = _bare()
    h._load_meta()
    assert h._meta is None and h._meta_trained is False


def test_load_meta_reads_blender_and_scaler(meta_dir) -> None:
    (meta_dir / "hybrid_meta.pkl").write_bytes(pickle.dumps({"meta": {"m": 1}, "scaler": {"s": 2}}))
    h = _bare()
    h._load_meta()
    assert h._meta == {"m": 1} and h._meta_scaler == {"s": 2} and h._meta_trained is True


def test_load_meta_with_no_blender_inside_stays_untrained(meta_dir) -> None:
    (meta_dir / "hybrid_meta.pkl").write_bytes(pickle.dumps({"scaler": 1}))
    h = _bare()
    h._load_meta()
    assert h._meta_trained is False and h._meta is None


def test_load_meta_survives_a_corrupt_file(meta_dir, caplog) -> None:
    (meta_dir / "hybrid_meta.pkl").write_bytes(b"not a pickle")
    h = _bare()
    with caplog.at_level("WARNING", logger=ap.logger.name):
        h._load_meta()
    assert h._meta_trained is False
    assert "failed to load meta-blender" in caplog.text


# ---- XGB leg ---------------------------------------------------------------


class _FakeModel:
    def __init__(self, proba):
        self._proba = np.asarray(proba, dtype=float)
        self.seen: pd.DataFrame | None = None

    def predict_proba(self, X):
        self.seen = X
        return self._proba


class _FakePred:
    def __init__(self, model=None, names=("a", "b", "c"), stale=False):
        self._model = model
        self._feature_names = list(names) if names is not None else None
        self._stale = stale
        self._lock = threading.Lock()
        self.loads = 0
        self.predict_result = {"abstain": False, "base_probability": 0.7}

    def _is_stale(self):
        return self._stale

    def _load(self):
        self.loads += 1

    def _align_features(self, df):
        return df

    def predict(self, df):
        if isinstance(self.predict_result, Exception):
            raise self.predict_result
        return self.predict_result


@pytest.fixture
def pred(monkeypatch):
    p = _FakePred(model=_FakeModel([[0.3, 0.7]]))
    monkeypatch.setattr(ap, "get_predictor", lambda symbol=None: p)
    import ml.feature_set as fs

    monkeypatch.setattr(fs, "assert_feature_set_compatible", lambda model, expected=None: None)
    return p


def _ohlcv() -> pd.DataFrame:
    return pd.DataFrame({"open": [1.0], "high": [2.0], "low": [0.5], "close": [1.5]})


def test_xgb_leg_uses_the_gated_scorer_for_an_ohlcv_frame(pred) -> None:
    assert _bare()._xgb_predict(_ohlcv()) == pytest.approx(0.7)


def test_xgb_leg_abstains_when_the_gated_scorer_abstains(pred) -> None:
    pred.predict_result = {"abstain": True, "base_probability": 0.9}
    assert _bare()._xgb_predict(_ohlcv()) is None
    pred.predict_result = {}  # missing flag counts as abstain
    assert _bare()._xgb_predict(_ohlcv()) is None


def test_xgb_leg_swallows_scorer_failures(pred) -> None:
    pred.predict_result = RuntimeError("boom")
    assert _bare()._xgb_predict(_ohlcv()) is None


def test_xgb_leg_scores_a_prebuilt_feature_row(pred) -> None:
    out = _bare()._xgb_predict([1.0, 2.0, 3.0])
    assert out == pytest.approx(0.7)
    assert list(pred._model.seen.columns) == ["a", "b", "c"]
    assert pred._model.seen.shape == (1, 3)


def test_xgb_leg_takes_the_only_column_of_a_single_class_output(pred) -> None:
    pred._model = _FakeModel([[0.4]])
    assert _bare()._xgb_predict(np.array([1.0, 2.0, 3.0])) == pytest.approx(0.4)


def test_xgb_leg_refuses_non_finite_inputs_instead_of_scoring_zeros(pred) -> None:
    # Until 2026-12-13 inf and NaN became 0.0 and the row was scored.
    assert _bare()._xgb_predict([np.inf, np.nan, 1.0]) is None
    assert getattr(pred._model, "seen", None) is None


def test_xgb_leg_refuses_a_stale_model(pred) -> None:
    pred._stale = True
    assert _bare()._xgb_predict([1.0, 2.0, 3.0]) is None


def test_xgb_leg_loads_a_missing_model_once_and_refuses_if_still_absent(pred) -> None:
    pred._model = None
    assert _bare()._xgb_predict([1.0, 2.0, 3.0]) is None
    assert pred.loads == 1


def test_xgb_leg_refuses_a_feature_width_mismatch(pred, caplog) -> None:
    with caplog.at_level("WARNING", logger=ap.logger.name):
        assert _bare()._xgb_predict([1.0, 2.0]) is None
    assert "XGB leg given 2 features, model expects 3" in caplog.text


def test_xgb_leg_invents_names_when_the_model_has_none(pred) -> None:
    pred._feature_names = None
    pred._model = _FakeModel([[0.2, 0.8]])
    assert _bare()._xgb_predict([1.0, 2.0]) == pytest.approx(0.8)


def test_xgb_leg_honours_the_feature_set_refusal(pred, monkeypatch) -> None:
    import ml.feature_set as fs

    def refuse(model, expected=None):
        raise ValueError("feature set mismatch")

    monkeypatch.setattr(fs, "assert_feature_set_compatible", refuse)
    assert _bare()._xgb_predict([1.0, 2.0, 3.0]) is None


# ---- LSTM leg ---------------------------------------------------------------


@pytest.fixture
def deep(monkeypatch):
    state = SimpleNamespace(loaded=[], out=np.array([0.65]), raises=None)

    class DeepPredictor:
        @staticmethod
        def load(path):
            state.loaded.append(path)
            if state.raises:
                raise state.raises
            return SimpleNamespace(predict=lambda X: (setattr(state, "shape", X.shape), state.out)[1])

    mod = types.ModuleType("research.pipeline.models_deep")
    mod.DeepPredictor = DeepPredictor
    monkeypatch.setitem(sys.modules, "research.pipeline.models_deep", mod)
    return state


def test_lstm_leg_is_off_without_torch() -> None:
    assert _bare(lstm=False)._lstm_predict(np.zeros((1, 4, 2))) is None


def test_lstm_leg_abstains_when_no_checkpoint_exists(deep, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LSTM_MODEL_PATH", str(tmp_path / "missing.pt"))
    assert _bare()._lstm_predict(np.zeros((1, 4, 2))) is None
    assert deep.loaded == []


def test_lstm_leg_scores_from_the_configured_checkpoint(deep, tmp_path, monkeypatch) -> None:
    ckpt = tmp_path / "m.pt"
    ckpt.write_bytes(b"x")
    monkeypatch.setenv("LSTM_MODEL_PATH", str(ckpt))
    out = _bare(seq_len=4)._lstm_predict(np.zeros((4, 2)))
    assert out == pytest.approx(0.65)
    assert deep.loaded == [ckpt]
    assert deep.shape == (1, 4, 2)  # reshaped to (1, seq_len, n_features)


def test_lstm_leg_clips_into_the_unit_interval(deep, tmp_path, monkeypatch) -> None:
    ckpt = tmp_path / "m.pt"
    ckpt.write_bytes(b"x")
    monkeypatch.setenv("LSTM_MODEL_PATH", str(ckpt))
    deep.out = np.array([1.7])
    assert _bare(seq_len=2)._lstm_predict(np.zeros((2, 3))) == 1.0


def test_lstm_leg_swallows_load_failures(deep, tmp_path, monkeypatch) -> None:
    ckpt = tmp_path / "m.pt"
    ckpt.write_bytes(b"x")
    monkeypatch.setenv("LSTM_MODEL_PATH", str(ckpt))
    deep.raises = RuntimeError("corrupt")
    assert _bare()._lstm_predict(np.zeros((4, 2))) is None


# ---- predict_proba ----------------------------------------------------------


def _with_legs(h: HybridEnsemblePredictor, x=None, l=None, r=None) -> HybridEnsemblePredictor:
    h._xgb_predict = lambda X: x  # type: ignore[method-assign]
    h._lstm_predict = lambda X: l  # type: ignore[method-assign]
    h._rl_predict = lambda obs: r  # type: ignore[method-assign]
    return h


def test_no_scoring_leg_means_no_probability() -> None:
    h = _with_legs(_bare())
    assert h.predict_proba(np.zeros((1, 3))) is None
    assert h.component_status["predict_count"] == 1


def test_a_single_scoring_leg_is_returned_unpenalised() -> None:
    h = _with_legs(_bare(), x=0.8)
    assert h.predict_proba(np.zeros((1, 3))) == pytest.approx(0.8)


def test_partial_scoring_uses_a_weighted_average_pulled_towards_half_on_disagreement() -> None:
    h = _with_legs(_bare(), x=0.9, l=0.3)  # rl abstained
    got = h.predict_proba(np.zeros((1, 3)))
    avg = (0.9 * 0.5 + 0.3 * 0.3) / (0.5 + 0.3)
    penalty = min(1.0, float(np.std([0.9, 0.3])) / 0.15) * 0.20
    assert got == pytest.approx(avg + (0.5 - avg) * penalty)
    assert 0.5 < got < avg


def test_agreeing_legs_get_no_penalty() -> None:
    h = _with_legs(_bare(), x=0.7, l=0.7, r=0.7)
    assert h.predict_proba(np.zeros((1, 3))) == pytest.approx(0.7)


def test_an_ohlcv_frame_skips_the_rl_leg_that_needs_an_observation_vector() -> None:
    h = _with_legs(_bare(), x=0.6, l=0.6, r=0.99)
    assert h.predict_proba(_ohlcv()) == pytest.approx(0.6)  # rl (0.99) was not consulted


def test_lstm_leg_prefers_the_explicit_sequence() -> None:
    seen = {}
    h = _bare(rl=False)
    h._xgb_predict = lambda X: None  # type: ignore[method-assign]
    h._lstm_predict = lambda X: (seen.setdefault("x", X), 0.55)[1]  # type: ignore[method-assign]
    seq = np.ones((1, 4, 2))
    assert h.predict_proba(np.zeros((1, 3)), X_seq=seq) == pytest.approx(0.55)
    assert seen["x"] is seq


def test_unavailable_legs_are_not_consulted() -> None:
    h = _with_legs(_bare(lstm=False, rl=False), x=0.62, l=0.1, r=0.1)
    assert h.predict_proba(np.zeros((1, 3))) == pytest.approx(0.62)


# ---- blending ---------------------------------------------------------------


class _Ridge:
    def predict(self, X):
        return np.array([float(np.asarray(X).sum())])


class _IdentityScaler:
    def transform(self, X):
        return np.asarray(X)


def test_blend_uses_the_meta_blender_when_every_leg_scored() -> None:
    h = _with_legs(_bare(), x=0.2, l=0.2, r=0.2)
    h._meta, h._meta_scaler, h._meta_trained = _Ridge(), _IdentityScaler(), True
    assert h.predict_proba(np.zeros((1, 3))) == pytest.approx(0.6)  # Ridge sums the three inputs


def test_blend_clips_the_meta_output_into_the_unit_interval() -> None:
    h = _with_legs(_bare(), x=0.9, l=0.9, r=0.9)
    h._meta, h._meta_scaler, h._meta_trained = _Ridge(), _IdentityScaler(), True
    assert h.predict_proba(np.zeros((1, 3))) == 1.0


def test_blend_without_a_scaler_falls_back_to_the_average_and_warns_once(caplog) -> None:
    HybridEnsemblePredictor._unscaled_meta_warned = False
    try:
        h = _bare()
        h._meta, h._meta_trained = _Ridge(), True
        with caplog.at_level("ERROR", logger=ap.logger.name):
            first = h._blend_probabilities(0.6, 0.6, 0.6, weights=(0.5, 0.3, 0.2))
            second = h._blend_probabilities(0.6, 0.6, 0.6, weights=(0.5, 0.3, 0.2))
        assert first == second == pytest.approx(0.6)
        assert caplog.text.count("WITHOUT its scaler") == 1
    finally:
        HybridEnsemblePredictor._unscaled_meta_warned = False


def test_blend_falls_back_to_the_average_when_the_meta_model_raises() -> None:
    class Boom:
        def predict(self, X):
            raise RuntimeError("bad")

    h = _bare()
    h._meta, h._meta_scaler, h._meta_trained = Boom(), _IdentityScaler(), True
    assert h._blend_probabilities(0.2, 0.4, 0.6, weights=(0.5, 0.3, 0.2)) == pytest.approx(0.1 + 0.12 + 0.12)


def test_blend_applies_the_penalty_to_the_weighted_average() -> None:
    h = _bare(meta_blend=False)
    got = h._blend_probabilities(0.8, 0.8, 0.8, weights=(0.5, 0.3, 0.2), penalty=0.2)
    assert got == pytest.approx(0.8 + (0.5 - 0.8) * 0.2)


# ---- fit_meta / status / singleton ------------------------------------------


def test_fit_meta_trains_a_ridge_on_standardised_inputs_and_enables_it() -> None:
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 200)
    px = np.clip(y * 0.3 + rng.normal(0.35, 0.1, 200), 0, 1)
    h = _bare()
    h.fit_meta(px, rng.random(200), rng.random(200), y)
    assert h._meta_trained and h._meta is not None and h._meta_scaler is not None
    assert h.component_status["meta_trained"] is True
    # the blender leans on the informative leg
    assert h._meta.coef_[0] > abs(h._meta.coef_[1])


def test_component_status_reports_flags_and_normalised_weights() -> None:
    status = _bare(lstm=False).component_status
    assert status["xgb_available"] is True and status["lstm_available"] is False and status["rl_available"] is True
    assert status["effective_weights"] == {"xgb": round(0.5 / 0.7, 3), "lstm": 0.0, "rl": round(0.2 / 0.7, 3)}
    assert status["meta_trained"] is False and status["predict_count"] == 0


def test_get_hybrid_predictor_is_a_singleton(monkeypatch) -> None:
    built: list[object] = []

    class Fake:
        def __init__(self):
            built.append(self)

    monkeypatch.setattr(ap, "HybridEnsemblePredictor", Fake)
    monkeypatch.setattr(ap, "_hybrid_predictor", None)
    a, b = ap.get_hybrid_predictor(), ap.get_hybrid_predictor()
    assert a is b and len(built) == 1
