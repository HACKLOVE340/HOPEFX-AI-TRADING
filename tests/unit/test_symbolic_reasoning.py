"""Tests for the symbolic reasoning module (ai/reasoning)."""

from __future__ import annotations

import pytest

from ai.reasoning import (
    Fact,
    FactBase,
    Rule,
    all_different,
    all_equal,
    custom,
    equals_value,
    forward_chain,
    in_range,
    prove,
    unify,
    violated_constraints,
)

pytestmark = pytest.mark.unit


def P(*a):
    return Fact("parent", a)


def A(*a):
    return Fact("ancestor", a)


ANC_RULES = [
    Rule("base", (P("?x", "?y"),), A("?x", "?y")),
    Rule("step", (P("?x", "?y"), A("?y", "?z")), A("?x", "?z")),
]


def _family() -> FactBase:
    fb = FactBase()
    for a, b in [("ann", "bob"), ("bob", "cy"), ("cy", "di")]:
        fb.assert_fact(P(a, b))
    return fb


def test_unification_binds_and_rejects():
    assert unify(P("?x", "bob"), P("ann", "bob")) == {"?x": "ann"}
    assert unify(P("?x", "?x"), P("ann", "bob")) is None
    assert unify(P("?x", "?y"), P("?y", "a")) is not None
    assert unify(P("a"), Fact("other", ("a",))) is None
    assert unify(P("a", "b"), P("a")) is None
    assert unify(Fact("f", (True,)), Fact("f", (1,))) is None


def test_query_with_variables_and_ground_assertion():
    fb = _family()
    assert {b["?c"] for b in fb.query(P("bob", "?c"))} == {"cy"}
    assert len(fb.query(P("?a", "?b"))) == 3
    with pytest.raises(ValueError):
        fb.assert_fact(P("?x", "y"))
    assert fb.assert_fact(P("ann", "bob")) is False


def test_forward_chaining_reaches_fixpoint_with_explanations():
    fb = _family()
    res = forward_chain(fb, ANC_RULES)
    assert res.reached_fixpoint
    assert A("ann", "di") in fb
    assert len(fb.query(A("?x", "?y"))) == 6
    d = fb.derivation(A("ann", "cy"))
    assert d is not None and d.rule_id == "step"
    assert P("ann", "bob") in d.supports and A("bob", "cy") in d.supports
    assert fb.derivation(P("ann", "bob")) is None  # base fact


def test_cycle_terminates_in_forward_and_backward():
    fb = FactBase()
    fb.assert_fact(Fact("edge", ("a", "b")))
    fb.assert_fact(Fact("edge", ("b", "a")))
    rules = [
        Rule("e", (Fact("edge", ("?x", "?y")),), Fact("reach", ("?x", "?y"))),
        Rule(
            "t",
            (Fact("edge", ("?x", "?y")), Fact("reach", ("?y", "?z"))),
            Fact("reach", ("?x", "?z")),
        ),
        Rule("loop", (Fact("reach", ("?x", "?y")),), Fact("reach", ("?x", "?y"))),
    ]
    res = forward_chain(fb, rules)
    assert res.reached_fixpoint
    assert len(fb.query(Fact("reach", ("?a", "?b")))) == 4
    # backward: unprovable goal under a cyclic graph must still terminate
    assert prove(Fact("reach", ("a", "zzz")), fb, rules) is None
    assert prove(Fact("reach", ("a", "a")), fb, rules) is not None


def test_caps_report_no_fixpoint():
    one_pass = forward_chain(_family(), ANC_RULES, max_iterations=1)
    assert one_pass.iterations == 1
    capped = forward_chain(_family(), ANC_RULES, max_facts=4)
    assert capped.reached_fixpoint is False


def test_unsafe_rule_rejected():
    with pytest.raises(ValueError):
        Rule("bad", (P("?x", "?y"),), A("?x", "?free"))


def test_proof_tree_content():
    fb = _family()
    proof = prove(A("ann", "cy"), fb, ANC_RULES)
    assert proof is not None
    assert proof.fact == A("ann", "cy") and proof.rule_id == "step"
    assert proof.rules_used() == ["step", "base"]
    assert set(proof.leaves()) == {P("ann", "bob"), P("bob", "cy")}
    assert "[by step]" in proof.render() and "[given]" in proof.render()
    assert prove(A("di", "ann"), fb, ANC_RULES) is None


def test_prove_with_variables_resolves_bindings():
    proof = prove(A("ann", "?who"), _family(), ANC_RULES)
    assert proof is not None
    assert proof.fact.args[0] == "ann" and not proof.fact.args[1].startswith("?")


def test_prove_given_fact_has_no_rule():
    proof = prove(P("ann", "bob"), _family(), ANC_RULES)
    assert proof is not None and proof.rule_id is None and proof.children == ()


def test_retract_invalidates_derived_facts():
    fb = _family()
    forward_chain(fb, ANC_RULES)
    assert A("ann", "di") in fb
    assert fb.retract(P("bob", "cy")) is True
    assert fb.derived_facts() == []  # conservative TMS: all derived dropped
    assert A("ann", "di") not in fb
    forward_chain(fb, ANC_RULES)
    assert A("ann", "di") not in fb and A("ann", "bob") in fb
    assert fb.retract(P("nobody", "x")) is False


def test_asserting_derived_fact_promotes_to_base():
    fb = _family()
    forward_chain(fb, ANC_RULES)
    fb.assert_fact(A("ann", "bob"))
    assert fb.is_base(A("ann", "bob")) and fb.derivation(A("ann", "bob")) is None


def test_constraint_violations_by_name():
    cons = [
        all_different("distinct", ["a", "b", "c"]),
        in_range("a_range", "a", 0, 10),
        all_equal("b_eq_c", ["b", "c"]),
        equals_value("c_is_5", "c", 5),
        custom("sum_lt_20", ["a", "b"], lambda x: x["a"] + x["b"] < 20),
    ]
    assert violated_constraints({"a": 1, "b": 5, "c": 5}, cons) == ["distinct"]
    assert violated_constraints({"a": 11, "b": 9, "c": 4}, cons) == [
        "a_range",
        "b_eq_c",
        "c_is_5",
        "sum_lt_20",
    ]
    ok = [in_range("r", "a", 0, 1), equals_value("e", "b", 2)]
    assert violated_constraints({"a": 0.5, "b": 2}, ok) == []


def test_constraints_fail_closed():
    cons = [in_range("r", "x", 0, 1), custom("boom", ["x"], lambda a: 1 / 0)]
    assert violated_constraints({}, cons) == ["r", "boom"]
    assert violated_constraints({"x": 0.5}, cons) == ["boom"]
