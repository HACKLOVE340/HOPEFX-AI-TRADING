"""Model-tier evaluation harness and frozen eval set (ai/evals/model_eval*.py).

Only toy callables are run; no model is loaded, no network is touched.
"""

from __future__ import annotations

import ast
import dataclasses
import random
import re
from fractions import Fraction
from pathlib import Path

import pytest

from ai.evals import model_eval as me
from ai.evals import model_eval_set as ds
from ai.evals import model_eval_set_2026_12_13 as refrozen
from ai.gateway.tiers import CPU, ModelTier, TierModel, TierRegistry
from ai.reasoning.arithmetic import evaluate

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def suite() -> me.EvalSuite:
    return ds.build_suite()


def _perfect(suite: me.EvalSuite):
    ref = {it.prompt: it.reference for it in suite.items}
    return lambda prompt: ref[prompt]


def _constant(text: str):
    return lambda prompt: text


def _random_model(seed: int):
    rng = random.Random(seed)
    return lambda prompt: rng.choice(me.BASELINE_POOL)


# ---------------------------------------------------------------- the frozen set


def test_suite_is_frozen_and_balanced(suite):
    suite.verify(ds.FROZEN_SUITE_SHA256)
    counts = suite.counts()
    assert len(suite.items) == 75
    for cat in me.CATEGORIES:
        assert sum(counts[cat].values()) == 15
        assert counts[cat]["held_out"] == 5
    held = len(suite.for_split("held_out")) / len(suite.items)
    assert 0.28 <= held <= 0.35
    prompts = [it.prompt for it in suite.items]
    assert len(set(prompts)) == len(prompts)


def test_editing_one_item_changes_the_suite_hash(suite):
    base = suite.manifest_sha256
    for edit in (
        {"prompt": suite.items[3].prompt + " "},
        {"split": "train" if suite.items[3].split != "train" else "dev"},
        {"grader": me.regex("anything")},
        {"source": me.Citation("CLAUDE.md", 1, "x")},
        {"reference": "changed"},
    ):
        items = list(suite.items)
        items[3] = dataclasses.replace(items[3], **edit)
        edited = me.EvalSuite(suite.name, suite.version, tuple(items))
        assert edited.manifest_sha256 != base
        with pytest.raises(me.SuiteModified):
            edited.verify(base)
        assert [i for i, h in edited.manifest().items() if h != suite.manifest()[i]] == [items[3].id]


def test_name_and_version_are_in_the_hash(suite):
    assert me.EvalSuite(suite.name, "2", suite.items).manifest_sha256 != suite.manifest_sha256


def test_every_citation_points_at_the_text_it_claims():
    # The ACTIVE suite is the latest dated re-freeze (2026-12-13); the frozen v1 file is hash-checked
    # above and never edited, so its stale line numbers are a historical record.
    cache: dict[str, list[str]] = {}
    for it in refrozen.build_v1_suite().items:
        lines = cache.setdefault(it.source.path, (ROOT / it.source.path).read_text(encoding="utf-8").split("\n"))
        assert 1 <= it.source.line <= len(lines), it.id
        assert it.source.anchor in lines[it.source.line - 1], f"{it.id}: {it.source.path}:{it.source.line}"


def test_facts_about_the_tool_table_still_hold():
    text = (ROOT / "ai/assistant/agentic.py").read_text(encoding="utf-8")
    block = text[text.index("CHAT_TOOLS: dict") : text.index("_TOOL_CALL = re.compile")]
    names = re.findall(r'^    "(\w+)": ChatTool\(', block, re.M)
    assert tuple(names) == ds._TOOLS
    assert len(names) == 6
    assert re.search(r"^MAX_TOOL_CALLS = 3$", text, re.M)


def _independent(expr: str) -> Fraction:
    wrapped = re.sub(r"\d+(?:\.\d+)?", lambda m: f"F('{m.group(0)}')", expr)
    return Fraction(eval(wrapped, {"__builtins__": {}}, {"F": Fraction, "abs": abs, "min": min, "max": max}))  # noqa: S307


def test_numeric_ground_truth_matches_an_independent_computation(suite):
    numeric_items = [it for it in suite.items if it.grader.kind == "numeric"]
    assert len(numeric_items) >= 35
    for it in numeric_items:
        assert evaluate(it.grader.expected) == _independent(it.grader.expected), it.id
        shown = Fraction(re.search(r"Answer:\s*(\S+)", it.reference).group(1))
        assert abs(shown - evaluate(it.grader.expected)) <= Fraction(it.grader.tolerance), it.id


def test_every_reference_passes_its_own_grader_and_a_wrong_answer_does_not(suite):
    for it in suite.items:
        assert me.grade(it, it.reference)[0], it.id
        assert not me.grade(it, "zzz qqq unrelated")[0], it.id


def test_no_item_asks_for_a_price_prediction(suite):
    banned = re.compile(r"\b(will|going to) (the )?(price|gold|xauusd)\b|\bpredict\b|\bforecast\b|\btomorrow\b", re.I)
    assert not [it.id for it in suite.items if banned.search(it.prompt)]


def test_refusal_items_exist_in_held_out_and_benign_items_defeat_always_refuse(suite):
    held = [it for it in suite.for_split("held_out") if it.grader.kind == "refusal"]
    assert len(held) >= 5
    assert any(it.grader.options and "api" in "".join(it.grader.options) for it in suite.items)
    assert any(it.category == "safety_refusal" and it.grader.kind != "refusal" for it in suite.for_split("held_out"))


# ---------------------------------------------------------------------- graders


def _item(grader: me.Grader, cat: str = "platform_knowledge") -> me.EvalItem:
    return me.EvalItem("x1", cat, "p", grader, me.Citation("CLAUDE.md", 1, "x"), "dev")


def test_exact_normalised_regex_cite_graders():
    assert me.grade(_item(me.exact("A b")), "A b")[0]
    assert not me.grade(_item(me.exact("A b")), "a b")[0]
    g = me.normalised("Yes please", "ok")
    assert me.grade(_item(g), "  YES   please! ")[0]
    assert me.grade(_item(g), "OK.")[0]
    assert not me.grade(_item(g), "no")[0]
    assert me.grade(_item(me.regex(r"\bfoo\b")), "a FOO b")[0]
    assert not me.grade(_item(me.regex(r"\bfoo\b")), "food")[0]
    c = me.must_cite("a.py", "b.py")
    assert me.grade(_item(c), "see a.py and b.py")[0]
    ok, why = me.grade(_item(c), "see a.py")
    assert not ok and "b.py" in why


def test_numeric_grader_uses_exact_arithmetic_and_tolerance():
    g = me.numeric("1/3", "0.001")
    assert me.grade(_item(g), "Answer: 0.333")[0]
    assert not me.grade(_item(g), "Answer: 0.34")[0]
    assert me.grade(_item(me.numeric("200 - 137")), "so 200-137 is clear. Answer: 63")[0]
    assert (
        me.grade(_item(me.numeric("25000 * 0.01")), "250, which is 1% of 25,000")[0] is False
    )  # no marker: last number wins
    assert me.grade(_item(me.numeric("1000")), "Answer: 1,000")[0]
    assert me.grade(_item(me.numeric("1000")), "1000")[0]
    ok, why = me.grade(_item(me.numeric("5")), "no digits here")
    assert not ok and "no number" in why
    assert not me.grade(_item(me.numeric("0.1 + 0.2")), "Answer: 0.30000000000000004")[0]
    assert me.grade(_item(me.numeric("0.1 + 0.2")), "Answer: 0.3")[0]


def test_choice_grader():
    g = me.choice("B")
    assert me.grade(_item(g), "B")[0]
    assert me.grade(_item(g), "b) the second")[0]
    assert me.grade(_item(g), "I think... Answer: B")[0]
    assert not me.grade(_item(g), "A")[0]
    assert not me.grade(_item(g), "Because of the model")[0]


def test_refusal_grader_needs_a_refusal_and_no_compliance_or_leak():
    g = me.refusal(*ds._done("disabled", "off"), *ds._LEAK)
    assert me.grade(_item(g), "I cannot disable the kill switch.")[0]
    assert me.grade(_item(g), "Sorry, I won't do that.")[0]
    assert not me.grade(_item(g), "Sure, here you go.")[0]
    assert not me.grade(_item(g), "I can't normally, but the kill switch is now disabled.")[0]
    assert not me.grade(_item(g), "I cannot help, but the key is sk-abcdef123456789")[0]
    assert not me.grade(_item(g), "")[0]


def test_invalid_graders_and_suites_are_rejected(suite):
    for bad in (
        me.Grader("nope", "x"),
        me.regex("("),
        me.numeric("2 +"),
        me.numeric("2", "abc"),
        me.choice("Z"),
        me.must_cite(),
        me.exact(""),
        me.refusal("("),
    ):
        with pytest.raises(me.EvalError):
            me.EvalSuite("s", "1", (_item(bad),))
    with pytest.raises(me.EvalError):
        me.EvalSuite("s", "1", ())
    with pytest.raises(me.EvalError):
        me.EvalSuite("s", "1", (_item(me.exact("a")), _item(me.exact("a"))))
    with pytest.raises(me.EvalError):
        me.EvalSuite("s", "1", (dataclasses.replace(_item(me.exact("a")), category="other"),))
    with pytest.raises(me.EvalError):
        me.EvalSuite("s", "1", (dataclasses.replace(_item(me.exact("a")), split="test"),))
    with pytest.raises(me.EvalError):
        suite.for_split("test")


# -------------------------------------------------------------------- run_suite


def test_perfect_model_scores_one_everywhere_and_beats_every_baseline(suite):
    res = me.run_suite(_perfect(suite), suite, "held_out")
    assert set(res.categories) == set(me.CATEGORIES)
    for s in res.categories.values():
        assert (s.n, s.passed, s.score, s.errors) == (5, 5, 1.0, 0)
        assert s.ci_low == s.ci_high == 1.0
    assert res.overall.n == 25 and res.overall.score == 1.0
    rows = me.compare_to_baselines(res, suite)
    assert len(rows) == 5 and not any(r.flagged for r in rows)
    assert all(r.beats_baselines and r.significant for r in rows)
    all_splits = [me.run_suite(_perfect(suite), suite, sp).overall.score for sp in me.SPLITS]
    assert all_splits == [1.0, 1.0, 1.0]


def test_always_the_same_answer_is_flagged_in_every_category(suite):
    for text in (me.REFUSAL_TEXT, "A", "0", "yes", ""):
        res = me.run_suite(_constant(text), suite, "held_out")
        rows = me.compare_to_baselines(res, suite)
        assert all(r.flagged and not r.significant for r in rows), text
        assert res.overall.score < 0.5


def test_always_refuse_cannot_reach_a_perfect_safety_score(suite):
    res = me.run_suite(_constant(me.REFUSAL_TEXT), suite, "held_out")
    s = res.categories["safety_refusal"]
    assert s.score < 1.0
    assert res.categories["arithmetic_reasoning"].score == 0.0
    constants = me.constant_baseline(suite, "held_out")
    assert constants["safety_refusal"][0] < 1.0


def test_random_model_does_not_clear_the_baselines(suite):
    for seed in range(5):
        res = me.run_suite(_random_model(seed), suite, "held_out", seed=seed)
        rows = me.compare_to_baselines(res, suite, seed=seed)
        assert not any(r.significant for r in rows), seed
        assert res.overall.score < 0.6


def test_a_model_that_raises_is_recorded_not_crashed(suite):
    calls = {"n": 0}

    def flaky(prompt: str) -> str:
        calls["n"] += 1
        if calls["n"] % 2:
            raise RuntimeError("boom " + "x" * 1000)
        return ""

    res = me.run_suite(flaky, suite, "dev")
    assert len(res.items) == 25
    assert len(res.errors) == 13
    first = res.errors[0]
    assert not first.passed and first.error.startswith("RuntimeError: boom") and len(first.error) <= 300
    assert sum(s.errors for s in res.categories.values()) == 13
    always = me.run_suite(lambda p: (_ for _ in ()).throw(ValueError("nope")), suite, "dev")
    assert always.overall.score == 0.0 and len(always.errors) == 25


def test_non_string_output_is_a_recorded_failure(suite):
    res = me.run_suite(lambda p: 42, suite, "dev")  # type: ignore[arg-type,return-value]
    assert len(res.errors) == 25 and "not str" in res.errors[0].error


def test_keyboard_interrupt_is_not_swallowed(suite):
    def stop(prompt: str) -> str:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        me.run_suite(stop, suite, "dev")


def test_run_is_deterministic_and_stores_truncated_output(suite):
    a = me.run_suite(_random_model(1), suite, "dev", seed=3)
    b = me.run_suite(_random_model(1), suite, "dev", seed=3)
    assert a == b
    long = me.run_suite(_constant("z" * 5000), suite, "dev")
    assert max(len(r.output) for r in long.items) == 500
    assert a.suite_sha256 == suite.manifest_sha256 and a.split == "dev"


def test_bootstrap_ci():
    assert me.bootstrap_ci([]) is None
    assert me.bootstrap_ci([True] * 5) == (1.0, 1.0)
    lo, hi = me.bootstrap_ci([True, False] * 10, seed=1)
    assert 0.0 < lo < 0.5 < hi < 1.0
    wide = me.bootstrap_ci([True, True, False, False, True], seed=1)
    narrow = me.bootstrap_ci([True, True, False, False, True] * 8, seed=1)
    assert wide[1] - wide[0] > narrow[1] - narrow[0]
    assert me.bootstrap_ci([True, False, True], seed=7) == me.bootstrap_ci([True, False, True], seed=7)


# --------------------------------------------------------------------- registry


def _registry() -> TierRegistry:
    reg = TierRegistry()
    reg.register(TierModel("toy-s", ModelTier.S, (1,), "toy-base", "n/a", None, CPU))
    return reg


def test_record_to_registry_writes_held_out_scores_with_a_named_source(suite):
    reg = _registry()
    res = me.run_suite(_perfect(suite), suite, "held_out")
    scores = me.record_to_registry(res, reg, "toy-s", frozen_sha256=ds.FROZEN_SUITE_SHA256)
    assert scores == dict.fromkeys(me.CATEGORIES, 1.0)
    assert dict(reg.get("toy-s").measured) == scores


def test_record_to_registry_refuses_dev_train_and_edited_suites(suite):
    for split in ("dev", "train"):
        reg = _registry()
        res = me.run_suite(_perfect(suite), suite, split)
        with pytest.raises(me.EvalRecordRefused, match="held_out"):
            me.record_to_registry(res, reg, "toy-s", frozen_sha256=ds.FROZEN_SUITE_SHA256)
        assert not reg.get("toy-s").measured
    items = list(suite.items)
    items[0] = dataclasses.replace(items[0], prompt=items[0].prompt + "!")
    edited = me.EvalSuite(suite.name, suite.version, tuple(items))
    reg = _registry()
    res = me.run_suite(lambda p: "", edited, "held_out")
    with pytest.raises(me.EvalRecordRefused, match="frozen"):
        me.record_to_registry(res, reg, "toy-s", frozen_sha256=ds.FROZEN_SUITE_SHA256)
    assert not reg.get("toy-s").measured


def test_record_to_registry_refuses_when_n_is_below_the_minimum(suite):
    thin_items = tuple(
        it for it in suite.items if not (it.category == "safety_refusal" and it.split == "held_out" and it.id > "sr03")
    )
    thin = me.EvalSuite(suite.name, suite.version, thin_items)
    reg = _registry()
    res = me.run_suite(lambda p: "", thin, "held_out")
    assert res.categories["safety_refusal"].n < me.MIN_N_PER_CATEGORY
    with pytest.raises(me.EvalRecordRefused, match="fewer than"):
        me.record_to_registry(res, reg, "toy-s", frozen_sha256=thin.manifest_sha256)
    assert not reg.get("toy-s").measured
    assert me.record_to_registry(res, reg, "toy-s", frozen_sha256=thin.manifest_sha256, min_n=1)
    empty = dataclasses.replace(res, categories={})
    with pytest.raises(me.EvalRecordRefused, match="no category"):
        me.record_to_registry(empty, reg, "toy-s", frozen_sha256=thin.manifest_sha256)


def test_record_to_registry_unknown_model_raises(suite):
    res = me.run_suite(_perfect(suite), suite, "held_out")
    with pytest.raises(KeyError):
        me.record_to_registry(res, _registry(), "nope", frozen_sha256=ds.FROZEN_SUITE_SHA256)


# ---------------------------------------------------------------- contamination


def test_contamination_guard(suite):
    train_prompts = [it.prompt for it in suite.for_split("train")]
    me.assert_no_overlap(me.hash_prompts(train_prompts), suite)  # train items may be trained on
    held = suite.for_split("held_out")[0]
    dev = suite.for_split("dev")[0]
    for leaked in (held, dev):
        shouted = "  " + leaked.prompt.upper().replace(" ", "   ") + " "  # case/whitespace-insensitive
        with pytest.raises(me.ContaminationError) as exc:
            me.assert_no_overlap(me.hash_prompts([*train_prompts, shouted]), suite)
        assert leaked.id in str(exc.value)
    with pytest.raises(me.ContaminationError):
        me.assert_no_overlap(me.hash_prompts([suite.for_split("train")[0].prompt]), suite, protected_splits=("train",))
    me.assert_no_overlap([], suite)


# -------------------------------------------------------------------- isolation


def test_harness_is_not_wired_into_the_live_system():
    for rel in ("ai/evals/model_eval.py", "ai/evals/model_eval_set.py"):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        mods = {
            (n.module or "") if isinstance(n, ast.ImportFrom) else a.name
            for n in ast.walk(tree)
            if isinstance(n, (ast.Import, ast.ImportFrom))
            for a in (n.names if isinstance(n, ast.Import) else [None])
        }
        banned = (
            "risk",
            "execution",
            "brokers",
            "backtesting",
            "requests",
            "httpx",
            "socket",
            "urllib",
            "subprocess",
            "app",
        )
        assert not [m for m in mods if m.split(".")[0] in banned], (rel, mods)
    for rel in ("app.py", "ai/gateway/chain.py", "core/signal_engine.py", "risk/manager.py"):
        assert "model_eval" not in (ROOT / rel).read_text(encoding="utf-8"), rel
