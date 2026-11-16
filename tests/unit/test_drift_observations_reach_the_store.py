"""P1-5: do real scored predictions actually reach the drift store?

The control panel reports ``0 of 24 models have a drift verdict``, which is
consistent with two very different states:

  (a) no real prediction has ever been scored through the serving path, so there
      is genuinely nothing to measure — an honest absence; or
  (b) predictions are scored constantly and the observation is dropped
      somewhere between the prediction and the store — a defect.

A dashboard showing "awaiting" cannot tell those apart. These tests drive the
real pieces and assert what lands in the store, so the difference is measured
rather than assumed.

Two rules from the owner are load-bearing here:

  * ``warming_up`` is not ``stable``. A window that has not filled must not be
    reported as a clean verdict.
  * ``reference_insufficient`` is an *unknown*, not a pass. No reference means no
    drift verdict, not a clean one.
"""

from __future__ import annotations

import asyncio

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.asyncio


class _ScoredPredictor:
    """A predictor exposing the scored feature row, as the real one does.

    `_publish_prediction_observation` reads `last_scored_features` — the exact
    matrix that was scored. A predictor without it emits nothing, which is the
    intended guard against unnamed feature vectors, so a stub that omits it
    tests the guard rather than the integration.
    """

    def __init__(self) -> None:
        self.last_scored_features = pd.DataFrame({"f_a": [1.0], "f_b": [2.0]})


def _ohlcv(periods: int = 3) -> pd.DataFrame:
    index = pd.date_range("2026-02-01", periods=periods, freq="1D", tz="UTC")
    close = np.linspace(2000.0, 2000.0 + periods, periods)
    return pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.full(periods, 1000.0),
        },
        index=index,
    )


async def test_scored_feature_vector_lands_in_the_learning_drift_store(monkeypatch):
    """A real scored prediction must add its features to the drift store.

    Measured end to end: the inference path emits the observation, the real
    subscriber accepts it, and the feature window grows. This is the half of
    P1-5 that works, and it is worth pinning because it is what makes a
    feature-drift verdict possible at all.
    """
    from core.event_bus import bus
    from ml.continuous_learning import ContinuousLearningPipeline
    from ml.inference_engine import InferenceEngine

    published: list[tuple[str, dict]] = []

    async def _capture_publish(channel, message):
        published.append((channel, message))

    monkeypatch.setattr(bus, "publish", _capture_publish)

    engine = InferenceEngine()
    emitted = engine._publish_prediction_observation(
        predictor=_ScoredPredictor(),
        ohlcv=_ohlcv(),
        symbol="XAU_USD",
        probability=0.66,
        direction="long",
        model_version="xgb_horizon5_v3",
        decision_id="drift-1",
    )
    await asyncio.sleep(0)

    assert emitted is True, "the inference path emitted no prediction observation"
    assert len(published) == 1
    _channel, message = published[0]
    assert message["features"] == {"f_a": 1.0, "f_b": 2.0}, (
        f"unexpected feature payload: {message['features']!r}"
    )

    learner = ContinuousLearningPipeline()
    await learner._on_prediction(message)

    window = learner._drift_detector._current_window
    assert window, (
        "a real scored prediction was accepted by the subscriber but added no "
        "feature observation; a feature-drift verdict could never be produced"
    )
    assert window.get("f_a") == [1.0]
    assert window.get("f_b") == [2.0]


async def test_the_served_model_has_no_measured_probability_reference():
    """The model that actually serves has no reference — say so, do not invent one.

    `get_advanced_predictor("XAU_USD")` serves `advanced_oos.dc7454d8b0ca.pkl`
    while reporting version `xgb_horizon5_v3`. `ml.drift_detector` monitors 24
    models and every one of them carries a measured reference (749-1095 OOS
    probabilities) — except this serving version, which has no tracker at all
    and therefore no reference.

    There is a tempting fix: `_REFERENCE_META_ALIASES` already maps
    `advanced_oos_v1/v2` onto `advanced_oos_meta.json`. Extending it to
    `xgb_horizon5_v3` would make the panel look complete. It would also be
    wrong: that sidecar names `advanced_oos.pkl`, a *195-feature* model, while
    the served artifact is *193 features*. Attaching it would compare live
    probabilities against a different model's — a fabricated verdict, which the
    owner's rules forbid. The honest state is `reference_insufficient`.

    This test pins the honest state so the wrong shortcut cannot be taken
    silently.
    """
    from ml.drift_detector import _REFERENCE_META_ALIASES, get_drift_detector
    from ml.live_inference import get_advanced_predictor

    predictor = get_advanced_predictor("XAU_USD")
    serving_version = predictor.version
    assert serving_version and serving_version != "fallback"

    assert serving_version not in _REFERENCE_META_ALIASES, (
        f"{serving_version!r} is mapped to a reference sidecar that describes a "
        "different artifact; that would produce a drift verdict for the wrong model"
    )

    detector = get_drift_detector()
    detector._ensure_initialised()
    tracker = detector._trackers.get(serving_version)
    n_reference = tracker.get_report()["n_reference"] if tracker is not None else 0

    assert n_reference == 0, (
        f"{serving_version!r} unexpectedly has a {n_reference}-sample reference; "
        "if a real one has been measured, delete this test and confirm it was "
        "measured against this exact artifact"
    )


async def test_an_insufficient_reference_is_reported_as_unknown_not_stable():
    """No reference means no drift verdict — never a clean one."""
    from ml.drift_detector import ModelDriftTracker

    tracker = ModelDriftTracker("xgb_horizon5_v3")
    # Enough window samples to evaluate, but deliberately no reference set.
    for _ in range(60):
        tracker.record(0.55)
    report = tracker.get_report()

    assert report["status"] != "stable", (
        "a tracker with no reference distribution reported 'stable'; "
        "an absent reference is an unknown, not a pass"
    )
    assert report["status"] == "reference_insufficient"
    assert report["n_reference"] == 0


async def test_an_unfilled_window_is_warming_up_not_stable():
    """A window below the minimum sample count has no verdict to give."""
    from ml.drift_detector import ModelDriftTracker

    tracker = ModelDriftTracker("xgb_horizon5_v3")
    tracker.set_reference(np.random.default_rng(0).normal(0.5, 0.1, 400))
    for _ in range(5):  # far below _MIN_WINDOW_SAMPLES
        tracker.record(0.52)
    report = tracker.get_report()

    assert report["status"] == "warming_up", f"got {report['status']!r}"
    assert report["status"] != "stable"


def test_serving_artifact_is_not_the_artifact_its_reference_describes():
    """P0-2 parity: the model that serves is not the model the sidecar measured.

    `advanced_oos_meta.json` carries 751 OOS probabilities and names
    `advanced_oos.pkl` (195 features). The predictor serves
    `advanced_oos.dc7454d8b0ca.pkl` (193 features). Different file, different
    sha256, different input width: two different models.

    This is why the reference cannot be attached to the serving version, and it
    is a parity defect in its own right — any evaluation report that describes
    `advanced_oos` does not describe what is live. The test records the gap so
    that closing it (by serving the measured artifact, or by measuring the
    served one) is a deliberate act that turns this test red.
    """
    import joblib

    from ml.live_inference import get_advanced_predictor
    from ml.model_paths import model_dir

    predictor = get_advanced_predictor("XAU_USD")
    served_path = predictor.model_path
    assert served_path is not None

    sidecar_artifact = model_dir() / "advanced_oos.pkl"
    assert sidecar_artifact.exists(), "the measured artifact referenced by the sidecar is missing"

    served = joblib.load(served_path)
    measured = joblib.load(sidecar_artifact)

    def _width(model) -> int:
        for candidate in (model, getattr(model, "model", None), getattr(model, "estimator", None)):
            width = getattr(candidate, "n_features_in_", None)
            if width:
                return int(width)
        raise AssertionError("could not determine the model's input width")

    served_width, measured_width = _width(served), _width(measured)

    if str(served_path) == str(sidecar_artifact):
        # Parity restored: the serving artifact *is* the measured one.
        return

    assert served_width != measured_width, (
        f"serving artifact now matches the measured artifact's width "
        f"({served_width} features). The reference may be attachable — verify it "
        "was measured against this exact file (sha256), then update the drift "
        "reference mapping and this test."
    )
    assert {served_width, measured_width} == {193, 195}, (
        f"parity gap changed shape: served={served_width}, measured={measured_width}. "
        "Re-measure before trusting either reference."
    )
