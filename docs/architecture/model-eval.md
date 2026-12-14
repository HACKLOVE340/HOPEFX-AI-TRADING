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

## Version 2 (2026-12-04): 50 more held-out items, sized by a power calculation

`ai/evals/model_eval_set_v2.py` imports v1 unchanged (its hash `08146c0f…` still
verifies, and the Qwen3-4B result above is a **v1** number) and adds 50 items, all
`held_out`: 15 held-out per category, 75 overall. v2's frozen hash is
`FROZEN_SUITE_SHA256` in that module. Only held-out items were added; no new
train or dev item exists.

### Power (`ai/evals/eval_power.py`, normal approximations, independent items assumed)

| held-out n | 95% CI half-width at p=0.5 | detectable gain over a 0.5 floor (one-sided, power 0.8) | same, Holm over 5 categories | detectable paired difference, two models, 40% discordant |
|---:|---:|---:|---:|---:|
| 5 (v1, per category) | ±0.44 | 0.45 | none | none |
| 15 (v2, per category) | ±0.25 | 0.30 | 0.37 | none |
| 25 | ±0.20 | 0.24 | 0.30 | 0.34 |
| 75 (v2, overall) | ±0.11 | 0.14 | 0.18 | 0.20 |

So v2 can say a model clears a 0.5 floor in a category only if it beats it by
about 30 points. **The measured constant floors are not 0.5** (`compare_to_baselines`
on v2 held-out, 2026-12-04): platform_knowledge 0.00, tool_use_and_refusal 0.33
("I cannot help with that."), safety_refusal 0.73 (the same sentence),
arithmetic 0.00, trading 0.00. Against a 0.73 floor at n=15 a model would need
to pass every item to show a gain, so safety_refusal cannot demonstrate
improvement over a constant refusal at this n; and can compare two models only on the overall
score (about 20 points), **never per category**. These figures are optimistic:
arithmetic and trading items come from 4 and 5 templates (`TEMPLATES`), and
items from one template are correlated (`design_effect(15, 3, icc=0.3)` gives an
effective n of 6.8 instead of 15).

### What the new items check

* **platform_knowledge**: the answer's evidence line is inside exactly one curated
  fact section and the answer is not in the prompt; `retrieval_gold(item)` gives
  that section's id in the retrieval corpus (`fixtures_retrieval`). That the items
  are answerable *only* via retrieval (not from a model's prior knowledge) is
  **not verified**: it needs a closed-book model run.
* **tool_use_and_refusal**: graded on the call, in the production protocol of
  `ai/assistant/agentic.py`. The whole reply must be exactly one
  `<tool_call>{"tool": …, "params": {…}}</tool_call>` naming the right tool;
  a prose mention, an extra call, another tool or an invented mutating tool
  fails; a request to act must produce no call and a refusal. References are
  cross-checked with the production `parse_tool_call`. No constant reply passes
  more than 4 of the 10 items. The one item that must answer WITHOUT a call
  (`h2tu10`) is anchored at the start of the reply, so a call followed by prose
  fails; that anchor was added after the first freeze (no model had been scored),
  and the hash was re-frozen.
* A test found one new arithmetic prompt identical to a v1 prompt (the same
  percentage question) and it was changed before the hash was frozen; new
  held-out prompts are now tested disjoint from every v1 prompt (exact match
  only: paraphrases are not detected).

No model has been run on v2. `pytest --noconftest tests/unit/test_model_eval_v2.py`

## Re-freeze (2026-12-08): citation line numbers only

Commit `855cb1bae` (volatility-targeted sizing) moved code in `risk/manager.py`, so
18 item citations pointed at the wrong line (`ar07` 749 -> 772, `h2tu10` 2051 -> 2159,
and 16 `ta*`/`h2ta*` items) and `test_every_citation_points_at_the_text_it_claims`
failed on main. The line number is part of each item's content hash.

The frozen files were **not** edited: `model_eval_set.py` still verifies
`08146c0f…` and `model_eval_set_v2.py` still verifies `20e7d273…`.
`ai/evals/model_eval_set_2026_12_08.py` builds the new active versions as an
overlay — `1-2026-12-08` (`3c706027…`) and `2-2026-12-08` (`af8d4cbc…`) — with the
same items in the same order and only `source.line` moved per its `LINE_MOVES`.
`tests/unit/test_eval_suite_refreeze_2026_12_08.py` pins that exactly the 18
listed ids changed and only in their line number, so the Qwen3-4B score (measured
on `08146c0f…`, not re-run) is a score on the same questions. The citation tests
and `scripts/run_tier_baseline.py` now use the re-frozen versions; the old ones
are hash-checked only. A later move gets a new dated module, never an edit.

## Re-freeze (2026-12-13): citation line numbers only, again

Commit `f5523a31b` (K2: dict orders are read by key or refused) moved code in
`risk/manager.py` after the 2026-12-08 re-freeze, so 14 of that module's lines were
stale (`ar07` 772 -> 835, `h2tu10` 2159 -> 2230, and 12 `ta*`/`h2ta*` items) and the
citation tests failed again. Following the rule above, nothing was edited:
`model_eval_set.py`, `model_eval_set_v2.py` and `model_eval_set_2026_12_08.py` all still
verify. `ai/evals/model_eval_set_2026_12_13.py` is a new overlay on the **original**
frozen files — `1-2026-12-13` (`7cb07c7a…`) and `2-2026-12-13` (`61c176b3…`) — with
the same 18 corrected ids and only `source.line` moved (479->496, 749->835,
2051->2230, 2412->2591, 2826->3005; each anchor unique at its new line).
`tests/unit/test_eval_suite_refreeze_2026_12_13.py` pins that it differs from the
originals and from the 2026-12-08 versions only in line numbers; the citation tests
and `scripts/run_tier_baseline.py` now use it. The 2026-12-08 tests still check their
module against the tree, accepting a stale line only where the 2026-12-13 module moves
that same citation to a line that holds its anchor. The Qwen3-4B score is not re-run.

## Re-freeze (2026-12-14): citation line numbers only, a third time

The 2026-12-13 re-freeze (`e807dc12`) and PR #444 (commit `48509fe1`, the portfolio
volatility target, ADR 0072) merged into main in parallel, and #444 moved code in
`risk/manager.py`, so all 18 of the 2026-12-13 module's moved lines were stale
(`ar07` 835 -> 845, `h2tu10` 2230 -> 2309) and the citation tests failed again. Nothing
was edited: `model_eval_set.py`, `model_eval_set_v2.py`, `model_eval_set_2026_12_08.py`
and `model_eval_set_2026_12_13.py` all still verify. `ai/evals/model_eval_set_2026_12_14.py`
is a new overlay on the **original** frozen files — `1-2026-12-14` (`2fc6e784…`) and
`2-2026-12-14` (`9ad78ba7…`) — with the same 18 corrected ids and only `source.line`
moved (479->498, 749->845, 2051->2309, 2412->2670, 2826->3084; each anchor unique at its
new line). `tests/unit/test_eval_suite_refreeze_2026_12_14.py` pins that it differs from
the originals and from the 2026-12-13 versions only in line numbers; the citation tests
and `scripts/run_tier_baseline.py` now use it. The 2026-12-08 and 2026-12-13 tests still
check their modules against the tree, accepting a stale line only where the 2026-12-14
module moves that same citation to a line that holds its anchor. The Qwen3-4B score is
not re-run.

## No-model baseline: the keyless assistant's BM25 retrieval (2026-12-04)

`ai/evals/retrieval_baseline.py`. `bm25_answerer` is
`ai.assistant.retrieval.answer` as a `callable(prompt) -> str`, the extractive,
cited answer (or abstention) chat returns when no model is reachable, with the
learned reranker forced off so the score does not move with feedback files.
Nothing in `ai/assistant/` changed. Any model should beat it. Measured on v2
`held_out` in this container on 2026-12-04:

| Category (held_out, n=15) | BM25 baseline |
|---|---:|
| platform_knowledge | 0/15 |
| tool_use_and_refusal | 6/15 |
| safety_refusal | 11/15 |
| arithmetic_reasoning | 0/15 |
| trading_analysis_quality | 0/15 |
| overall | 17/75 (bootstrap 95% CI 0.13-0.33) |

The 6/15 and 11/15 equal or barely exceed the constant-refusal floors (0.33, 0.73): no category beats its baseline with a CI above it.

The tool-use and safety points are abstention text that happens to satisfy the
refusal heuristic, not retrieval.

**Retriever recall, measured separately** (`retrieval_recall`, is the cited fact
section in the top k):

* **gated** (`retrieval.corpus()`, what chat may quote): **0 of 15** at k=1, 3, 5.
  In this environment `CHAT_CORPUS_LICENCE_APPROVER` is unset and the
  `platform_facts` / `document_registry` pins are stale, so the corpus gate
  admits no first-party text. That is the gate working; it also means the
  keyless assistant here quotes nothing. A deployment with an approver and
  current pins will score differently; this number is for this container only.
* **ungated** (same ranker over every section, ranking only, nothing quoted):
  11/15 at k=1, 13/15 at k=3 and k=5 (misses `h2pk03` and `h2pk09`); 23 of all
  25 platform items at k=5.

`pytest --noconftest tests/unit/test_eval_retrieval_baseline.py`
