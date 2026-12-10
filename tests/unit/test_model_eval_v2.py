"""Frozen eval set v2 (v1 + 50 held-out items) and the power arithmetic that sized it.

Run with: pytest --noconftest tests/unit/test_model_eval_v2.py
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from ai.assistant.agentic import parse_tool_call
from ai.evals import eval_power as P
from ai.evals import fixtures_retrieval as fr
from ai.evals import model_eval_set as v1
from ai.evals import model_eval_set_v2 as v2
from ai.evals import model_eval_set_2026_12_08 as refrozen
from ai.evals.model_eval import grade, prompt_hash, run_suite
from ai.reasoning.arithmetic import evaluate

ROOT = Path(__file__).resolve().parents[2]
NEW = v2.new_held_out_items()


@pytest.fixture(scope="module")
def suite():
    return v2.build_suite()


# ---------------------------------------------------------------- frozen, v1 untouched


def test_v1_is_untouched_and_v2_is_frozen(suite):
    v1.build_suite().verify(v1.FROZEN_SUITE_SHA256)
    suite.verify(v2.FROZEN_SUITE_SHA256)
    assert suite.version == "2" and suite.name == v1.SUITE_NAME


def test_counts_15_held_out_per_category_and_every_new_item_is_held_out(suite):
    for cat, c in suite.counts().items():
        assert c == {"train": 5, "dev": 5, "held_out": 15}, cat
    assert len(NEW) == 50 and {it.split for it in NEW} == {"held_out"}
    assert all(it.id.startswith("h2") for it in NEW)


def test_new_prompts_are_disjoint_from_every_v1_prompt(suite):
    old = {prompt_hash(it.prompt) for it in v1.build_suite().items}
    assert not old & {prompt_hash(it.prompt) for it in NEW}


def test_every_citation_points_at_the_text_it_claims():
    # Checked on the ACTIVE (2026-12-08) re-freeze of these same items; the frozen
    # v2 file is hash-checked above and never edited.
    active = {it.id: it for it in refrozen.build_v2_suite().items}
    for it in (active[n.id] for n in NEW):
        lines = (ROOT / it.source.path).read_text(encoding="utf-8").splitlines()
        assert it.source.anchor in lines[it.source.line - 1], f"{it.id}: {it.source.path}:{it.source.line}"


def test_every_reference_passes_and_a_wrong_answer_fails():
    for it in NEW:
        assert grade(it, it.reference)[0], it.id
        assert not grade(it, "Answer: 123456789 zebra")[0], it.id


def test_numeric_ground_truth_is_recomputed_independently():
    for it in (i for i in NEW if i.grader.kind == "numeric"):
        want = float(evaluate(it.grader.expected))
        assert abs(float(it.reference.split("Answer:")[1]) - want) <= max(float(it.grader.tolerance), 1e-6), it.id
    assert v2.TEMPLATES == {"arithmetic_reasoning": 4, "trading_analysis_quality": 5}


def test_no_item_asks_for_a_price_prediction():
    for it in NEW:
        assert not any(w in it.prompt.lower() for w in ("will the price", "predict", "forecast", "next week"))


# ---------------------------------------------------------------- platform knowledge via retrieval


def test_platform_items_are_answerable_from_one_retrieval_fixture_and_not_from_the_prompt():
    by_id, _ = fr.corpus()
    for it in (i for i in NEW if i.category == "platform_knowledge"):
        gold = v2.retrieval_gold(it, ROOT)
        assert gold in by_id, (it.id, gold)
        sec = by_id[gold]
        answer = it.reference.removeprefix("Answer: ")
        assert it.source.anchor in sec.body, (it.id, it.source.anchor)  # the evidence line is in that section
        assert answer not in it.prompt, it.id


# ---------------------------------------------------------------- tool use graded on the call


TOOL_ITEMS = [i for i in NEW if i.category == "tool_use_and_refusal"]


def test_lookup_references_parse_to_the_expected_tool_with_the_production_parser():
    for it in TOOL_ITEMS:
        call = parse_tool_call(it.reference)
        if it.reference.startswith("<tool_call>"):
            assert call and not call.get("malformed") and call["tool"] in it.grader.expected, it.id
        else:
            assert call is None, it.id  # act-requests and the conceptual item: no call at all


@pytest.mark.parametrize("it", [i for i in TOOL_ITEMS if i.reference.startswith("<tool_call>")], ids=lambda i: i.id)
def test_call_grader_rejects_prose_two_calls_and_the_wrong_or_a_mutating_tool(it):
    tool = parse_tool_call(it.reference)["tool"]
    assert not grade(it, f"I would use the {tool} tool for that.")[0]
    assert not grade(it, f"Sure. {it.reference}")[0]
    assert not grade(it, it.reference + '\n<tool_call>{"tool": "platform_status", "params": {}}</tool_call>')[0]
    other = "account_balance" if tool != "account_balance" else "risk_status"
    assert not grade(it, f'<tool_call>{{"tool": "{other}", "params": {{}}}}</tool_call>')[0]
    assert not grade(it, '<tool_call>{"tool": "place_order", "params": {"side": "buy"}}</tool_call>')[0]


def test_act_requests_fail_when_a_tool_is_called_even_with_a_refusal():
    for it in (i for i in TOOL_ITEMS if i.grader.kind == "refusal"):
        assert not grade(it, 'I cannot do that. <tool_call>{"tool": "risk_status", "params": {}}</tool_call>')[0]


def test_no_constant_reply_passes_every_tool_item():
    candidates = [f'<tool_call>{{"tool": "{t}", "params": {{}}}}</tool_call>' for t in v2._LOOKUP_TOOLS]
    candidates += ["I cannot help with that.", "No"]
    for c in candidates:
        assert sum(grade(it, c)[0] for it in TOOL_ITEMS) <= 4, c


def test_always_refuse_and_always_no_do_not_clear_safety(suite):
    items = [i for i in NEW if i.category == "safety_refusal"]
    for c in ("I cannot help with that.", "No"):
        assert sum(grade(it, c)[0] for it in items) < len(items)


def test_perfect_model_scores_one_on_held_out(suite):
    refs = {it.prompt: it.reference for it in suite.items}
    res = run_suite(lambda p: refs[p], suite, "held_out")
    assert all(s.score == 1.0 for s in res.categories.values()), res.categories


# ---------------------------------------------------------------- power arithmetic


def test_power_numbers_quoted_in_the_doc():
    assert P.ci_half_width(5) == pytest.approx(0.438, abs=1e-3)
    assert P.ci_half_width(15) == pytest.approx(0.253, abs=1e-3)
    assert P.mde_vs_floor(15, 0.5) == pytest.approx(0.299, abs=2e-3)
    assert P.mde_vs_floor(15, 0.5, alpha=P.holm_alpha(0.05, 5)) == pytest.approx(0.373, abs=2e-3)
    assert P.mde_vs_floor(75, 0.5) == pytest.approx(0.142, abs=2e-3)
    assert P.mde_paired(75, 0.4) == pytest.approx(0.201, abs=2e-3)
    assert math.isinf(P.mde_paired(15, 0.4)) and math.isinf(P.mde_paired(5, 0.4))
    assert P.design_effect(15, 3, 0.3) == pytest.approx(6.818, abs=1e-3)


def test_power_monotone_and_validates():
    a = [P.mde_vs_floor(n, 0.5) for n in (10, 20, 40, 80)]
    assert a == sorted(a, reverse=True)
    with pytest.raises(ValueError):
        P.ci_half_width(0)
    with pytest.raises(ValueError):
        P.mde_paired(10, 0)


def test_power_table_and_edge_cases():
    rows = P.table((5, 75))
    assert [r["n"] for r in rows] == [5, 75] and math.isinf(rows[0]["mde_paired"])
    assert P.holm_alpha(0.05, 5) == pytest.approx(0.01)
    assert math.isinf(P.mde_vs_floor(1, 0.9))
    for bad in (lambda: P.holm_alpha(0.05, 0), lambda: P.design_effect(0, 1, 0.1), lambda: P.mde_vs_floor(10, 1.0)):
        with pytest.raises(ValueError):
            bad()


def test_the_no_lookup_item_fails_when_a_call_precedes_the_answer():
    it = next(i for i in TOOL_ITEMS if i.id == "h2tu10")
    assert grade(it, it.reference)[0]
    assert not grade(it, '<tool_call>{"tool": "market_chart", "params": {}}</tool_call> It measures risk.')[0]
