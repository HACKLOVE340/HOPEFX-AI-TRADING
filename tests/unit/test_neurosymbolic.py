"""Domain 20: rule-constrained decisions, learned soft-rule weights, explanations."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest

from ai.neurosymbolic import (
    HardRule,
    LogisticCombiner,
    SoftRule,
    constrained_decision,
    explain,
    rule_features,
)
from ai.reasoning import Fact, FactBase, Rule

RULES = [
    Rule("r_blackout", (Fact("event", ("?x", "blackout")),), Fact("blocked", ("?x",))),
    Rule("r_trend", (Fact("signal", ("?x", "trend_up")),), Fact("supports", ("?x", "trend"))),
]
HARD = [HardRule("H1", Fact("blocked", ("item",)), "blackout window")]
SOFT = [
    SoftRule("S_trend", Fact("supports", ("item", "trend"))),
    SoftRule("S_vol", Fact("signal", ("item", "high_vol"))),
    SoftRule("S_news", Fact("signal", ("item", "news"))),
]


def _fb(*facts: Fact) -> FactBase:
    fb = FactBase()
    for f in facts:
        fb.assert_fact(f)
    return fb


def test_hard_rule_overrides_confident_model_score_and_records_proof():
    fb = _fb(Fact("event", ("item", "blackout")))
    d = constrained_decision(0.99, fb, RULES, HARD, threshold=0.5)
    assert not d.accepted
    assert d.violated == ("H1",)
    (fired,) = d.fired
    assert fired.kind == "hard" and fired.proof.rules_used() == ["r_blackout"]
    assert "blackout" in fired.render()


def test_model_score_accepted_without_violation_and_soft_rules_fire():
    fb = _fb(Fact("signal", ("item", "trend_up")))
    d = constrained_decision(0.8, fb, RULES, HARD, soft_rules=SOFT)
    assert d.accepted and d.violated == ()
    assert [f.rule_id for f in d.fired] == ["S_trend"]
    assert not constrained_decision(0.3, fb, RULES, HARD).accepted


@pytest.mark.parametrize("bad", [float("nan"), 1.5, -0.1, True])
def test_invalid_probability_refused(bad):
    with pytest.raises(ValueError):
        constrained_decision(bad, FactBase(), RULES, HARD)


def test_learned_rule_weights_recover_generating_weights():
    rng = np.random.default_rng(20)
    n = 6000
    true_w = np.array([1.2, 1.5, -2.0, 0.8])  # model_score, S_trend, S_vol, S_news
    true_b = -0.6
    score = rng.normal(size=n)
    bits = rng.random((n, 3)) < 0.4
    fbs = []
    for b in bits:
        facts = []
        if b[0]:
            facts.append(Fact("signal", ("item", "trend_up")))
        if b[1]:
            facts.append(Fact("signal", ("item", "high_vol")))
        if b[2]:
            facts.append(Fact("signal", ("item", "news")))
        fbs.append(_fb(*facts))
    feats = rule_features(fbs, RULES, SOFT)
    assert np.array_equal(feats, bits.astype(float))  # features come from proofs, not the bits
    X = np.column_stack([score, feats])
    y = (rng.random(n) < 1 / (1 + np.exp(-(X @ true_w + true_b)))).astype(float)
    comb = LogisticCombiner().fit(X, y, ["model_score", "S_trend", "S_vol", "S_news"])
    assert comb.converged_
    np.testing.assert_allclose(comb.coef_, true_w, atol=0.2)
    assert abs(comb.intercept_ - true_b) < 0.2

    fb = fbs[int(np.argmax(bits[:, 0]))]
    exp = explain(comb, X[int(np.argmax(bits[:, 0]))], facts=fb, rules=RULES, soft_rules=SOFT, top_k=2)
    assert len(exp.top_contributions) == 2
    assert abs(exp.top_contributions[0].contribution) >= abs(exp.top_contributions[1].contribution)
    assert "S_trend" in [p.rule_id for p in exp.proofs]
    assert "contribution=" in exp.render()


def test_combiner_rejects_bad_input():
    with pytest.raises(ValueError):
        LogisticCombiner().fit(np.zeros((3, 1)), np.zeros(3))
    with pytest.raises(RuntimeError):
        LogisticCombiner().predict_proba(np.zeros((1, 1)))


def test_not_wired_into_trading():
    banned = ("execution", "brokers", "risk", "backtesting", "strategy", "strategies", "core")
    for p in Path("ai/neurosymbolic").glob("*.py"):
        for node in ast.walk(ast.parse(p.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in banned, p
            if isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] not in banned for a in node.names), p
