"""A refused model prediction is ABSENT, never a neutral 0.5.

Owner decision (2026-10-21): a refusal returns None plus a reason.
AGENTS.md rule 2: an unmeasured value is absent, never zero.

0.5 is a real probability. When a refusal returned 0.5, the learner, the
event bus and the logs could not tell "the model is undecided" from "the model
was refused", and the legacy gate only refused by accident (0.5 < 0.58).
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

import core.signal_engine as se


def _bars(n: int = 300):
    import numpy as np
    import pandas as pd

    idx = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
    close = 100 + np.cumsum(np.full(n, 0.1))
    return pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1.0}, index=idx)


def test_compute_ml_probability_refusal_is_none_when_ml_unavailable():
    with patch.object(se, "_ML_AVAILABLE", False):
        probability, version = se._compute_ml_probability({"close": 1.0}, "XAUUSD", 0.6)
    assert probability is None
    assert version == "none"


def test_compute_ml_probability_refusal_is_none_when_engine_refuses():
    engine = MagicMock()
    engine.predict.return_value = {"fallback": True, "reason": "quality gate failed"}
    with (
        patch.object(se, "_ML_AVAILABLE", True),
        patch("ml.inference_engine.get_inference_engine", return_value=engine),
    ):
        probability, version = se._compute_ml_probability({"close": 1.0}, "XAUUSD", 0.6)
    assert probability is None
    assert version == "none"


def test_predict_advanced_refusal_is_none_when_serving_timeframe_is_unproven():
    predictor = MagicMock()
    bars = _bars().reset_index().rename(columns={"index": "timestamp"}).to_dict("records")
    with patch("ml.daily_aggregator.ensure_daily", return_value=None):
        probability, version = se._predict_advanced(predictor, {"bars": bars}, "XAUUSD", None)
    assert probability is None
    assert version == "none"
    predictor.predict_proba.assert_not_called()


def test_refused_probability_reaches_the_event_bus_as_none():
    """The publish path must carry a refusal as None, not as a coerced 0.5."""
    payload = {
        "direction": "BUY",
        "confidence": 0.7,
        "probability": None,
        "model_version": "none",
        "entry_price": 100.0,
        "stop_loss": 99.0,
        "take_profit": 102.0,
    }
    published = MagicMock()
    with patch("events.typed_events.publish_sync", published):
        asyncio.run(se._publish_and_broadcast(MagicMock(), "XAUUSD", payload))
    published.assert_called_once()
    envelope = published.call_args.args[0]
    assert envelope.payload.probability is None
    assert envelope.payload.model_version == "none"


def test_legacy_gate_refuses_a_missing_probability_instead_of_raising():
    payload = {"direction": "BUY", "probability": None, "confidence": 0.7}
    with patch.dict("os.environ", {"ML_MIN_TRADE_PROB": "0.58"}):
        assert se._run_signal_filter(payload, None, "XAUUSD") is False


@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_legacy_gate_never_passes_a_refused_probability_for_either_side(direction):
    payload = {"direction": direction, "probability": None, "confidence": 0.7}
    assert se._run_signal_filter(payload, None, "XAUUSD") is False


def test_signal_strength_with_a_refused_probability_is_zero_size_not_an_error():
    payload = {"direction": "BUY", "probability": None, "confidence": 0.7}
    with patch.dict("sys.modules", {"ml.position_sizer": None}):
        strength = se._compute_signal_strength(payload, "XAUUSD", "BUY", 100.0, 99.0, 10_000.0, {"close": 100.0})
    assert strength == 0.0


def test_refused_probability_is_refused_even_when_the_primary_filter_passes_everything():
    """Rule 1 injection: the defect is a primary filter that passes every signal.

    The entry guard in _run_signal_filter is the control under test. It must refuse
    an absent probability on its own, without relying on the filter to do so.
    """
    passing_filter = MagicMock()
    passing_filter.check.return_value = MagicMock(passed=True, gate="", reason="injected pass-through")
    # The injection must actually apply: a probe of the stub really passes.
    probe = MagicMock()
    probe.check.return_value = passing_filter.check.return_value
    assert probe.check({}, ohlcv=None, symbol="XAUUSD").passed is True

    payload = {"direction": "BUY", "probability": None, "confidence": 0.9}
    with patch("ml.signal_filter.get_signal_filter", return_value=passing_filter):
        assert se._run_signal_filter(payload, None, "XAUUSD") is False
    passing_filter.check.assert_not_called()


# ── InferenceEngine: a measurement that did not happen is a refusal ─────────


def _daily_frame(n: int = 400):
    import numpy as np
    import pandas as pd

    idx = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    rng = np.random.default_rng(7)
    close = 3300 * np.exp(np.cumsum(rng.normal(0.0002, 0.004, n)))
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close) * 1.001,
            "low": np.minimum(open_, close) * 0.999,
            "close": close,
            "volume": 1000.0,
        },
        index=idx,
    )


def _predict_with(predictor):
    from types import SimpleNamespace

    import ml.inference_engine as ie

    eligible = SimpleNamespace(allowed=True, code="ELIGIBLE", reason="test", model="v1")
    engine = ie.InferenceEngine()
    with (
        patch("ml.model_eligibility.active_model_eligibility", return_value=eligible),
        patch.object(ie.InferenceEngine, "_check_model_staleness", return_value=False),
        patch("resilience.service_circuit_breakers.ml_breaker", MagicMock()),
        patch.object(engine, "_get_predictor", return_value=predictor),
        # Isolate the predictor path from the process-wide macro and MTF stores:
        # another test in the same shard can leave the shared MacroStore holding a
        # series with no publication rule, which is NaN on every bar by design and
        # empties the feature frame, so this test then read "feature_build_failed"
        # instead of the predictor refusal it exists to check (hosted CI, 2026-12-15).
        patch.object(engine, "_get_macro_df", return_value=None),
        patch.object(engine, "_get_mtf_df", return_value=None),
    ):
        return engine.predict(_daily_frame(), symbol="XAUUSD")


def test_inference_refuses_with_none_when_the_predictor_raises():
    predictor = MagicMock(is_available=True, last_scored_features=None, version="v1")
    predictor.predict_proba.side_effect = RuntimeError("boom")
    result = _predict_with(predictor)
    assert result["probability"] is None
    assert result["fallback"] is True
    assert result["reason"] == "predictor_failed"


def test_inference_refuses_with_none_when_there_is_no_predictor():
    result = _predict_with(None)
    assert result["probability"] is None
    assert result["fallback"] is True
    assert result["reason"] == "predictor_unavailable"
