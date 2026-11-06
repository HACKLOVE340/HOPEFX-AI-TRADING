# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Safety finding 2.4 — the live feature builder must be able to serve `ret_1`.

`ml/pipeline.py` trains with `ret_1` (`close.pct_change(1)`). The live
builder went through `build_inference_features`, which did not produce it,
so any model trained through that path was unservable: the scorer finds
the column absent and refuses.

The refusal is the correct behaviour — `predict_proba` treats a missing
required feature as missing evidence and returns unmeasured rather than
zero-filling it — so this was never a case of bad data reaching a model.
It was a case of a model that could not be used at all, discovered only
when someone tried.

Two facts were established before changing anything, and both matter,
because "add the missing feature" is not automatically the right move:

* The committed model does not want it. `advanced_oos.pkl` declares 193
  features and `ret_1` is not one of them. The finding's premise — "which
  the committed model requires" — was wrong. Live/train parity for the
  artifact actually in service was already complete.
* An extra column is free. `predict_proba` reindexes to `X[expected]`
  before scoring, so a model that does not ask for `ret_1` never sees it.
  Adding it cannot degrade the model in service.

So the repair adds the column with exact training parity, which turns a
future `ml/pipeline.py` retrain from silently unservable into servable.
"""

from __future__ import annotations

from typing import Any, cast

import numpy as np
import pandas as pd
import pytest

from ml.feature_set import FEATURE_SET_VERSION, MODEL_ATTR
from ml.features_extended import build_inference_features
from ml.live_inference import AdvancedModelPredictor

pytestmark = pytest.mark.unit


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


class _Model:
    """A fitted-pipeline stand-in stamped with the current feature set."""

    def __init__(self, names, prob: float = 0.8):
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


@pytest.fixture(autouse=True)
def _allow_the_active_model(monkeypatch):
    """Eligibility is not under test here; it has its own suite."""
    from ml.model_eligibility import ModelEligibility

    monkeypatch.setattr(
        "ml.model_eligibility.active_model_eligibility",
        lambda *a, **k: ModelEligibility(allowed=True, code="eligible", reason="test fixture", model="v"),
    )


def _predictor(model: _Model) -> AdvancedModelPredictor:
    p = AdvancedModelPredictor(cache=cast(Any, _NoCache()))
    p._model = model
    p._load = lambda: True  # type: ignore[method-assign]
    p.min_bars = 50
    return p


# ── the column ──────────────────────────────────────────────────────────────


def test_build_inference_features_produces_ret_1():
    ohlcv = _ohlcv()
    X = build_inference_features(ohlcv)

    assert "ret_1" in X.columns, "the live builder must be able to serve a pipeline.py model"


def test_ret_1_matches_the_training_definition_exactly():
    """`ml/pipeline.py:180` — `close.pct_change(1)`, first bar NaN, not filled."""
    ohlcv = _ohlcv()
    X = build_inference_features(ohlcv)
    want = ohlcv["close"].pct_change(1).reindex(X.index)

    pd.testing.assert_series_equal(X["ret_1"], want, check_names=False)
    # A real return series, not a fill: `build_extended_features` drops the
    # warm-up rows, so X's first bar already has a prior close to compare
    # against — but the values must still be genuine returns.
    assert X["ret_1"].abs().sum() > 0.0
    assert (X["ret_1"] > 0).any() and (X["ret_1"] < 0).any(), (
        "a constant or zero-filled series would pass the column check and mean nothing"
    )


# ── serving ─────────────────────────────────────────────────────────────────


def test_a_model_trained_with_ret_1_can_now_be_scored():
    ohlcv = _ohlcv()
    model = _Model(["ret_1", "rvol_20"])
    p = _predictor(model)

    prob = p.predict_proba(ohlcv, symbol="TEST")

    assert model.seen, "the model was never scored"
    assert prob == pytest.approx(0.8)


def test_the_scored_ret_1_is_the_real_value_not_a_zero_fill():
    """Zero-filling is the thing this whole area exists to prevent."""
    ohlcv = _ohlcv()
    model = _Model(["ret_1", "rvol_20"])
    p = _predictor(model)

    p.predict_proba(ohlcv, symbol="TEST")

    scored = float(model.seen[-1].iloc[-1]["ret_1"])
    want = float(ohlcv["close"].pct_change(1).iloc[-1])
    assert want != 0.0, "the fixture must produce a non-zero return for this to mean anything"
    assert scored == pytest.approx(want)


# ── controls ───────────────────────────────────────────────────────────────


def test_a_model_that_does_not_want_ret_1_never_sees_it():
    """Control: the extra column must not reach a model that did not ask."""
    ohlcv = _ohlcv()
    model = _Model(["rvol_20"])
    p = _predictor(model)

    p.predict_proba(ohlcv, symbol="TEST")

    assert list(model.seen[-1].columns) == ["rvol_20"], "X is reindexed to the model's contract"


def test_a_missing_required_feature_is_still_refused():
    """Control: the refusal behaviour the builder relies on is intact."""
    ohlcv = _ohlcv()
    model = _Model(["rvol_20", "a_feature_nobody_builds"])
    p = _predictor(model)

    prob = p.predict_proba(ohlcv, symbol="TEST")

    assert prob is None, "absent features are missing evidence, not zeros"
    assert not model.seen, "and the model is not scored on a manufactured input"


# ── Rule 1 ─────────────────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_repair(monkeypatch):
    """Remove `ret_1` from the builder and a pipeline.py model is unservable.

    This is the defect, restated as a test. The model is never scored and
    the caller receives an unmeasured 0.5 — correct, but the model may as
    well not exist.
    """
    ohlcv = _ohlcv()

    real = build_inference_features

    def _without_ret_1(frame, *args, **kwargs):
        return real(frame, *args, **kwargs).drop(columns=["ret_1"])

    monkeypatch.setattr("ml.features_extended.build_inference_features", _without_ret_1)

    model = _Model(["ret_1", "rvol_20"])
    p = _predictor(model)
    prob = p.predict_proba(ohlcv, symbol="TEST")

    assert prob is None, "the scorer refuses — the model cannot be served at all"
    assert not model.seen

    # With the repair, the same model is served.
    monkeypatch.setattr("ml.features_extended.build_inference_features", real)
    served = _Model(["ret_1", "rvol_20"])
    p2 = _predictor(served)
    assert p2.predict_proba(ohlcv, symbol="TEST") == pytest.approx(0.8)
    assert served.seen
