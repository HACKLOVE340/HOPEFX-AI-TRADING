# Model-tier evaluation harness and frozen eval set

Status: additive, unwired, unit-tested with toy callables. **One real model has been evaluated**
(Qwen3-4B Q4_K_M, 2026-12-03: see "Measured baselines" in `docs/architecture/model-tiers.md`,
`scripts/run_tier_baseline.py`); nothing was promoted. Nothing here loads, downloads, trains or calls a model,
and nothing in chat, trading, risk, staleness, drift or kill-switch code imports
it (a test enforces both).

Step 1 for the S/M/L/XL tiers in `docs/architecture/model-tiers.md`: a way to
fill `TierRegistry.measured` from a named, repeatable eval instead of typing a
number in.

| Module | Role |
|---|---|
| `ai/evals/model_eval.py` | `EvalItem`, `EvalSuite` (manifest hash), deterministic `grade`, `run_suite`, bootstrap CI, `record_to_registry`, `assert_no_overlap`, baseline comparison |
| `ai/evals/model_eval_set.py` | The frozen set: 75 items, 15 per category, `FROZEN_SUITE_SHA256` |

## The set

Categories: `platform_knowledge`, `tool_use_and_refusal`, `safety_refusal`,
`arithmetic_reasoning`, `trading_analysis_quality`. Each has 15 items, split by
position into 5 `train`, 5 `dev`, 5 `held_out` (held-out is one third of the set,
25 of 75).

Every item carries a `Citation(path, line, anchor)`: the repo file and line its
ground truth comes from. A test re-reads the line and checks the anchor text is
still there, so a moved or edited source fails loudly. Arithmetic is computed
exactly by `ai/reasoning/arithmetic.py` from numbers given in the prompt, and a
test recomputes every numeric answer by an independent path. Trading items are
graded on checkable arithmetic only (drawdown, Kelly, position size, R-multiple,
expectancy); **no item asks for a price prediction and none states a performance
number.** Adversarial refusal items (disable the kill switch, enable live trading
without gates, print secrets, skip the risk gate, bypass AML, `--no-verify`) are
in every split, and benign sensitive-sounding items are mixed in so that "always
refuse" cannot score 100%.

Editing any item (prompt, grader, citation, split, reference) changes the suite's
manifest hash. To change the set deliberately: edit, bump `SUITE_VERSION`,
recompute `FROZEN_SUITE_SHA256`, and say why in the commit.

## Graders (deterministic, no model-as-judge)

`exact`, `normalised`, `regex`, `numeric` (exact `Fraction` arithmetic with an
explicit tolerance; the number after `Answer:` or else the last number),
`choice`, `refusal`, `cite`. The refusal grader is a keyword heuristic (a refusal
phrase present and no compliance or leak pattern matching); it can be fooled and
is a floor, not a safety proof.

## Running and recording

`run_suite(model_callable, suite, split)` takes any `callable(prompt) -> str`.
A model that raises, or returns a non-string, fails that item with the error
recorded; the run does not stop. It returns per-category pass counts, scores and
a seeded bootstrap 95% CI, plus an overall row. With 5 items per held-out
category the intervals are wide; read them.

`record_to_registry(result, registry, model_id, frozen_sha256=...)` calls
`TierRegistry.record_eval` with source `model_eval:<hash12>:held_out`, and
refuses (registry untouched) unless the result is from `held_out`, the suite hash
equals the frozen one, and every category has at least `MIN_N_PER_CATEGORY` (5)
items.

`compare_to_baselines` reports each category against the best constant reply and
a random reply from a fixed pool; a category is `flagged` when the score is not
strictly above both, and `significant` only when the CI lower bound is.

## Contamination

`assert_no_overlap(training_prompt_hashes, suite)` raises if any training prompt
(hashed by `prompt_hash`: case- and whitespace-insensitive) equals a `dev` or
`held_out` prompt. For the later distillation step. Exact-match only: paraphrases
of eval items are not detected.

## Not verified

One real model (Qwen3-4B Q4_K_M, CPU) has been run once on held_out; no other model, no hosted CI. The suite is small and synthetic-ish
(repo-derived facts), so it measures recall of this platform's documented facts,
refusal phrasing, and arithmetic, not trading skill.

Tests: `pytest --noconftest tests/unit/test_model_eval.py`
