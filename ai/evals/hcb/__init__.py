# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HOPEFX Compound Benchmark v1 (HCB, version `hcb-1`): a harness, not a score.

The committed gate suite (`ai/evals/cases.py`, `baseline.json`) is saturated
at 1.0 and was never meant to separate techniques. HCB is the separate,
versioned benchmark the compound-intelligence work is measured on. It is
additive: the gate suite, its case-set hash and `baseline.json` are unchanged.

Five domains with exact, machine-checkable scoring (`scorers.py`):

* reasoning — line-ordering puzzles whose unique answer the generator proves by
  enumeration; answers are checked against the clues with
  `ai.reasoning.constraints`.
* math — exact rational arithmetic and word problems; ground truth from
  `ai.reasoning.arithmetic.evaluate`; one strict answer format (integer or
  p/q).
* code — write a function; it runs in `ai.sandbox` (no network, no secrets)
  on hidden inputs; expected outputs stay on the host and are compared outside
  the sandbox.
* platform_qa — questions answered by this repository's accepted ADRs, each
  answer verified against its source file at generation time.
* tool_use — choose the real chat tools (`ai.assistant.agentic.CHAT_TOOLS`) in
  order, or NONE when the request needs an action no read-only tool performs.

Contamination controls: seeded generators (`generators.py`) reproducible from
`(version, split, seed, domain)`; a SEALED split drawn from a secret seed in a
gitignored host file and de-duplicated against the open split; a wordy canary
in every prompt (`items.canary_leaked`); id and n-gram overlap checks
(`items.overlap_report`).

Comparison (`runner.py`, `stats.py`): pre-registration before the run, exact
McNemar, a paired bootstrap CI, Holm across the registered domains, and a
refusal to compare runs over different items. Cost per item is UNMEASURED
unless a meter supplies it.

Sizes built (`generators.DEFAULT_SIZES`): reasoning 100, math 100, code 40,
platform_qa 60, tool_use 60 — 360 items. At 20% discordance a paired McNemar
test (alpha 0.05, power 0.8) needs 155 items for a 10-point effect, 68 for 15
points and 37 for 20 (`stats.min_items_for_effect`). So per domain this v1 can
detect about 15 points (reasoning, math) or 20 points (code, platform_qa,
tool_use: 40-60 items); pooled over 360 items, about 7 points. Grow the sizes
before using a domain to choose between techniques.

Baseline: **UNMEASURED.** No local model runs in this environment (no Ollama
server, no local weights), so no B0 score exists and none is committed. The
tests measure only that the harness discriminates: an oracle scores 100%, an
empty answerer 0%, and the best constant answer per domain stays low. The
blueprint's temperature-0 B0 condition cannot be enforced yet: `ModelRequest`
has no sampling fields (blueprint step 1, not built here).
"""

from .generators import DEFAULT_SIZES, SealedSplitUnavailable, build_items, create_sealed_seed, sealed_seed
from .items import DOMAINS, HCB_VERSION, OPEN, SEALED, Item, canary_leaked, item_set_digest, overlap_report
from .runner import (
    BenchmarkReport,
    ComparisonRefused,
    Registration,
    SealedItemsRefused,
    compare,
    gateway_answerer,
    preregister,
    run_benchmark,
)
from .scorers import Outcome, score

__all__ = [
    "DEFAULT_SIZES",
    "DOMAINS",
    "HCB_VERSION",
    "OPEN",
    "SEALED",
    "BenchmarkReport",
    "ComparisonRefused",
    "Item",
    "Outcome",
    "Registration",
    "SealedItemsRefused",
    "SealedSplitUnavailable",
    "build_items",
    "canary_leaked",
    "compare",
    "create_sealed_seed",
    "gateway_answerer",
    "item_set_digest",
    "overlap_report",
    "preregister",
    "run_benchmark",
    "score",
    "sealed_seed",
]
