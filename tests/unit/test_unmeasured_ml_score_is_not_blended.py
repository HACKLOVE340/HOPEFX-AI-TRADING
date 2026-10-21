# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An ML score that was never measured must not be blended into a direction.

Safety findings 2.1, 2.2 and 2.3 are one defect wearing three hats.

`AdvancedModelPredictor.predict_proba` returns the float 0.5 for a
genuine neutral prediction *and* for every way it can fail to score at
all:

* the active artifact is ineligible — `LEAKAGE_CONTAMINATED` and the
  rest of `ml/model_eligibility.py` (finding 2.2)
* the model file is missing, or there were too few bars
* the feature build produced nothing (finding 2.1)

The caller cannot tell those apart from the return value. Both are 0.5.

`_predict_advanced` then fed that 0.5 into four blends — anomaly
weighting, the online learner, the deep ensemble, the LSTM layer. Each
one is a model in its own right and each one moves the number off 0.5.
So a probability that actually means "this model was refused, we have no
idea" came out the other side as a *direction*, and a direction is what
the platform trades (finding 2.3).

The online learner is the part that should worry anyone reading this: it
trains on confirmed fills. An unmeasured input is not wrong once, it is
absorbed.

The codebase already knew. In `ml/live_inference.py`, the feature-set
check raises rather than returning 0.5, with the comment "a neutral
probability is blended with the online learner downstream and can still
become a trade." The eligibility refusal never got the same treatment.

The repair does not change what the model returns. It stops the number
from being treated as a measurement when it isn't one, and it uses the
predictor's own record — `last_scored_features`, cleared at the top of
`predict_proba` and set only on the path where the model ran — to tell
the two apart.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

import core.signal_engine as se
from ml.feature_set import FEATURE_SET_VERSION, MODEL_ATTR
from ml.live_inference import AdvancedModelPredictor
from ml.model_eligibility import ModelEligibility

pytestmark = pytest.mark.unit


def _frame() -> pd.DataFrame:
    """A small daily-ish OHLCV frame — the shape the blends expect."""
    idx = pd.date_range("2026-01-01", periods=40, freq="D", tz="UTC")
    return pd.DataFrame(
        {
            "open": [2000.0 + i for i in range(40)],
            "high": [2001.0 + i for i in range(40)],
            "low": [1999.0 + i for i in range(40)],
            "close": [2000.5 + i for i in range(40)],
            "volume": [100.0] * 40,
        },
        index=idx,
    )


def _predictor(scored: bool, prob: float = 0.5):
    """A predictor that either ran the model or did not.

    `last_scored_features` is the real discriminator: `None` when the call
    returned neutral without scoring.
    """
    features = _frame().iloc[[-1]] if scored else None
    return SimpleNamespace(
        predict_proba=lambda *_a, **_k: prob,
        last_scored_features=features,
        is_available=True,
        version="test-model",
    )


class _PredictAdvancedHarness:
    """Drive `_predict_advanced` with everything stubbed except the guard."""

    def __init__(self, monkeypatch, predictor, prob: float = 0.5):
        self.calls: list[str] = []
        self.predictor = predictor
        self.prob = prob

        frame = _frame()
        monkeypatch.setattr(se, "_build_ohlcv_df", lambda _data: frame)
        monkeypatch.setattr(se, "_fetch_macro_df", lambda *_a, **_k: None)
        monkeypatch.setattr(se, "_fetch_mtf_df", lambda *_a, **_k: None)

        import ml.daily_aggregator as da

        monkeypatch.setattr(da, "ensure_daily", lambda _df, min_bars=0: frame)

        # Every blend records that it ran and nudges the number, so "was it
        # called" and "did the number move" are both observable.
        for name in (
            "_apply_anomaly_weighting",
            "_apply_online_blend",
            "_apply_deep_ensemble_blend",
            "_apply_lstm_signal_blend",
        ):
            monkeypatch.setattr(se, name, self._spy(name))

    def _spy(self, name: str):
        def _fn(prob, *_args, **_kwargs):
            self.calls.append(name)
            return 0.9  # a decisive direction, unmistakably not neutral

        return _fn

    def run(self, *, use_guard: bool = True):
        """Run `_predict_advanced`; `use_guard=False` skips the repair."""
        if use_guard:
            return se._predict_advanced(self.predictor, {"bars": []}, "XAUUSD", None)

        # The pre-repair body: straight from the neutral into the blends.
        from ml.daily_aggregator import ensure_daily

        model_df = ensure_daily(_frame())
        prob = self.predictor.predict_proba(model_df, macro_df=None, symbol="XAUUSD", mtf_df=None)
        prob = se._apply_anomaly_weighting(prob, model_df, "XAUUSD")
        prob = se._apply_online_blend(prob, model_df, "XAUUSD")
        prob = se._apply_deep_ensemble_blend(prob, model_df, "XAUUSD")
        prob = se._apply_lstm_signal_blend(prob, model_df, None, "XAUUSD")
        return prob, "advanced_oos_v1"


def _market_frame(n: int = 320, seed: int = 11) -> pd.DataFrame:
    """A frame long enough for the feature builder to actually produce features."""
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


# ── the discriminator ───────────────────────────────────────────────────────


def test_a_predictor_that_scored_is_measured():
    assert se._model_score_was_measured(_predictor(scored=True)) is True


def test_a_predictor_that_did_not_score_is_unmeasured():
    assert se._model_score_was_measured(_predictor(scored=False)) is False


def test_a_predictor_without_the_attribute_is_unmeasured_not_measured():
    """An unknown shape is not proof of a measurement."""
    assert se._model_score_was_measured(SimpleNamespace()) is False
    assert se._model_score_was_measured(MagicMock(spec=[])) is False


# ── the refusal ─────────────────────────────────────────────────────────────


def test_an_unmeasured_score_is_not_blended(monkeypatch):
    h = _PredictAdvancedHarness(monkeypatch, _predictor(scored=False))

    prob, source = h.run()

    assert h.calls == [], "no blend may touch a probability that was never measured"
    assert prob is None
    assert source == "none"


def test_a_refused_model_does_not_become_a_direction(monkeypatch):
    """The shape of the harm: 0.5 in, a tradeable 0.9 out.

    This is finding 2.3 — `LEAKAGE_CONTAMINATED` and every other refusal in
    `ml/model_eligibility.py` returns neutral 0.5, and the blends turned it
    into a direction.
    """
    h = _PredictAdvancedHarness(monkeypatch, _predictor(scored=False))

    without_guard, _ = h.run(use_guard=False)
    with_guard, _ = h.run(use_guard=True)

    assert without_guard == 0.9, "the pre-repair path turned 'refused' into a strong long"
    assert with_guard is None, "and the repair leaves it refused, not blended"


def test_a_measured_score_is_still_blended(monkeypatch):
    """Control: the repair must not disable the ML chain when it works."""
    h = _PredictAdvancedHarness(monkeypatch, _predictor(scored=True))

    prob, source = h.run()

    assert h.calls, "a real prediction still goes through every blend"
    assert prob == 0.9
    assert source != "none"


def test_a_genuinely_neutral_prediction_is_still_blended(monkeypatch):
    """Control: 0.5 is a valid measurement too — the flag is what decides."""
    h = _PredictAdvancedHarness(monkeypatch, _predictor(scored=True, prob=0.5))

    prob, _source = h.run()

    assert h.calls, "a model that ran and said 0.5 is measured, and is blended"


# ── Rule 1 ─────────────────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_repair(monkeypatch):
    """Bypass the guard and the unmeasured 0.5 is blended into a direction.

    This is the defect, restated as a test — and note the injected
    predictor is *ineligible-model shaped*: it never scores, exactly like
    a `LEAKAGE_CONTAMINATED` artifact, yet its 0.5 produces a long.
    """
    h = _PredictAdvancedHarness(monkeypatch, _predictor(scored=False))

    leaked, leaked_source = h.run(use_guard=False)
    assert leaked == 0.9 and leaked_source != "none", "the blends ran on nothing"

    h.calls.clear()
    guarded, guarded_source = h.run(use_guard=True)
    assert h.calls == [], "and the repair stops them"
    assert guarded is None and guarded_source == "none"


# ── a model that raises is not a model that scored ────────────────────────────


@pytest.fixture
def _eligible(monkeypatch):
    """Eligibility is not under test here; it has its own suite."""
    monkeypatch.setattr(
        "ml.model_eligibility.active_model_eligibility",
        lambda *a, **k: ModelEligibility(allowed=True, code="eligible", reason="fixture", model="v"),
    )


class _NoCache:
    def get(self, *_a, **_k):
        return None

    def set(self, *_a, **_k):
        return None


class _RaisingModel:
    """A model that fails part-way through being asked for a number."""

    feature_names_in_ = pd.Index(["rvol_20"])

    def predict_proba(self, X):
        raise RuntimeError("model raised during scoring")


setattr(_RaisingModel, MODEL_ATTR, FEATURE_SET_VERSION)


def test_a_model_that_raises_is_not_reported_as_measured(_eligible):
    """An exception during scoring leaves no measurement behind.

    `predict_proba` assigned `_last_scored_features` immediately before
    calling the model, so a model that raised returned 0.5 while still
    claiming to have scored — and the guard in `_predict_advanced` read
    that claim and blended the number. The flag has to mean "the model
    returned a probability", not "we got as far as calling it".
    """
    p = AdvancedModelPredictor(cache=_NoCache())
    p._model = _RaisingModel()
    p._load = lambda: True  # type: ignore[method-assign]
    p.min_bars = 10

    prob = p.predict_proba(_market_frame(), symbol="TEST")

    # AdvancedModelPredictor.predict_proba still returns 0.5 on exception: that
    # producer is an open slice. The guard keys on the measured flag below.
    assert prob == 0.5, "a model that raised has no probability to report (producer slice open)"
    assert p.last_scored_features is None, "and must not claim to have scored"
    assert se._model_score_was_measured(p) is False, "so the guard refuses to blend it"
