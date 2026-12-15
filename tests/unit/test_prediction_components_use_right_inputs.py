# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Prediction-component audit (docs/audit/2026-09-25-prediction-component-audit.md):
each scorer must be fed the inputs its model was trained on, must pass the same
gates as the primary path, and must never report a non-prediction as one.

Every test here was red on the pre-fix tree. Measured before the fix, on the
committed artifact and clean XAUUSD data:

* ``AdvancedModelPredictor`` (the scorer ``InferenceEngine`` calls) built the
  BASE feature set (``build_advanced_features``, 100 columns) and zero-filled
  the rest: 93 of the model's 193 features (``inst_*`` 39, ``ri_*`` 26,
  ``of_*`` 17, ``frac_*`` 11) were 0 on every call. Training builds
  ``build_extended_features`` — MASTER_OUTSTANDING §A0 "still open".
* ``AdvancedPredictor`` (the scorer ``HOPEFXBrain`` — the paper engine — and
  the signal engine use) had the same defect, plus three more: its staleness
  check read the file's mtime (the MODEL-AGE-IS-MTIME defect the inference
  engine was fixed for), so the 177-day-old artifact read as fresh after any
  clone; it never applied the feature-set refusal; and its variance check ran
  on the single scored row, where every std is 0, so it abstained with
  ``flat_market_low_variance`` on every call. Those two defects cancelled:
  the gate bypass was invisible because the variance bug made the scorer
  constant.
* ``InferenceEngine`` served the scorer's ``0.5`` as a prediction whenever the
  scorer returned it WITHOUT scoring (too few bars, a failed feature build, a
  failing model), so the online learner blend could turn a non-prediction into
  a trade.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


@pytest.fixture(autouse=True)
def _serve_the_injected_predictor(monkeypatch):
    """Tests in this module inject their predictor as ``engine._predictor``.

    ``InferenceEngine._get_predictor`` replaces an injected predictor with the
    process-wide live one, so without this the test would score the committed
    artifact instead of its fake. Production behaviour is unchanged; only the
    injection point is made to hold for these unit tests.
    """
    from ml.inference_engine import InferenceEngine
    from ml.model_eligibility import ModelEligibility

    monkeypatch.setattr(InferenceEngine, "_get_predictor", lambda self, *args, **kwargs: self._predictor)
    # The committed artifact is correctly refused as LEAKAGE_CONTAMINATED, which
    # returns before scoring. Eligibility has its own tests
    # (test_model_live_eligibility); these tests are about what reaches the model.
    monkeypatch.setattr(
        "ml.model_eligibility.active_model_eligibility",
        lambda *a, **k: ModelEligibility(allowed=True, code="eligible", reason="test fixture", model="v"),
    )


ROOT = Path(__file__).resolve().parents[2]
ACTIVE_ARTIFACT = ROOT / "ml" / "saved_models" / "advanced_oos.pkl"

#: Extended-only features: produced by build_extended_features, absent from
#: build_advanced_features. A model trained on them must see real values.
EXTENDED_ONLY = ("ri_regime_mom", "ri_vol_adj_mom", "of_delta_ratio", "frac_hurst", "inst_poc_dist_atr")


def _ohlcv(n: int = 320, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 1800 + np.cumsum(rng.normal(0.4, 6, n))
    return pd.DataFrame(
        {
            "open": close + rng.normal(0, 1, n),
            "high": close + rng.uniform(2, 9, n),
            "low": close - rng.uniform(2, 9, n),
            "close": close,
            "volume": rng.uniform(1e3, 5e3, n),
        },
        index=pd.bdate_range("2021-01-04", periods=n),
    )


_LAST_ROW_CACHE: dict[int, pd.Series] = {}


def _extended_last_row(ohlcv: pd.DataFrame) -> pd.Series:
    """The extended feature set's last row, built once per distinct frame.

    Several tests need the same reference row for the same synthetic frame;
    building it once keeps this file inside the per-module coverage gate's
    time budget for ``ml/features_extended.py``.
    """
    from ml.features_extended import build_extended_features

    key = int(pd.util.hash_pandas_object(ohlcv, index=True).sum())
    if key not in _LAST_ROW_CACHE:
        X, _ = build_extended_features(
            ohlcv, horizon=1, use_filtered_target=False, drop_unlabelled=False, min_move_atr=0.0
        )
        _LAST_ROW_CACHE[key] = X.iloc[-1]
    return _LAST_ROW_CACHE[key].copy()


def _model_names(ohlcv: pd.DataFrame) -> list[str]:
    row = _extended_last_row(ohlcv)
    names = [c for c in EXTENDED_ONLY if c in row.index and float(row[c]) != 0.0]
    assert len(names) >= 3, f"test data must give non-zero extended features, got {row[list(EXTENDED_ONLY)]}"
    return ["ret_1", "rvol_20", *names]


def _advanced_predictor_names(ohlcv: pd.DataFrame) -> list[str]:
    """The model names without ``ret_1``, which AdvancedPredictor does not build.

    Only the live scorer (ml/live_inference.py) builds ``ret_1``. AdvancedPredictor
    used to score a model that asks for it with 0.0 in its place; since
    2026-12-13 it refuses (tests/unit/test_unmeasured_inputs_are_refused_not_zeroed.py),
    so these tests use the features it does build.
    """
    return [n for n in _model_names(ohlcv) if n != "ret_1"]


class _Model:
    """A fitted-pipeline stand-in stamped with the CURRENT feature set."""

    def __init__(self, names, prob=0.8):
        from ml.feature_set import FEATURE_SET_VERSION, MODEL_ATTR

        self.feature_names_in_ = np.array(list(names))
        self.classes_ = np.array([0, 1])  # exact binary label contract (ml.live_inference)
        setattr(self, MODEL_ATTR, FEATURE_SET_VERSION)
        self.prob = prob
        self.seen: list[pd.DataFrame] = []

    def predict_proba(self, X):
        self.seen.append(X.copy())
        return np.array([[1 - self.prob, self.prob]] * len(X))


class _NoCache:
    def get(self, *_a, **_k):
        return None

    def set(self, *_a, **_k):
        return None


# ── item 3: the live scorer builds the features the model was trained on ──────


# FIXED 2026-10-10 (safety finding 2.4). This was xfail(strict=True): the live
# builder did not produce ``ret_1``, so a model that expects it was refused with
# 1/5 required features absent. ``build_inference_features`` now defines
# ``ret_1`` exactly as ml/pipeline.py:180 does.
#
# Two things were checked first, because "add the missing feature" is not
# automatically the right move:
#
#   * The COMMITTED model does not want it. ``advanced_oos.pkl`` declares 193
#     features and ``ret_1`` is not among them, so the finding's premise —
#     "which the committed model requires" — was wrong. The gap was latent, not
#     active: live/train parity for the artifact actually in service was
#     already complete (all 193 present, none zero-filled).
#   * An extra column is free. ``predict_proba`` reindexes to ``X[expected]``
#     before scoring, so a model that does not ask for ``ret_1`` never sees it,
#     and a model that does ask and cannot get it is refused rather than
#     zero-filled. So adding it cannot degrade the model in service.
#
# Closing the latent gap is what makes a future ml/pipeline.py retrain
# servable instead of silently unservable. The marker is removed, as the
# comment it replaces instructed.
def test_live_scorer_builds_extended_features_instead_of_zero_filling_them():
    from ml.live_inference import AdvancedModelPredictor

    ohlcv = _ohlcv()
    names = _model_names(ohlcv)
    model = _Model(names)
    p = AdvancedModelPredictor(cache=_NoCache())
    p._model = model
    p._load = lambda: True
    p.min_bars = 50

    p.predict_proba(ohlcv, symbol="TEST")

    assert model.seen, "the model was never scored"
    scored = model.seen[-1].iloc[-1]
    want = _extended_last_row(ohlcv)
    for name in names[2:]:
        assert scored[name] == pytest.approx(float(want[name])), (
            f"{name} was scored as {scored[name]} — the extended feature the model was trained on "
            f"({float(want[name])}) was zero-filled"
        )


def test_advanced_predictor_builds_extended_features_instead_of_zero_filling_them(monkeypatch):
    import ml.advanced_predictor as ap

    ohlcv = _ohlcv()
    names = _advanced_predictor_names(ohlcv)
    model = _Model(names)
    pred = ap.AdvancedPredictor(model_path=ACTIVE_ARTIFACT, min_bars=50)
    pred._model = model
    pred._feature_names = list(names)
    pred._adapter = None
    monkeypatch.setattr(pred, "_is_stale", lambda: False)
    monkeypatch.setattr(pred, "_load", lambda: True)

    out = pred.predict(ohlcv, symbol="TEST")

    assert model.seen, f"the model was never scored: {out}"
    scored = model.seen[-1].iloc[-1]
    want = _extended_last_row(ohlcv)
    for name in names[1:]:
        assert scored[name] == pytest.approx(float(want[name])), f"{name} was zero-filled"


# ── AdvancedPredictor passes the same gates as the primary path ──────────────


def test_advanced_predictor_does_not_abstain_on_every_call_as_flat(monkeypatch):
    """The variance check read one row, so every std was 0 and every call abstained."""
    import ml.advanced_predictor as ap

    ohlcv = _ohlcv()
    model = _Model(_advanced_predictor_names(ohlcv), prob=0.8)
    pred = ap.AdvancedPredictor(model_path=ACTIVE_ARTIFACT, min_bars=50)
    pred._model = model
    pred._feature_names = list(model.feature_names_in_)
    pred._adapter = None
    monkeypatch.setattr(pred, "_is_stale", lambda: False)
    monkeypatch.setattr(pred, "_load", lambda: True)

    out = pred.predict(ohlcv, symbol="TEST")

    assert out.get("abstain_reason") != "flat_market_low_variance", out
    assert out["probability"] == pytest.approx(0.8), out
    assert out["direction"] == "long", out


def test_advanced_predictor_still_abstains_on_a_genuinely_flat_window(monkeypatch):
    """The guard stays: a window with no movement in any feature is refused."""
    import ml.advanced_predictor as ap

    ohlcv = _ohlcv()
    names = ["f_a", "f_b"]
    pred = ap.AdvancedPredictor(model_path=ACTIVE_ARTIFACT, min_bars=50)
    pred._model = _Model(names)
    pred._feature_names = names
    pred._adapter = None
    monkeypatch.setattr(pred, "_is_stale", lambda: False)
    monkeypatch.setattr(pred, "_load", lambda: True)
    flat = pd.DataFrame({"f_a": [1.0] * 30, "f_b": [2.0] * 30}, index=ohlcv.index[-30:])
    monkeypatch.setattr(pred, "_build_features", lambda *a, **k: flat)

    out = pred.predict(ohlcv, symbol="TEST")

    assert out["abstain"] is True and out["abstain_reason"] == "flat_market_low_variance", out


def test_advanced_predictor_staleness_is_bound_to_the_bytes_not_the_mtime(tmp_path, monkeypatch):
    """A file written a second ago with no sha-bound provenance is NOT fresh."""
    import ml.advanced_predictor as ap

    fresh_copy = tmp_path / "advanced_oos.pkl"
    fresh_copy.write_bytes(b"not a registered artifact")
    os.utime(fresh_copy, None)  # mtime = now: the clone/copy case

    assert ap.AdvancedPredictor(model_path=fresh_copy)._is_stale() is True


def test_advanced_predictor_calls_the_committed_artifact_stale():
    """Measured: the committed artifact is ~177 days old by its registry record."""
    import ml.advanced_predictor as ap

    pred = ap.AdvancedPredictor(model_path=ACTIVE_ARTIFACT)
    assert pred._is_stale() is True
    out = pred.predict(_ohlcv(), symbol="TEST")
    assert out["abstain"] is True and out["abstain_reason"] == "model_stale", out


def test_advanced_predictor_refuses_a_model_built_on_an_older_feature_set(monkeypatch):
    import ml.advanced_predictor as ap

    class _Legacy:
        feature_names_in_ = np.array(["ret_1", "inst_poc"])  # no stamp → feature set 1
        classes_ = np.array([0, 1])

        def __init__(self):
            self.calls = 0

        def predict_proba(self, X):
            self.calls += 1
            return np.array([[0.1, 0.9]] * len(X))

    legacy = _Legacy()
    pred = ap.AdvancedPredictor(model_path=ACTIVE_ARTIFACT, min_bars=50)
    pred._model = legacy
    pred._feature_names = ["ret_1", "inst_poc"]
    pred._adapter = None
    monkeypatch.setattr(pred, "_is_stale", lambda: False)
    monkeypatch.setattr(pred, "_load", lambda: True)

    out = pred.predict(_ohlcv(), symbol="TEST")

    assert out["abstain"] is True and out["abstain_reason"] == "feature_set_mismatch", out
    assert legacy.calls == 0, "the mismatched model was scored"


# ── InferenceEngine never serves a non-prediction ─────────────────────────────


class _SilentScorer:
    """Returns 0.5 without scoring — what AdvancedModelPredictor does on a
    failed feature build, too few bars or a failing model."""

    is_available = True
    version = "advanced_oos_v1"
    last_scored_features = None

    def predict_proba(self, ohlcv, macro_df=None, symbol="XAUUSD", mtf_df=None):
        return 0.5


class _EagerOnlineLearner:
    def predict_proba(self, ohlcv):
        return 0.99


def test_inference_engine_abstains_when_the_scorer_did_not_score():
    from ml.inference_engine import InferenceEngine

    rng = np.random.default_rng(1)
    close = 2000 + np.cumsum(rng.normal(0, 5, 150))
    daily = pd.DataFrame(
        {"open": close, "high": close + 3, "low": close - 3, "close": close, "volume": 1000.0},
        index=pd.bdate_range("2024-01-01", periods=150, tz="UTC"),
    )
    engine = InferenceEngine()
    engine._predictor = _SilentScorer()
    engine._get_online_learner = lambda: _EagerOnlineLearner()
    engine._check_model_staleness = lambda *args, **kwargs: False
    engine._build_features = lambda ohlcv, macro_df, mtf_df, symbol: pd.DataFrame(
        {"f_a": [1.0], "f_b": [2.0]}, index=ohlcv.index[-1:]
    )

    res = engine.predict(daily, symbol="XAU_USD")

    assert res["direction"] == "neutral", res
    assert res.get("reason") == "predictor_did_not_score", res
    assert res.get("fallback") is True, res
