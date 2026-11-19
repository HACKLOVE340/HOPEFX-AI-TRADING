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


async def test_the_served_model_has_a_reference_keyed_to_its_own_bytes():
    """The model that serves now has a reference — and it describes *that* model.

    This test used to assert the opposite (`..._has_no_measured_probability_
    reference`), because all 24 monitored models carried a measured reference
    and the one that actually serves — `xgb_horizon5_v3`, i.e.
    `advanced_oos.dc7454d8b0ca.pkl` — had none.

    The tempting fix was to extend `_REFERENCE_META_ALIASES` to point it at
    `advanced_oos_meta.json`. That would have compared live probabilities
    against `advanced_oos.pkl`: a 195-feature model, where the serving artifact
    has 193. A verdict about the wrong model is worse than no verdict.

    The reference was measured instead, against the serving artifact's own
    bytes, by `scripts/measure_served_model_reference.py`, and written to a
    sidecar named after the version (`xgb_horizon5_v3_meta.json`) so
    `_reference_meta_path` finds it with no alias at all.

    The assertions below are what make the difference between a real reference
    and an attached one: the sidecar must name the served artifact *and* carry
    that artifact's digest.
    """
    import hashlib
    import json

    from ml.drift_detector import _REFERENCE_META_ALIASES, get_drift_detector
    from ml.live_inference import get_advanced_predictor

    predictor = get_advanced_predictor("XAU_USD")
    serving_version = predictor.version
    assert serving_version and serving_version != "fallback"

    assert serving_version not in _REFERENCE_META_ALIASES, (
        f"{serving_version!r} resolves its reference through an alias. Aliases "
        "point at another model's sidecar; a version whose reference was measured "
        "for its own bytes should be found by its own name."
    )

    detector = get_drift_detector()
    detector._ensure_initialised()
    meta_path = detector._reference_meta_path(serving_version)
    assert meta_path is not None, (
        f"no reference sidecar resolves for {serving_version!r}; the panel will "
        "report reference_insufficient no matter how many bars are scored"
    )

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    served_name = str(predictor.model_path.name)
    assert meta.get("model_file") == served_name, (
        f"the sidecar describes {meta.get('model_file')!r} but the predictor serves "
        f"{served_name!r}; this reference is about a different model"
    )

    served_digest = hashlib.sha256(predictor.model_path.read_bytes()).hexdigest()
    assert meta.get("model_sha256") == served_digest, (
        "the sidecar's recorded digest does not match the serving artifact's bytes; "
        f"recorded {meta.get('model_sha256')!r}, actual {served_digest!r}"
    )

    probs = meta.get("oos_probabilities") or []
    assert len(probs) >= 100, (
        f"the measured reference has {len(probs)} samples; the drift detector "
        "requires 100 before it will produce a verdict"
    )
    assert all(0.0 <= float(p) <= 1.0 for p in probs), "reference contains non-probabilities"


async def test_the_serving_reference_is_not_the_other_models_reference():
    """And it is distinct from `advanced_oos_meta.json`, not a copy of it.

    Recorded because the whole reason this reference had to be measured is that
    the two artifacts are different models. If they ever converge, this test
    turning green is the signal that the parity gap closed.
    """
    import json

    from ml.drift_detector import get_drift_detector

    detector = get_drift_detector()
    detector._ensure_initialised()
    serving = detector._reference_meta_path("xgb_horizon5_v3")
    other = detector._reference_meta_path("advanced_oos")
    assert serving is not None
    assert other is not None
    assert serving != other, "the serving reference and advanced_oos' reference are one file"

    serving_meta = json.loads(serving.read_text(encoding="utf-8"))
    other_meta = json.loads(other.read_text(encoding="utf-8"))
    assert serving_meta.get("model_file") != other_meta.get("model_file"), (
        "both sidecars name the same artifact — re-check the parity gap before "
        "trusting either reference"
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
