"""Contract tests for charting/nuclear_explainability.py.

The engine turns one nuclear decision into the summary, feature scores, trace,
narrative and advice that the chart shows to an operator. It is reached from
NuclearAIChartEngine (inject_news_event and the snapshot path), which
connect_to_life.py and api/nuclear.py use. It had no tests.

Expected values below are worked by hand from the formulas in the module, not
read back from the code under test.
"""

from __future__ import annotations

import json

import pytest

from charting.nuclear_explainability import (
    NuclearExplainabilityEngine,
    get_explainer,
)


@pytest.fixture
def engine() -> NuclearExplainabilityEngine:
    return NuclearExplainabilityEngine()


def _meta(**overrides) -> dict:
    meta = {
        "matched_terms": [
            {"term": "invasion", "category": "military", "weight": 3.0, "count": 2, "contribution": 2.0},
            {"term": "nuke", "category": "nuclear", "weight": 5.0, "count": 1, "contribution": 3.0},
        ],
        "category_scores": {"military": 4.0, "nuclear": 6.0},
        "base_score": 4.0,
        "vol_factor": 1.5,
        "sentiment_factor": 0.5,
        "confidence": 0.8,
    }
    meta.update(overrides)
    return meta


# ── explain: the decision as a whole ──────────────────────────────────────────


def test_nuclear_decision_summary_names_the_agent_label_and_confidence(engine):
    result = engine.explain(
        severity=9,
        action="nuclear_mode",
        rl_action=3,
        rl_loaded=True,
        meta=_meta(),
        risk_data={"current_exposure": 0.2},
        price=2650.0,
    )
    assert result.rl_action_label == "NUCLEAR"
    assert result.summary == ("RL agent (PPO) triggered NUCLEAR with 80% confidence (severity 9/10) → nuclear mode.")


def test_summary_falls_back_to_rule_based_when_the_rl_model_is_not_loaded(engine):
    result = engine.explain(severity=5, action="pause_new_entries", rl_action=1, rl_loaded=False, meta=_meta())
    assert result.summary.startswith("rule-based system triggered PAUSE")
    assert result.rl_action_label == "PAUSE"


def test_an_unknown_rl_action_index_is_labelled_normal(engine):
    result = engine.explain(severity=2, action="normal", rl_action=7, rl_loaded=True, meta=_meta())
    assert result.rl_action_label == "NORMAL"


def test_decision_trace_has_seven_numbered_steps_ending_in_the_decision(engine):
    result = engine.explain(severity=9, action="nuclear_mode", rl_action=3, rl_loaded=True, meta=_meta())
    assert len(result.decision_trace) == 7
    assert [line[:3] for line in result.decision_trace] == ["[1]", "[2]", "[3]", "[4]", "[5]", "[6]", "[7]"]
    assert result.decision_trace[-1] == "[7] DECISION: Full liquidation + trading halt activated."


def test_trace_names_the_highest_weight_keyword_by_contribution(engine):
    result = engine.explain(severity=9, action="nuclear_mode", rl_action=3, rl_loaded=True, meta=_meta())
    assert '"nuke"' in result.decision_trace[1]
    assert "category=nuclear" in result.decision_trace[1]


def test_trace_reports_no_amplifiers_when_vol_is_normal_and_sentiment_neutral(engine):
    meta = _meta(vol_factor=1.0, sentiment_factor=0.0)
    result = engine.explain(severity=4, action="normal", rl_action=0, rl_loaded=False, meta=meta)
    assert result.decision_trace[2] == "[3] No amplifiers active (normal vol + neutral sentiment)."
    assert "rule-based fallback" in result.decision_trace[4]


def test_trace_lists_active_amplifiers(engine):
    result = engine.explain(severity=8, action="hedge_mode", rl_action=2, rl_loaded=True, meta=_meta())
    assert "volatility ×1.50" in result.decision_trace[2]
    assert "negative sentiment +0.50" in result.decision_trace[2]


def test_unknown_action_is_passed_through_and_has_no_advice(engine):
    result = engine.explain(severity=3, action="mystery_mode", rl_action=0, rl_loaded=True, meta=_meta())
    assert result.action_advice == ""
    assert result.decision_trace[-1] == "[7] DECISION: mystery_mode"


def test_known_actions_each_have_operator_advice(engine):
    for action in ("nuclear_mode", "hedge_mode", "pause_new_entries", "normal"):
        result = engine.explain(severity=5, action=action, rl_action=0, rl_loaded=True, meta=_meta())
        assert result.action_advice, action


def test_empty_meta_still_produces_a_complete_result(engine):
    result = engine.explain(severity=0, action="normal", rl_action=0, rl_loaded=False, meta={})
    assert result.feature_scores == []
    assert result.historical_analog is None
    assert result.confidence_breakdown["overall_confidence"] == 0.0


# ── severity-dependent narrative and analogue ─────────────────────────────────


@pytest.mark.parametrize(
    ("severity", "prefix"),
    [
        (9, "CRITICAL geopolitical event"),
        (7, "HIGH geopolitical risk"),
        (5, "ELEVATED geopolitical noise"),
        (0, "Normal conditions"),
    ],
)
def test_narrative_tier_follows_severity(engine, severity, prefix):
    result = engine.explain(severity=severity, action="normal", rl_action=0, rl_loaded=True, meta={})
    assert result.risk_narrative.startswith(prefix)


def test_narrative_reports_exposure_and_cvar_as_percentages(engine):
    result = engine.explain(
        severity=9,
        action="nuclear_mode",
        rl_action=3,
        rl_loaded=True,
        meta={},
        risk_data={"current_exposure": 0.25, "cvar_95": 0.031},
    )
    assert "(25.0%)" in result.risk_narrative
    assert "CVaR-95 is 3.10%" in result.risk_narrative


@pytest.mark.parametrize(
    ("severity", "event"),
    [
        (10, "2022 Russia-Ukraine"),
        (9, "2003 Iraq War"),
        (8, "2019 Iran-US"),
        (7, "2022 Taiwan Strait"),
        (6, "2023 Middle East"),
        (5, "Elevated geopolitical noise"),
    ],
)
def test_historical_analogue_is_the_highest_threshold_met(engine, severity, event):
    result = engine.explain(severity=severity, action="normal", rl_action=0, rl_loaded=True, meta={})
    assert result.historical_analog is not None
    assert result.historical_analog.startswith(event)


def test_no_historical_analogue_below_severity_five(engine):
    result = engine.explain(severity=4, action="normal", rl_action=0, rl_loaded=True, meta={})
    assert result.historical_analog is None


# ── feature scores ────────────────────────────────────────────────────────────


def test_keyword_features_are_ranked_by_contribution_over_the_total(engine):
    # total = base*vol + sentiment = 4*1.5 + 0.5 = 6.5
    result = engine.explain(severity=8, action="hedge_mode", rl_action=2, rl_loaded=True, meta=_meta())
    by_name = {f.name: f for f in result.feature_scores}
    assert by_name['keyword: "nuke"'].importance == pytest.approx(3.0 / 6.5, abs=1e-4)
    assert by_name['keyword: "invasion"'].importance == pytest.approx(2.0 / 6.5, abs=1e-4)
    assert by_name['keyword: "nuke"'].direction == "bearish"


def test_feature_scores_are_sorted_by_importance_descending(engine):
    result = engine.explain(
        severity=8,
        action="hedge_mode",
        rl_action=2,
        rl_loaded=True,
        meta=_meta(),
        risk_data={"current_exposure": 0.5},
    )
    importances = [f.importance for f in result.feature_scores]
    assert importances == sorted(importances, reverse=True)
    names = {f.name for f in result.feature_scores}
    assert {"volatility_amplifier", "sentiment_penalty", "portfolio_exposure"} <= names


def test_only_the_top_five_keywords_become_features(engine):
    terms = [
        {"term": f"t{i}", "category": "c", "weight": 1.0, "count": 1, "contribution": float(i)} for i in range(1, 9)
    ]
    result = engine.explain(severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(matched_terms=terms))
    keyword_features = [f for f in result.feature_scores if f.name.startswith("keyword:")]
    assert len(keyword_features) == 5
    assert {f.value for f in keyword_features} == {4.0, 5.0, 6.0, 7.0, 8.0}


def test_volatility_feature_is_absent_when_vol_is_not_elevated(engine):
    result = engine.explain(severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(vol_factor=1.0))
    assert "volatility_amplifier" not in {f.name for f in result.feature_scores}


def test_sentiment_feature_is_absent_when_sentiment_is_not_negative(engine):
    result = engine.explain(severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(sentiment_factor=0.0))
    assert "sentiment_penalty" not in {f.name for f in result.feature_scores}


def test_portfolio_exposure_feature_needs_more_than_thirty_percent(engine):
    absent = engine.explain(
        severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(), risk_data={"current_exposure": 0.3}
    )
    assert "portfolio_exposure" not in {f.name for f in absent.feature_scores}

    present = engine.explain(
        severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(), risk_data={"current_exposure": 0.5}
    )
    exposure = next(f for f in present.feature_scores if f.name == "portfolio_exposure")
    # importance = min(0.2, exposure * 0.3) = min(0.2, 0.15)
    assert exposure.importance == pytest.approx(0.15)


def test_portfolio_exposure_importance_is_capped_at_point_two(engine):
    result = engine.explain(
        severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(), risk_data={"current_exposure": 1.0}
    )
    exposure = next(f for f in result.feature_scores if f.name == "portfolio_exposure")
    assert exposure.importance == pytest.approx(0.2)


# ── confidence breakdown ──────────────────────────────────────────────────────


def test_confidence_breakdown_components(engine):
    # base 4.0 -> 0.4; vol 1.5 -> 0.5; sentiment 0.5 -> 0.5/0.5 = 1.0;
    # 2 categories -> 2/4 = 0.5; confidence 0.8
    result = engine.explain(severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta())
    breakdown = result.confidence_breakdown
    assert breakdown["wordmap_keyword_score"] == pytest.approx(0.4)
    assert breakdown["volatility_amplifier"] == pytest.approx(0.5)
    assert breakdown["sentiment_penalty"] == pytest.approx(1.0)
    assert breakdown["category_coverage"] == pytest.approx(0.5)
    assert breakdown["overall_confidence"] == pytest.approx(0.8)


def test_category_coverage_is_capped_at_one(engine):
    scores = {f"c{i}": 1.0 for i in range(9)}
    result = engine.explain(
        severity=5, action="normal", rl_action=0, rl_loaded=True, meta=_meta(category_scores=scores)
    )
    assert result.confidence_breakdown["category_coverage"] == 1.0


# ── serialisation and singleton ───────────────────────────────────────────────


def test_explain_to_dict_is_json_serialisable_and_matches_explain(engine):
    kwargs = dict(
        severity=9,
        action="nuclear_mode",
        rl_action=3,
        rl_loaded=True,
        meta=_meta(),
        risk_data={"current_exposure": 0.4, "cvar_95": 0.02},
        price=2650.0,
    )
    as_dict = engine.explain_to_dict(**kwargs)
    result = engine.explain(**kwargs)

    json.dumps(as_dict)  # must not raise
    assert as_dict["summary"] == result.summary
    assert as_dict["decision_trace"] == result.decision_trace
    assert as_dict["historical_analog"] == result.historical_analog
    assert as_dict["rl_action_label"] == "NUCLEAR"
    assert [f["name"] for f in as_dict["feature_scores"]] == [f.name for f in result.feature_scores]
    assert set(as_dict) == {
        "summary",
        "feature_scores",
        "decision_trace",
        "risk_narrative",
        "action_advice",
        "confidence_breakdown",
        "severity",
        "action",
        "rl_action_label",
        "historical_analog",
    }


def test_get_explainer_returns_one_shared_instance():
    assert get_explainer() is get_explainer()
    assert isinstance(get_explainer(), NuclearExplainabilityEngine)
