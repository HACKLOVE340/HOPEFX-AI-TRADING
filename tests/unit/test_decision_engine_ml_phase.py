# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_decision_engine_ml_phase.py
===========================================
Regression tests for HOPEFXDecisionEngine._phase2_ml.

Pins two safety/correctness behaviours that were previously broken:

1. A RuntimeError from the inference engine (raised to BLOCK on a stale/drifted
   model when STALE_MODEL_BLOCK=true) must FILTER the signal (return None), not
   be swallowed so trading continues on base confidence.
2. InferenceEngine.predict() returns a dict; its calibrated confidence must
   actually be used (the old code hit float(raw[-1]) -> KeyError and silently
   discarded every ML output), while a deterministic fallback prediction must
   preserve the base confidence rather than zeroing the signal.
"""

from unittest.mock import MagicMock

import pytest

from core.decision.HOPEFXDecisionEngine import (
    DecisionContext,
    DecisionOutcome,
    DecisionPhase,
    DecisionResult,
    HOPEFXDecisionEngine,
)


def _engine(ml_predictor) -> HOPEFXDecisionEngine:
    eng = HOPEFXDecisionEngine(
        brain=MagicMock(),
        risk_manager=MagicMock(),
        gatekeeper=MagicMock(),
        trade_executor=MagicMock(),
        event_bus=MagicMock(),
        ml_predictor=ml_predictor,
        allow_concurrent=True,
    )
    # Isolate _phase2_ml: stub the OHLCV build and the optional phase-store blend.
    eng.__dict__["_build_ohlcv_df"] = lambda data: MagicMock()
    eng.__dict__["_apply_phase_stores"] = lambda prob, ctx: prob
    return eng


def _ctx() -> DecisionContext:
    return DecisionContext(symbol="XAUUSD", data={})


def _result() -> DecisionResult:
    import datetime as _dt

    return DecisionResult(
        decision_id="test",
        symbol="XAUUSD",
        timestamp=_dt.datetime.now(_dt.timezone.utc),
        phase_reached=DecisionPhase.SIGNAL if hasattr(DecisionPhase, "SIGNAL") else list(DecisionPhase)[0],
        outcome=DecisionOutcome.NO_SIGNAL if hasattr(DecisionOutcome, "NO_SIGNAL") else list(DecisionOutcome)[0],
    )


@pytest.mark.asyncio
async def test_stale_model_runtimeerror_filters_signal():
    """A predict() RuntimeError (stale/drift block) must filter, not degrade."""
    ml = MagicMock()
    ml.predict.side_effect = RuntimeError("model stale: 9 days > 7")
    eng = _engine(ml)

    out = await eng._phase2_ml(_ctx(), {"confidence": 0.99, "direction": "BUY"}, _result())

    assert out is None  # signal filtered, NOT traded on base confidence


@pytest.mark.asyncio
async def test_real_dict_prediction_confidence_used():
    """A real (non-fallback) dict prediction's calibrated confidence is used —
    from a model with measured skill.

    This used to pass for ANY model: Phase 2 replaced the strategy confidence
    with the model's unconditionally, a weight of 1 by fiat. An unskilled model
    may now only lower it (tests/unit/test_component_skill_weighting.py
    ``test_phase2_an_unskilled_model_cannot_raise_confidence``), so the skill
    weight is held open here to test the dict-reading path itself.
    """
    from ml.component_skill import ComponentWeight

    ml = MagicMock()
    ml.predict.return_value = {"confidence": 0.91, "probability": 0.88, "fallback": False}
    eng = _engine(ml)
    eng._ml_skill = lambda: ComponentWeight("model", 0.1, True, "skilled")
    res = _result()

    out = await eng._phase2_ml(_ctx(), {"confidence": 0.10, "direction": "BUY"}, res)

    assert out == pytest.approx(0.91)
    assert res.ml_probability == pytest.approx(0.91)


@pytest.mark.asyncio
async def test_fallback_prediction_preserves_base_confidence():
    """On a deterministic fallback, base confidence is kept (not zeroed)."""
    ml = MagicMock()
    ml.predict.return_value = {"confidence": 0.0, "probability": 0.5, "fallback": True}
    eng = _engine(ml)

    out = await eng._phase2_ml(_ctx(), {"confidence": 0.80, "direction": "BUY"}, _result())

    assert out == pytest.approx(0.80)  # base confidence preserved


@pytest.mark.asyncio
def test_no_consensus_is_recorded_as_abstention():
    """The authoritative engine records why it safely abstained."""
    eng = _engine(None)
    eng._brain.analyze_joint.return_value = {
        "consensus_reached": False,
        "reason": "conflicting strategies",
    }
    result = _result()

    assert eng._phase1_signal(_ctx(), result) is None
    assert result.abstained is True
    assert result.abstention_reason == "no_consensus: conflicting strategies"


@pytest.mark.asyncio
async def test_low_real_confidence_filters():
    """A real prediction below the ML threshold filters the signal."""
    ml = MagicMock()
    ml.predict.return_value = {"confidence": 0.05, "fallback": False}
    eng = _engine(ml)
    res = _result()

    out = await eng._phase2_ml(_ctx(), {"confidence": 0.99, "direction": "BUY"}, res)

    assert out is None
    assert res.ml_probability == pytest.approx(0.05)


def test_phase_store_probability_conversion_for_buy_signal():
    from core.decision.HOPEFXDecisionEngine import (
        _direction_confidence_to_p_up,
        _p_up_to_direction_confidence,
    )

    p_up = _direction_confidence_to_p_up(0.80, "BUY")
    assert p_up == pytest.approx(0.80)
    assert _p_up_to_direction_confidence(p_up, "BUY") == pytest.approx(0.80)


def test_phase_store_probability_conversion_for_sell_signal():
    from core.decision.HOPEFXDecisionEngine import (
        _direction_confidence_to_p_up,
        _p_up_to_direction_confidence,
    )

    p_up = _direction_confidence_to_p_up(0.80, "SELL")
    assert p_up == pytest.approx(0.20)
    assert _p_up_to_direction_confidence(p_up, "SELL") == pytest.approx(0.80)


def test_phase_store_round_trip_refuses_unknown_direction():
    from core.decision.HOPEFXDecisionEngine import _direction_confidence_to_p_up

    with pytest.raises(ValueError, match="direction"):
        _direction_confidence_to_p_up(0.75, "SIDEWAYS")


@pytest.mark.asyncio
async def test_phase2_passes_sell_confidence_to_stores_as_p_up(monkeypatch):
    from core.decision.HOPEFXDecisionEngine import (
        DecisionContext,
        DecisionResult,
        DecisionPhase,
        DecisionOutcome,
        HOPEFXDecisionEngine,
    )

    eng = HOPEFXDecisionEngine(MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock())
    seen = {}

    def store_chain(p_up, ctx):
        seen["p_up"] = p_up
        return 0.30

    eng._apply_phase_stores = store_chain
    result = DecisionResult(
        decision_id="test",
        symbol="XAUUSD",
        timestamp=DecisionContext(symbol="XAUUSD", data={}).timestamp,
        phase_reached=DecisionPhase.ML_ENRICHMENT,
        outcome=DecisionOutcome.NO_SIGNAL,
    )
    ctx = DecisionContext(symbol="XAUUSD", data={"close": 2000.0})

    confidence = await eng._phase2_ml(
        ctx,
        {"confidence": 0.80, "direction": "SELL", "signal": MagicMock()},
        result,
    )

    assert seen["p_up"] == pytest.approx(0.20)
    assert confidence == pytest.approx(0.70)
