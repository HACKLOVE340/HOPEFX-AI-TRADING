"""A model-disagreement veto records no measured probability.

Before this gate, a veto by an opposing model wrote ``ml_probability = 0.0``,
which reads as a measured zero-probability from the model. The veto must
record the probability as absent (``None``) — AGENTS.md Rule 2.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from core.decision.HOPEFXDecisionEngine import (
    DecisionContext,
    DecisionOutcome,
    DecisionPhase,
    DecisionResult,
    HOPEFXDecisionEngine,
)
from ml.component_skill import ComponentWeight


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
    eng.__dict__["_build_ohlcv_df"] = lambda data: MagicMock()
    eng.__dict__["_apply_phase_stores"] = lambda prob, ctx: prob
    eng.__dict__["_ml_skill"] = lambda: ComponentWeight("model", 0.1, True, "skilled")
    return eng


def _result() -> DecisionResult:
    import datetime as _dt

    return DecisionResult(
        decision_id="veto-test",
        symbol="XAUUSD",
        timestamp=_dt.datetime.now(_dt.timezone.utc),
        phase_reached=DecisionPhase.ML_ENRICHMENT,
        outcome=DecisionOutcome.NO_SIGNAL,
    )


@pytest.mark.asyncio
async def test_model_disagreement_veto_records_absent_probability_not_zero():
    ml = MagicMock()
    ml.predict.return_value = {"direction": "SELL", "confidence": 0.80, "fallback": False}
    eng = _engine(ml)
    res = _result()
    ctx = DecisionContext(symbol="XAUUSD", data={})

    out = await eng._phase2_ml(ctx, {"confidence": 0.90, "direction": "BUY"}, res)

    assert out is None
    assert res.abstained is True
    assert res.abstention_reason.startswith("ml_disagrees:")
    # The veto has no measured probability. It must be None, never a fabricated 0.0.
    assert res.ml_probability is None


@pytest.mark.asyncio
async def test_agreeing_model_does_not_trigger_the_absent_probability_veto():
    ml = MagicMock()
    ml.predict.return_value = {"direction": "BUY", "confidence": 0.85, "fallback": False}
    eng = _engine(ml)
    res = _result()
    ctx = DecisionContext(symbol="XAUUSD", data={})

    out = await eng._phase2_ml(ctx, {"confidence": 0.90, "direction": "BUY"}, res)

    assert out is not None
    assert res.abstained is False
    assert res.ml_probability == pytest.approx(out)
