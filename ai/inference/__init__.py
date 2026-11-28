# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Answering-layer techniques, each wrapping any `answer(prompt) -> str`.

The first HCB baseline (Qwen2.5-1.5B-Instruct Q4_K_M, direct, temperature 0,
512-token cap, the 360 open items of that day) scored 58/360 in a scratch run
outside the repository: it is not committed and no evidence file for it is in
this tree, so HCB's own "baseline UNMEASURED" still stands here. In it, 84 of
the 100 reasoning items and 57 of the 100 math items were FORMAT misses (of 99
and 94 misses): the model wrote its working and the scorer accepts only the
bare answer. The 360-item digest has since changed (a newly accepted ADR adds
platform-QA items); the reasoning, math and code items are pinned unchanged.
The HCB scorers and
items are NOT changed to fix that (`tests/unit/test_inference_techniques.py`
pins them); answer extraction is a technique of the answering layer and is
measured like any other.

Every technique is a wrapper, so it plugs into `ai.evals.hcb.run_benchmark`
and `compare` unchanged, and each can be measured alone or composed:

* `formats.with_scaffold` -- ask for a final `FINAL ANSWER: <answer>` line.
* `extract.with_extraction` -- return that marked answer; never guess.
* `vote.self_consistency` -- vote over N extracted samples (needs a sampler).
* `verify.best_of_n` -- select among N with an exact verifier
  (`ArithmeticVerifier`, `ConstraintVerifier`, `SandboxExampleVerifier`,
  `CitationVerifier`), with its precision and recall measured afterwards.
* `compare.run_technique_comparison` -- pre-register, run, compare, and apply
  Holm across the whole family of techniques.

Two facts bound what voting and verifying can gain (`theory.py`, reproduced in
the tests): the vote's gain is governed by how correlated one model's samples
are (at temperature 0 they are identical, so N samples buy nothing), and
best-of-N tends to the verifier's PRECISION, not to 1.

Every wrapper reports its inner callable's `off_host` live, and an inner
callable that does not declare `off_host=False` is treated as off-host, so
wrapping a hosted model never lets sealed items leave the host. An exception
from the model propagates, so the runner records ANSWERER_ERROR rather than a
wrong answer.

Sampling: the gateway's `ModelRequest` has no temperature or seed on this
branch, so the gateway cannot supply diverse samples; a caller passes a
`sampler(prompt, index)`. `scripts/hcb_techniques.py` builds one against a
loopback Ollama-compatible server, which accepts per-request options.

Measured gain of any technique: **UNMEASURED.** The tests run a deterministic
fake that looks the answer key up on the host; it proves the plumbing only.
"""

from .compare import CallCounter, Technique, run_technique_comparison, standard_techniques

# `extract` is deliberately not re-exported: it would shadow the submodule.
from .extract import Extraction, with_extraction
from .formats import FINAL_MARKER, hcb_domain_of, scaffold_prompt, with_scaffold, with_scaffold_sampler
from .verify import (
    ACCEPT,
    REJECT,
    UNKNOWN,
    ArithmeticVerifier,
    CitationVerifier,
    ConstraintVerifier,
    SandboxExampleVerifier,
    VerifierResult,
    best_of_n,
    default_verifiers,
    run_verifier,
    verifier_confusion,
)
from .vote import sampler_from_answerer, sampler_from_indexed, self_consistency

__all__ = [
    "ACCEPT",
    "FINAL_MARKER",
    "REJECT",
    "UNKNOWN",
    "ArithmeticVerifier",
    "CallCounter",
    "CitationVerifier",
    "ConstraintVerifier",
    "Extraction",
    "SandboxExampleVerifier",
    "Technique",
    "VerifierResult",
    "best_of_n",
    "default_verifiers",
    "hcb_domain_of",
    "run_technique_comparison",
    "run_verifier",
    "sampler_from_answerer",
    "sampler_from_indexed",
    "scaffold_prompt",
    "self_consistency",
    "standard_techniques",
    "verifier_confusion",
    "with_extraction",
    "with_scaffold",
    "with_scaffold_sampler",
]
