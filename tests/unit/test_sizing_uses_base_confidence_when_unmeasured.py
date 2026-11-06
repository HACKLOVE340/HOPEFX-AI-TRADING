"""Sizing probability when the ML model has no measured probability.

Owner decision (2026-10-22): when ML gives no measured probability, the trade
continues on base strategy confidence. An unmeasured model is absent (None),
never a fabricated 0.0 that sizes the trade to the floor (AGENTS.md Rule 2).
Explicit ML refusals and disagreement vetoes still stop the trade elsewhere.
"""

from __future__ import annotations

import datetime as _dt

import pytest

from core.decision.HOPEFXDecisionEngine import (
    DecisionOutcome,
    DecisionPhase,
    DecisionResult,
    HOPEFXDecisionEngine,
)


def _result(**overrides) -> DecisionResult:
    values = dict(
        decision_id="sizing-test",
        symbol="XAUUSD",
        timestamp=_dt.datetime.now(_dt.timezone.utc),
        phase_reached=DecisionPhase.ML_ENRICHMENT,
        outcome=DecisionOutcome.NO_SIGNAL,
    )
    values.update(overrides)
    return DecisionResult(**values)


def test_an_unmeasured_ml_probability_is_absent_by_default():
    assert _result().ml_probability is None


def test_unmeasured_ml_sizes_on_base_confidence_not_zero():
    result = _result(base_confidence=0.80)
    assert HOPEFXDecisionEngine._sizing_probability(result) == pytest.approx(0.80)


def test_a_measured_ml_probability_is_used_as_is():
    result = _result(base_confidence=0.80, ml_probability=0.35)
    assert HOPEFXDecisionEngine._sizing_probability(result) == pytest.approx(0.35)


def test_a_measured_zero_is_kept_and_not_replaced_by_base_confidence():
    # A real measured 0.0 is information; only an absent value falls back.
    result = _result(base_confidence=0.80, ml_probability=0.0)
    assert HOPEFXDecisionEngine._sizing_probability(result) == pytest.approx(0.0)
