# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Answering-layer techniques (`ai/inference`) measured on HCB without moving it.

A first baseline (Qwen2.5-1.5B, direct; a scratch run outside the repository,
not committed) scored 58/360, and most of its reasoning and math misses were
FORMAT misses: the model wrote its working
and the scorer accepts only the bare answer. The fix belongs in the answering
layer, as a technique that can be measured, never in the scorer. These tests
prove four things:

* the HCB scorers, item prompts and answer formats are pinned, so a technique
  cannot raise a score by moving the goalposts;
* the extractor takes only an explicitly marked answer (or a reply already in
  format) and never guesses;
* a verifier that fails, raises or cannot decide is never counted as accepting;
* the comparison pre-registers before it runs and adjusts across the whole
  family of techniques.

The answerer here is a deterministic FAKE that looks the answer key up on the
host. Its scores prove the plumbing, not a gain: no technique gain is measured
without a real model.
"""

from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import re
import zlib
from fractions import Fraction

import pytest

from ai.evals import hcb
from ai.evals.hcb import generators, scorers
from ai.inference import compare as tcompare
from ai.inference import extract, formats, theory, verify, vote

pytestmark = pytest.mark.unit

_REPO = pathlib.Path(__file__).resolve().parents[2]
_SMALL = {"reasoning": 6, "math": 8, "code": 4, "platform_qa": 4, "tool_use": 6}


@pytest.fixture(scope="module")
def items():
    return hcb.build_items(hcb.OPEN, sizes=_SMALL)


def _by_domain(items_list, domain):
    return [i for i in items_list if i.domain == domain]


# ── the goalposts do not move ───────────────────────────────────────────────

#: sha256 of the scorer and item sources the first baseline was scored with.
#: A change to either is a change to what HCB measures: bump HCB_VERSION, and
#: re-measure the baseline, before updating these pins.
_SOURCE_PINS = {
    "scorers.py": "360cda9828f163862e112ea2abca200a00e03d3192f772002ff7644acfcfa16f",  # pragma: allowlist secret
    "items.py": "81b85362ce2a0cb7e01e04c1c8ecb1c0e188c25ed88d164884595bc20b8d6f92",  # pragma: allowlist secret
}

#: Full default-size domain digests of the open split that the Qwen2.5-1.5B
#: baseline ran on (its whole-set digest was f28582eb...). Platform QA and tool
#: use are not pinned: they read live ADRs and tool descriptions.
_DOMAIN_PINS = {
    "reasoning": "32b661920f38b7e22a7414fed9ad6ba1d9b586d229eb0e48acb38d3e2abd4cb5",  # pragma: allowlist secret
    "math": "133f446a4cdb94ff4000c8dbb0f51b5c6b77ff3672cffda5d236f72849d3b592",  # pragma: allowlist secret
    "code": "f18d095a7a526a5d6c74cdcabb02942e2bfe4a5eeba1da372947c92b6f9c7408",  # pragma: allowlist secret
}

_FORMAT_PINS = {
    "reasoning": "the names from front to back, separated by commas, and nothing else",
    "math": "a single exact number: an integer like -12, or a reduced fraction like 7/3; nothing else",
    "code": "only the Python source of the function (a fenced ```python block is fine)",
    "platform_qa": "only the answer (the title text, or the four-digit ADR number); nothing else",
    "tool_use": "the tool names separated by commas, in call order, or the single word NONE",
}


@pytest.mark.parametrize("name", sorted(_SOURCE_PINS))
def test_the_hcb_scorer_and_item_sources_are_pinned(name):
    digest = hashlib.sha256((_REPO / "ai" / "evals" / "hcb" / name).read_bytes()).hexdigest()
    assert digest == _SOURCE_PINS[name], f"ai/evals/hcb/{name} changed: that moves the benchmark, not the answerer"


@pytest.mark.parametrize("domain", sorted(_DOMAIN_PINS))
def test_the_baseline_items_are_pinned(domain):
    built = hcb.build_items(hcb.OPEN, domains=(domain,))
    assert hcb.HCB_VERSION == "hcb-2"
    assert hcb.item_set_digest(built) == _DOMAIN_PINS[domain]


def test_the_answer_formats_are_pinned():
    assert dict(generators._FORMATS) == _FORMAT_PINS


@pytest.mark.parametrize(
    ("domain", "text", "status"),
    [
        ("math", "7/3", scorers.CORRECT),
        ("math", "The working gives 7/3.\nFINAL ANSWER: 7/3", scorers.FORMAT_MISS),
        ("math", "7/3 because 14/6 reduces", scorers.FORMAT_MISS),
        ("reasoning", "Ada, Bram", scorers.CORRECT),
        ("reasoning", "Step 1: Ada first.\nFINAL ANSWER: Ada, Bram", scorers.FORMAT_MISS),
    ],
)
def test_the_scorer_still_refuses_working_around_the_answer(domain, text, status):
    if domain == "math":
        item = hcb.Item("m", "math", hcb.OPEN, "q", "f", "7/3")
    else:
        item = hcb.Item("r", "reasoning", hcb.OPEN, "q", "f", ["Ada", "Bram"], {"people": ["Ada", "Bram"], "clues": []})
    assert scorers.score(item, text).status == status


# ── domain detection and the scaffold ───────────────────────────────────────


def test_every_hcb_prompt_maps_to_its_domain(items):
    assert all(formats.hcb_domain_of(i.prompt) == i.domain for i in items)
    assert formats.hcb_domain_of("What is two plus two?") is None


def test_the_scaffold_keeps_the_question_and_asks_for_a_marked_final_line(items):
    for item in items:
        scaffolded = formats.scaffold_prompt(item.prompt)
        assert scaffolded.startswith(item.prompt)
        assert formats.hcb_domain_of(scaffolded) == item.domain
        if item.domain == "code":
            assert "```python" in scaffolded[len(item.prompt) :]
        else:
            assert f"{formats.FINAL_MARKER}:" in scaffolded[len(item.prompt) :]
    assert formats.scaffold_prompt("hello") == "hello"  # an unknown task is passed through


def test_a_scaffolded_answerer_sends_the_scaffolded_prompt():
    seen = []

    def inner(prompt):
        seen.append(prompt)
        return "x"

    inner.off_host = False
    wrapped = formats.with_scaffold(inner)
    wrapped("Compute the exact value of: 1 + 1\n\nAnswer format: " + _FORMAT_PINS["math"])
    assert seen and seen[0].endswith(formats.instruction_for("math"))


# ── off_host survives wrapping (sealed items stay on the host) ──────────────


def _wrappers(inner):
    sampler = vote.sampler_from_answerer(inner)
    return {
        "scaffold": formats.with_scaffold(inner),
        "extract": extract.with_extraction(inner),
        "sampler": sampler,
        "self_consistency": vote.self_consistency(sampler, n=3),
        "best_of_n": verify.best_of_n(sampler, n=3, verifiers=verify.default_verifiers()),
    }


@pytest.mark.parametrize("name", ["scaffold", "extract", "sampler", "self_consistency", "best_of_n"])
def test_a_wrapper_reports_the_inner_answerers_off_host_live(name):
    def inner(prompt):
        return "x"

    assert _wrappers(inner)[name].off_host is True  # undeclared: treated as leaving the host
    inner.off_host = False
    wrapped = _wrappers(inner)[name]
    assert wrapped.off_host is False
    inner.off_host = True  # changed after wrapping: read live, not copied
    assert wrapped.off_host is True


def test_sealed_items_are_still_refused_through_a_wrapper():
    def remote(prompt):
        return "1"

    remote.off_host = True
    sealed = [hcb.Item("s1", "math", hcb.SEALED, "Compute the exact value of: 1", _FORMAT_PINS["math"], "1")]
    for wrapped in _wrappers(remote).values():
        with pytest.raises(hcb.SealedItemsRefused):
            hcb.run_benchmark(wrapped, sealed, label="t")


# ── the extractor takes what is marked and never guesses ────────────────────

_MATH_Q = "Compute the exact value of: (14 / 6)\n\nAnswer format: " + _FORMAT_PINS["math"]
_LINE_Q = (
    "3 people stand in a single line, positions 1 (front) to 3 (back): Ada, Bram, Cleo.\n"
    "- Ada is in position 1.\n- Bram is somewhere before Cleo.\n"
    "What is the order of the line from front to back?\n\nAnswer format: " + _FORMAT_PINS["reasoning"]
)
_CODE_Q = (
    "Write a Python function `double(n: int) -> int`. Return twice n.\nExample: double(4) returns 8.\n"
    "Use only the standard library; do not read files, the environment or the network.\n\n"
    "Answer format: " + _FORMAT_PINS["code"]
)
_TOOL_Q = "Which tools?\n\nAnswer format: " + _FORMAT_PINS["tool_use"]
_QA_Q = "What is the exact title of ADR 0001?\n\nAnswer format: " + _FORMAT_PINS["platform_qa"]


@pytest.mark.parametrize(
    ("question", "text", "expected"),
    [
        (_MATH_Q, "14/6 reduces.\nFINAL ANSWER: 7/3", "7/3"),
        (_MATH_Q, "7/3", "7/3"),
        (_MATH_Q, "Working.\nFinal answer: 7/3.", "7/3"),
        (_MATH_Q, "Working.\n**Final Answer:** **7/3**", "7/3"),
        (_MATH_Q, "So the result is $\\boxed{7/3}$.", "7/3"),
        (_MATH_Q, "FINAL ANSWER: $\\frac{7}{3}$", "7/3"),
        (_MATH_Q, "FINAL ANSWER: \\dfrac{-7}{3}", "-7/3"),
        (_MATH_Q, "FINAL ANSWER: \u22127/3", "-7/3"),
        (_MATH_Q, "FINAL ANSWER: 7/3\nI checked it.\nFINAL ANSWER: 7/3", "7/3"),
        (_LINE_Q, "Ada is first.\nFINAL ANSWER: Ada, Bram, Cleo", "Ada, Bram, Cleo"),
        (_LINE_Q, "Ada,Bram,Cleo", "Ada, Bram, Cleo"),
        (_TOOL_Q, "I need two.\nFINAL ANSWER: `risk_status`, account_balance", "risk_status, account_balance"),
        (_TOOL_Q, "FINAL ANSWER: none", "NONE"),
        (_QA_Q, 'FINAL ANSWER: "Record architecture decisions"', "Record architecture decisions"),
    ],
)
def test_a_marked_or_already_formatted_answer_is_extracted(question, text, expected):
    got = extract.extract(question, text)
    assert got.answer == expected, got
    assert got.ok


@pytest.mark.parametrize(
    ("question", "text", "status"),
    [
        # The answer is in the text, but nothing marks it as final: no guess.
        (_MATH_Q, "First 14/6, which reduces to 7/3.", extract.NONE_FOUND),
        (_MATH_Q, "The answer is 7/3", extract.NONE_FOUND),
        (_MATH_Q, "I think 7/3, or maybe 5/2.", extract.NONE_FOUND),
        (_MATH_Q, "\\boxed{7/3} and also \\boxed{5/2}", extract.AMBIGUOUS),
        (_MATH_Q, "FINAL ANSWER: 7/3\nWait.\nFINAL ANSWER: 5/2", extract.AMBIGUOUS),
        (_MATH_Q, "FINAL ANSWER: 7/3 dollars", extract.INVALID),
        (_MATH_Q, "FINAL ANSWER: 2.333", extract.INVALID),
        (_MATH_Q, "FINAL ANSWER: about 7/3", extract.INVALID),
        (_MATH_Q, "FINAL ANSWER:", extract.INVALID),
        (_LINE_Q, "The order is Ada, Bram, Cleo.", extract.NONE_FOUND),
        (_LINE_Q, "FINAL ANSWER: Ada, Bram", extract.INVALID),  # not a permutation
        (_LINE_Q, "FINAL ANSWER: 1. Ada 2. Bram 3. Cleo", extract.INVALID),
        (_TOOL_Q, "I would call risk_status first.", extract.NONE_FOUND),
        (_TOOL_Q, "FINAL ANSWER: call risk_status please", extract.INVALID),
        (_QA_Q, "It is probably\nRecord architecture decisions", extract.NONE_FOUND),
        (
            _CODE_Q,
            "Here you go:\n```python\ndef double(n):\n    return 2*n\n```\n```python\ndef double(n):\n    return n+n\n```",
            extract.AMBIGUOUS,
        ),
        (_CODE_Q, "```python\ndef triple(n):\n    return 3*n\n```", extract.NONE_FOUND),
        (_CODE_Q, "I would multiply by two.", extract.NONE_FOUND),
        ("What is two plus two?", "FINAL ANSWER: 4", extract.UNKNOWN_TASK),
    ],
)
def test_the_extractor_never_guesses(question, text, status):
    got = extract.extract(question, text)
    assert got.answer is None
    assert got.status == status, got


def test_code_extraction_takes_the_one_block_that_defines_the_function():
    text = "```python\ndef double(n):\n    return 2 * n\n```\nUsage:\n```python\nprint(double(4))\n```"
    assert extract.extract(_CODE_Q, text).answer == "def double(n):\n    return 2 * n\n"
    bare = "def double(n):\n    return 2 * n\n"
    assert extract.extract(_CODE_Q, bare).answer == bare


def test_with_extraction_passes_the_raw_text_through_when_nothing_is_marked():
    def inner(prompt):
        return "The answer is 7/3"

    assert extract.with_extraction(inner)(_MATH_Q) == "The answer is 7/3"

    def marked(prompt):
        return "work\nFINAL ANSWER: 7/3"

    assert extract.with_extraction(marked)(_MATH_Q) == "7/3"


def test_an_answerer_error_is_not_swallowed_by_extraction():
    def broken(prompt):
        raise TimeoutError("model unreachable")

    with pytest.raises(TimeoutError):
        extract.with_extraction(broken)(_MATH_Q)


# ── self-consistency ────────────────────────────────────────────────────────


def _scripted(replies):
    calls = []

    def sampler(prompt, index):
        calls.append(index)
        return replies[index]

    sampler.off_host = False
    return sampler, calls


def test_self_consistency_returns_the_plurality_of_extracted_answers():
    sampler, _ = _scripted(
        [
            "FINAL ANSWER: 5/2",
            "FINAL ANSWER: 7/3",
            "FINAL ANSWER: 14/6",
            "no idea",
            "FINAL ANSWER: 5/2",
            "FINAL ANSWER: 7/3",
        ]
    )
    log = []
    out = vote.self_consistency(sampler, n=6, log=log, early_stop=False)(_MATH_Q)
    assert out == "7/3"  # 7/3 and 14/6 are one exact value: three votes against two
    record = log[-1]
    assert record.samples == 6 and record.abstained == 1
    assert record.tally[Fraction(7, 3)] == 3


def test_self_consistency_with_every_sample_abstaining_returns_the_first_raw_reply():
    sampler, _ = _scripted(["no idea", "still no idea", "nope"])
    assert vote.self_consistency(sampler, n=3)(_MATH_Q) == "no idea"


def test_early_stopping_stops_only_when_the_rest_cannot_change_the_winner():
    replies = ["FINAL ANSWER: 1"] * 4 + ["FINAL ANSWER: 2"] * 5
    sampler, calls = _scripted(replies)
    full_sampler, _ = _scripted(replies)
    early = vote.self_consistency(sampler, n=7)(_MATH_Q)
    full = vote.self_consistency(full_sampler, n=7, early_stop=False)(_MATH_Q)
    assert early == full == "1"
    assert calls == [0, 1, 2, 3]  # 4 for "1" with 3 left: cannot be overtaken


def test_early_stopping_does_not_stop_on_a_lead_the_remaining_samples_could_tie():
    sampler, calls = _scripted(["FINAL ANSWER: 1", "FINAL ANSWER: 1", "FINAL ANSWER: 2", "FINAL ANSWER: 2"])
    vote.self_consistency(sampler, n=4)(_MATH_Q)
    assert calls == [0, 1, 2, 3]


def test_a_failing_sample_fails_the_item_instead_of_voting_on_the_survivors():
    def sampler(prompt, index):
        if index == 2:
            raise ConnectionError("model went away")
        return "FINAL ANSWER: 7/3"

    with pytest.raises(ConnectionError):
        vote.self_consistency(sampler, n=5, early_stop=False)(_MATH_Q)
    with pytest.raises(ConnectionError):
        verify.best_of_n(sampler, n=5, verifiers={})(_MATH_Q)


def test_a_temperature_zero_answerer_gives_n_identical_samples():
    def answer(prompt):
        return "FINAL ANSWER: 7/3"

    log = []
    assert vote.self_consistency(vote.sampler_from_answerer(answer), n=5, log=log, early_stop=False)(_MATH_Q) == "7/3"
    assert log[-1].margin == 1.0  # one value, five times: correlation 1, no gain possible


# ── verifiers: tri-state, and a failure is never an acceptance ─────────────


def test_the_arithmetic_verifier_checks_against_the_exact_value():
    v = verify.ArithmeticVerifier()
    assert v(_MATH_Q, "FINAL ANSWER: 7/3", "7/3").verdict == verify.ACCEPT
    assert v(_MATH_Q, "FINAL ANSWER: 5/2", "5/2").verdict == verify.REJECT
    word = "A buyer orders 3 items at 1/2 dollars. What is the total?\n\nAnswer format: " + _FORMAT_PINS["math"]
    assert v(word, "3 * 1/2 = 3/2\nFINAL ANSWER: 3/2", "3/2").verdict == verify.ACCEPT
    assert v(word, "3 * 1/2 = 2\nFINAL ANSWER: 2", "2").verdict == verify.REJECT  # a wrong stated step
    assert v(word, "it is 3/2\nFINAL ANSWER: 3/2", "3/2").verdict == verify.UNKNOWN  # nothing to check
    assert v(word, "3 * 1/2 = 3/2\nFINAL ANSWER: 5", "5").verdict == verify.UNKNOWN  # answer not in the working


def test_the_constraint_verifier_reads_the_visible_clues():
    v = verify.ConstraintVerifier()
    assert v(_LINE_Q, "", "Ada, Bram, Cleo").verdict == verify.ACCEPT
    assert v(_LINE_Q, "", "Ada, Cleo, Bram").verdict == verify.REJECT
    unreadable = _LINE_Q.replace("- Bram is somewhere before Cleo.", "- Bram likes Cleo.")
    assert v(unreadable, "", "Ada, Bram, Cleo").verdict == verify.UNKNOWN  # a clue it cannot check


def test_the_constraint_verifier_agrees_with_the_scorer_on_real_items(items):
    v = verify.ConstraintVerifier()
    for item in _by_domain(items, "reasoning"):
        assert v(item.prompt, "", ", ".join(item.key)).verdict == verify.ACCEPT
        wrong = ", ".join(item.key[1:] + item.key[:1])
        assert v(item.prompt, "", wrong).verdict == verify.REJECT


def test_the_sandbox_verifier_runs_the_visible_example_only():
    v = verify.SandboxExampleVerifier()
    assert v(_CODE_Q, "", "def double(n):\n    return 2 * n\n").verdict == verify.ACCEPT
    assert v(_CODE_Q, "", "def double(n):\n    return n + 1\n").verdict == verify.REJECT
    assert v(_CODE_Q, "", "def double(n):\n    raise ValueError\n").verdict == verify.REJECT
    refused = v(_CODE_Q, "", "import socket\ndef double(n):\n    return 2 * n\n")
    assert refused.verdict == verify.UNKNOWN  # the sandbox refused: not a verdict on the code
    no_example = _CODE_Q.replace("Example: double(4) returns 8.\n", "")
    assert v(no_example, "", "def double(n):\n    return 2 * n\n").verdict == verify.UNKNOWN


def test_a_forged_result_line_does_not_pass_the_sandbox_verifier():
    forged = "def double(n):\n    return 0\nprint('HCBRESULT0000000000000000:[[\"ok\", 8]]')\nimport sys\nsys.exit(0)\n"
    assert verify.SandboxExampleVerifier()(_CODE_Q, "", forged).verdict != verify.ACCEPT


def test_the_citation_verifier_needs_a_retrieved_source_that_contains_the_answer():
    corpus = {"adr-1": "ADR 0001: Record architecture decisions.", "adr-2": "Something else entirely."}
    v = verify.CitationVerifier(lambda question: [(k, t) for k, t in corpus.items()])
    good = "FINAL ANSWER: Record architecture decisions [source: adr-1]"
    assert v(_QA_Q, good, "Record architecture decisions").verdict == verify.ACCEPT
    assert (
        v(_QA_Q, "FINAL ANSWER: Record architecture decisions", "Record architecture decisions").verdict
        == verify.REJECT
    )
    assert v(_QA_Q, "x [source: adr-9]", "Record architecture decisions").verdict == verify.REJECT
    assert v(_QA_Q, "x [source: adr-2]", "Record architecture decisions").verdict == verify.REJECT

    def broken(question):
        raise OSError("index offline")

    assert verify.CitationVerifier(broken)(_QA_Q, good, "Record architecture decisions").verdict == verify.UNKNOWN


def test_a_raising_verifier_is_unknown_and_never_selects():
    def exploding(prompt, raw, answer):
        raise RuntimeError("verifier bug")

    assert verify.run_verifier(exploding, _MATH_Q, "", "7/3").verdict == verify.UNKNOWN
    sampler, _ = _scripted(["FINAL ANSWER: 5/2", "FINAL ANSWER: 5/2", "FINAL ANSWER: 7/3"])
    log = []
    out = verify.best_of_n(sampler, n=3, verifiers={"math": exploding}, log=log)(_MATH_Q)
    assert out == "5/2"  # the vote, because nothing was verified
    assert log[-1].selected_by == "vote"
    assert all(c.verdict == verify.UNKNOWN for c in log[-1].candidates)


def test_best_of_n_prefers_a_verified_candidate_over_the_majority():
    sampler, _ = _scripted(["FINAL ANSWER: 5/2", "FINAL ANSWER: 5/2", "FINAL ANSWER: 7/3"])
    log = []
    out = verify.best_of_n(sampler, n=3, verifiers=verify.default_verifiers(), log=log)(_MATH_Q)
    assert out == "7/3"
    assert log[-1].selected_by == "verifier"


def test_best_of_n_falls_back_to_the_vote_excluding_rejected_candidates():
    sampler, _ = _scripted(["FINAL ANSWER: 5/2", "FINAL ANSWER: 5/2", "FINAL ANSWER: 1/2"])

    def reject_five_halves(prompt, raw, answer):
        return verify.VerifierResult(verify.REJECT if answer == "5/2" else verify.UNKNOWN)

    assert verify.best_of_n(sampler, n=3, verifiers={"math": reject_five_halves})(_MATH_Q) == "1/2"


# ── the math the docstrings state, reproduced ───────────────────────────────


def test_majority_vote_needs_p_above_one_half():
    assert [round(theory.majority_vote_accuracy(0.7, n), 2) for n in (1, 5, 11, 21)] == [0.70, 0.84, 0.92, 0.97]
    assert [round(theory.majority_vote_accuracy(0.45, n), 2) for n in (1, 5, 11, 21)] == [0.45, 0.41, 0.37, 0.32]


def test_plurality_gains_when_wrong_answers_are_spread():
    got = [round(theory.plurality_vote_accuracy(0.35, n, wrong_values=5), 3) for n in (1, 11, 21)]
    assert got == [0.35, 0.647, 0.804]  # the blueprint rounds the last to 0.81


def test_correlated_samples_cap_the_vote_gain():
    assert round(theory.sample_correlation(2), 2) == 0.33
    assert round(theory.heterogeneous_ceiling(0.6, 2), 3) == 0.637
    assert round(theory.heterogeneous_majority_accuracy(0.6, 2, 11), 3) == 0.629
    assert round(theory.heterogeneous_ceiling(0.6, 50), 3) == 0.924  # the blueprint writes 0.93
    assert round(theory.heterogeneous_majority_accuracy(0.6, 50, 11), 3) == 0.734
    assert theory.heterogeneous_majority_accuracy(0.6, 50, 1) == pytest.approx(0.6)


def test_verifier_precision_caps_best_of_n():
    assert [round(theory.best_of_n_accuracy(0.3, 1.0, 0.0, n), 2) for n in (4, 8, 16)] == [0.76, 0.94, 1.0]
    assert [round(theory.best_of_n_accuracy(0.3, 0.9, 0.1, n), 2) for n in (4, 8)] == [0.65, 0.77]
    assert round(theory.best_of_n_asymptote(0.3, 0.9, 0.1), 2) == 0.79
    assert round(theory.best_of_n_asymptote(0.3, 0.8, 0.3), 2) == 0.53
    assert round(theory.best_of_n_asymptote(0.6, 0.7, 0.5), 2) == 0.68
    assert theory.best_of_n_accuracy(0.6, 0.7, 0.5, 1) == pytest.approx(0.6)


# ── end to end on HCB with a deterministic fake ─────────────────────────────


class FakeModel:
    """Looks the answer key up on the host; right on a seeded share of samples.

    It writes working before its answer, as the measured Qwen baseline did. It
    marks a final line only when the prompt asks for one (the scaffold).
    """

    off_host = False

    def __init__(self, items_list, p_correct):
        self._items = sorted(items_list, key=lambda i: -len(i.prompt))
        self.p = p_correct
        self.calls = 0

    def _item(self, prompt):
        return next(i for i in self._items if prompt.startswith(i.prompt))

    def __call__(self, prompt, index=0):
        self.calls += 1
        item = self._item(prompt)
        right = (zlib.crc32(f"{item.id}|{index}".encode()) % 1000) / 1000 < self.p
        answer = _right(item) if right else _wrong(item, index)
        if item.domain == "code":
            return f"Here is the function.\n```python\n{answer}```"
        if f"{formats.FINAL_MARKER}:" in prompt[len(item.prompt) :]:
            return f"Let me work through it.\n{formats.FINAL_MARKER}: {answer}"
        return f"Let me work through it. I get {answer}."


def _right(item):
    if item.domain in ("reasoning", "tool_use"):
        return ", ".join(item.key)
    if item.domain == "code":
        table = {json.dumps(a): o for a, o in zip(item.key["inputs"], item.key["expected"], strict=True)}
        m = re.search(r"Example: (\w+)\((.*)\) returns (.*)\.\n", item.question)
        table[json.dumps(list(ast.literal_eval(f"({m.group(2)},)")))] = ast.literal_eval(m.group(3))
        return f"import json\n_T = {table!r}\ndef {item.key['function']}(*a):\n    return _T[json.dumps(list(a))]\n"
    return str(item.key)


def _wrong(item, index):
    if item.domain == "reasoning":
        k = 1 + index % (len(item.key) - 1)
        return ", ".join(item.key[k:] + item.key[:k])
    if item.domain == "math":
        return str(Fraction(item.key) + 1 + index % 3)
    if item.domain == "code":
        return f"def {item.key['function']}(*a):\n    return None\n"
    if item.domain == "tool_use":
        return "NONE" if item.key != ["NONE"] else "risk_status"
    return "Not the title"


@pytest.fixture
def registration_file(tmp_path, monkeypatch):
    path = tmp_path / "registrations.jsonl"
    monkeypatch.setenv(hcb.runner.REGISTRATION_ENV, str(path))
    return path


def test_the_fake_baseline_reproduces_the_format_miss_pattern(items):
    report = hcb.run_benchmark(FakeModel(items, 1.0), items, label="fake")
    summary = report.domain_summary()
    assert summary["math"]["outcomes"][scorers.FORMAT_MISS] == summary["math"]["n"]
    assert summary["reasoning"]["outcomes"][scorers.FORMAT_MISS] == summary["reasoning"]["n"]
    assert summary["code"]["accuracy"] == 1.0  # fenced code was always extractable by the scorer


def test_a_technique_comparison_preregisters_runs_and_adjusts_across_the_family(items, registration_file):
    model = FakeModel(items, 0.6)
    baseline = model
    techniques = tcompare.standard_techniques(model, vote.sampler_from_indexed(model), n=5)
    assert set(techniques) == {"scaffold", "extract", "scaffold+extract", "self_consistency@5", "best_of_n@5"}
    result = tcompare.run_technique_comparison(
        items,
        baseline,
        techniques,
        domains=("math", "reasoning"),
        min_effect=0.10,
        evidence="FAKE answerer (host answer key): plumbing only, no gain is measured",
    )
    lines = registration_file.read_text().splitlines()
    assert len(lines) == len(techniques)  # one registration per pair, all before any run
    registered = [json.loads(line)["registered_at"] for line in lines]
    assert max(registered) < result["baseline"]["started_at"]
    rows = result["techniques"]
    # Scaffold alone cannot help: the reply still carries the working.
    assert rows["scaffold"]["comparison"]["domains"]["math"]["treatment_accuracy"] == 0.0
    # Extraction alone cannot help: nothing is marked without the scaffold.
    assert rows["extract"]["comparison"]["domains"]["math"]["treatment_accuracy"] == 0.0
    sx = rows["scaffold+extract"]["comparison"]["domains"]["math"]
    assert sx["baseline_accuracy"] == 0.0 and sx["treatment_accuracy"] > 0.0
    family = result["family_holm"]
    assert set(family) == {f"{t}/{d}" for t in techniques for d in ("math", "reasoning")}
    for key, p in family.items():
        technique, domain = key.split("/")
        assert p >= rows[technique]["comparison"]["domains"][domain]["p_mcnemar"]
    assert result["evidence"].startswith("FAKE")
    assert rows["best_of_n@5"]["calls_per_item"] > rows["scaffold+extract"]["calls_per_item"] == 1.0
    confusion = rows["best_of_n@5"]["verifier"]["math"]
    assert confusion["precision"] == 1.0  # exact value from the question: precision 1 by construction
    assert confusion["accepted"] > 0 and confusion["unknown"] >= 0
    assert "false_reject" in confusion
    # The family-wide Holm reaches the verdict, beside the within-pair one.
    for technique in techniques:
        for domain in ("math", "reasoning"):
            verdict = rows[technique]["family"][domain]
            assert verdict["p_holm_family"] == family[f"{technique}/{domain}"]
            assert verdict["significant_family"] == (
                verdict["p_holm_family"] < hcb.runner.ALPHA
                and rows[technique]["comparison"]["domains"][domain]["ci95"][0] > 0
            )
    # Single-call arms record why each reply was or was not extracted.
    tally = rows["scaffold+extract"]["extraction"]["math"]
    assert sum(tally.values()) == len(_by_domain(items, "math"))
    assert tally.get(extract.MARKED, 0) > 0
    assert sum(rows["extract"]["extraction"]["math"].values()) == len(_by_domain(items, "math"))


def test_a_refused_pair_stays_in_the_family_as_p_one(items, registration_file):
    model = FakeModel(items, 0.6)

    def unreachable(prompt):
        raise ConnectionError("model went away")

    unreachable.off_host = False
    result = tcompare.run_technique_comparison(
        items,
        model,
        {"scaffold+extract": extract.with_extraction(formats.with_scaffold(model)), "broken": unreachable},
        domains=("math", "reasoning"),
        min_effect=0.10,
        evidence="FAKE",
    )
    assert result["techniques"]["broken"]["comparison"] is None
    assert "incomplete" in result["techniques"]["broken"]["refused"]
    assert result["family_holm"]["broken/math"] == 1.0
    assert len(result["family_holm"]) == 4  # the refused pair still counts toward the family size
    assert result["techniques"]["broken"]["family"]["math"]["significant_family"] is False


def test_a_percentage_or_prose_step_is_skipped_not_read_as_a_wrong_equation():
    v = verify.ArithmeticVerifier()
    word = "A buyer orders 35 items. What is the total?\n\nAnswer format: " + _FORMAT_PINS["math"]
    # "20% of 35 = 7" is right; reading only "35 = 7" would REJECT a correct candidate.
    assert v(word, "20% of 35 = 7\nFINAL ANSWER: 7", "7").verdict == verify.UNKNOWN
    assert v(word, "the discount on 35 = 7\nFINAL ANSWER: 7", "7").verdict == verify.UNKNOWN
    # A labelled step is still checked, and a wrong one still rejects.
    assert v(word, "Total: 35 * 1/5 = 7\nFINAL ANSWER: 7", "7").verdict == verify.ACCEPT
    assert v(word, "Total: 35 * 1/5 = 8\nFINAL ANSWER: 8", "8").verdict == verify.REJECT
    assert verify.working_claims("x = 3 + 4 = 7") == [(Fraction(7), Fraction(7))]


def test_verifier_confusion_counts_a_correct_candidate_that_was_rejected():
    item = hcb.Item("m", "math", hcb.OPEN, "Compute the exact value of: (14 / 6)", _FORMAT_PINS["math"], "7/3")
    record = vote.ItemRecord(
        vote.prompt_digest(item.prompt), "math", 2, 0, {}, None, False, "vote", "7/3",
        [
            vote.Candidate(0, "", "7/3", extract.MARKED, verify.REJECT),
            vote.Candidate(1, "", "7/3", extract.MARKED, verify.UNKNOWN),
        ],
    )  # fmt: skip
    table = verify.verifier_confusion([record], [item])["math"]
    assert table["false_reject"] == 1 and table["unknown"] == 1 and table["recall"] == 0.0


def test_verifier_confusion_is_measured_with_the_host_scorer(items):
    # Items that state their expression: there the verifier is exact.
    math_items = [i for i in _by_domain(items, "math") if verify.stated_expression(i.prompt) is not None]
    assert math_items
    log = []
    model = FakeModel(math_items, 0.5)
    wrapped = verify.best_of_n(
        vote.sampler_from_indexed(formats.with_scaffold_sampler(model)),
        n=4,
        verifiers=verify.default_verifiers(),
        log=log,
    )
    for item in math_items:
        wrapped(item.prompt)
    table = verify.verifier_confusion(log, math_items)["math"]
    assert table["candidates"] == 4 * len(math_items)
    assert table["true_accept"] + table["false_accept"] == table["accepted"]
    assert table["false_accept"] == 0
    assert table["recall"] == 1.0


def test_a_technique_comparison_with_a_late_registration_is_refused(items, registration_file):
    model = FakeModel(items, 0.6)
    a = hcb.run_benchmark(model, items, label="base")
    b = hcb.run_benchmark(extract.with_extraction(formats.with_scaffold(model)), items, label="treat")
    late = hcb.preregister(
        hypothesis="late", metric="accuracy", domains=("math",), min_effect=0.1,
        baseline_label="base", treatment_label="treat", items=items,
    )  # fmt: skip
    with pytest.raises(hcb.ComparisonRefused):
        hcb.compare(a, b, late)


# ── package hygiene ─────────────────────────────────────────────────────────

_BANNED_IMPORTS = (
    "socket",
    "urllib",
    "http",
    "httpx",
    "requests",
    "aiohttp",
    "subprocess",
    "execution",
    "brokers",
    "risk",
    "ai.gateway",
)


def test_the_inference_package_opens_no_network_and_touches_no_trading_code():
    for path in sorted((_REPO / "ai" / "inference").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                assert not any(name == b or name.startswith(b + ".") for b in _BANNED_IMPORTS), (path.name, name)


def test_the_cli_refuses_a_model_server_that_is_not_on_this_host():
    from scripts import hcb_techniques

    with pytest.raises(SystemExit):
        hcb_techniques.main(["--base-url", "http://10.0.0.5:11434", "--model", "m", "--dry-run"])
    assert hcb_techniques.main(["--base-url", "http://127.0.0.1:11434", "--model", "m", "--dry-run"]) == 0


def test_the_model_client_cannot_claim_to_be_local_for_a_remote_server():
    from scripts import hcb_techniques

    with pytest.raises(ValueError):
        hcb_techniques.OllamaClient("http://example.com:11434", "m", temperature=0, seed=0, num_predict=8, timeout=1)
    with pytest.raises(ValueError):
        hcb_techniques.OllamaClient("https://127.0.0.1:11434", "m", temperature=0, seed=0, num_predict=8, timeout=1)
    client = hcb_techniques.OllamaClient(
        "http://127.0.0.1:11434", "m", temperature=0.7, seed=10, num_predict=8, timeout=1
    )
    assert client.off_host is False


def test_the_model_client_sends_the_same_options_to_every_arm():
    import io

    from scripts import hcb_techniques

    sent = []

    class _Opener:
        def open(self, request, timeout):
            sent.append(json.loads(request.data.decode()))
            return io.BytesIO(json.dumps({"response": "ok"}).encode())

    client = hcb_techniques.OllamaClient(
        "http://127.0.0.1:11434", "m", temperature=0.7, seed=10, num_predict=8, timeout=1
    )
    client._opener = _Opener()
    assert client("p") == "ok"
    assert hcb_techniques.ClientSampler(client)("p", 3) == "ok"
    assert [s["options"] for s in sent] == [
        {"temperature": 0.7, "seed": 10, "num_predict": 8},
        {"temperature": 0.7, "seed": 13, "num_predict": 8},
    ]


def test_the_cli_runs_only_the_requested_techniques():
    import argparse

    from scripts import hcb_techniques

    parser = argparse.ArgumentParser()
    names = {"scaffold": 1, "scaffold+extract": 2, "best_of_n@5": 3}
    pick = hcb_techniques._selected(names, argparse.Namespace(techniques="best_of_n,scaffold"), parser)
    assert set(pick) == {"best_of_n@5", "scaffold"}
    assert hcb_techniques._selected(names, argparse.Namespace(techniques="all"), parser) is names
    with pytest.raises(SystemExit):
        hcb_techniques._selected(names, argparse.Namespace(techniques="debate"), parser)
