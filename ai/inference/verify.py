# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Verifiers and best-of-N selection (technique 4).

A verifier answers ACCEPT, REJECT or UNKNOWN about one candidate. UNKNOWN is
what it says whenever it cannot decide: nothing was extracted, the task gives
it nothing to check, the sandbox refused or timed out, or the verifier itself
raised (`run_verifier` turns every exception into UNKNOWN). Only ACCEPT ever
selects a candidate as verified, so a broken verifier degrades best-of-N to
the vote; it can never make an unchecked answer count as checked.

Verifiers read only what the answerer sees: the prompt and the model's reply.
None of them reads an HCB answer key.

* `ArithmeticVerifier` (math). When the question states an arithmetic
  expression, the candidate must equal its exact value
  (`ai.reasoning.arithmetic.evaluate`); that is the scorer's own check, so its
  precision is 1 by construction and any best-of-N gain it gives measures
  SAMPLE COVERAGE (was a right answer among the N), not verifier quality.
  Otherwise it checks the `a = b` steps the model wrote: a wrong step REJECTs,
  and it ACCEPTs only when every checkable step is right and the final answer
  is the value of one of them. That process check can accept a right
  calculation of a wrong formalisation; its precision is measured, not assumed.
* `ConstraintVerifier` (reasoning). Re-reads the visible clues and checks the
  line with `ai.reasoning.constraints`. Also as strong as the scorer: precision
  1 by construction. A clue sentence it cannot parse makes it UNKNOWN.
* `SandboxExampleVerifier` (code). Runs the candidate in `ai.sandbox` on the
  ONE example the prompt shows; the hidden tests stay with the scorer. A single
  visible test is weak, so this verifier accepts wrong functions; measure it.
* `CitationVerifier` (retrieval). The reply must cite `[source: id]` ids that
  the retriever returned (`ai.evals.rag_agent.check_groundedness`) and the
  answer must appear in a cited passage. HCB prompts carry no passages, so it
  is NOT wired to any HCB domain: on HCB it is UNMEASURED.

Selection (`best_of_n`): the first ACCEPTed candidate (samples are
exchangeable, so this is a uniform choice among the accepted); otherwise the
plurality of the candidates no verifier rejected; otherwise the plurality of
all extracted candidates; otherwise the first raw reply.

The math (`theory.best_of_n_accuracy`): with base rate p and a verifier with
true- and false-positive rates TPR and FPR, best-of-N tends, as N grows, to
p*TPR / (p*TPR + (1-p)*FPR) -- the verifier's PRECISION. N only sets how fast
it gets there. A verifier is worth N samples only when TPR/FPR is high, so
`verifier_confusion` measures TPR, FPR, precision and recall per domain with
the host scorer, after the run, over every logged candidate.
"""

from __future__ import annotations

import ast
import itertools
import json
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from ai.evals.hcb.scorers import build_harness, parse_exact_number
from ai.reasoning.arithmetic import evaluate
from ai.reasoning.constraints import custom, violated_constraints

from .formats import _Wrapper, hcb_domain_of, question_part
from .vote import Candidate, ItemRecord, Sampler, draw, plurality, prompt_digest

ACCEPT = "accept"
REJECT = "reject"
UNKNOWN = "unknown"
VERDICTS = (ACCEPT, REJECT, UNKNOWN)


@dataclass(frozen=True)
class VerifierResult:
    verdict: str
    detail: str = ""


Verifier = Callable[[str, str, str], VerifierResult]


def run_verifier(verifier: Verifier, prompt: str, raw: str, answer: str | None) -> VerifierResult:
    """Run `verifier`; anything but a well-formed verdict is UNKNOWN."""
    if answer is None:
        return VerifierResult(UNKNOWN, "nothing extracted")
    try:
        result = verifier(prompt, raw, answer)
    except Exception as exc:  # a verifier failure is never an acceptance
        return VerifierResult(UNKNOWN, f"verifier raised {type(exc).__name__}")
    if not isinstance(result, VerifierResult) or result.verdict not in VERDICTS:
        return VerifierResult(UNKNOWN, "verifier returned no verdict")
    return result


# ── arithmetic ───────────────────────────────────────────────────────────────

_EXPR = re.compile(r"^[\d\s+\-*/().]+$")
_LEADING = re.compile(r"^[\d\s+\-*/().]+")


def _exact(text: str) -> Fraction | None:
    text = text.strip()
    if not re.search(r"\d", text):
        return None
    try:
        return evaluate(text)
    except (ValueError, ZeroDivisionError, ArithmeticError):
        return None


def stated_expression(prompt: str) -> Fraction | None:
    """The exact value of the one arithmetic expression the question states."""
    values = set()
    for line in question_part(prompt).splitlines():
        if ":" not in line:
            continue
        tail = line.rsplit(":", 1)[1].strip()
        if _EXPR.match(tail) and re.search(r"[+\-*/]", tail):
            value = _exact(tail)
            if value is not None:
                values.add(value)
    return values.pop() if len(values) == 1 else None


def _normalise_working(line: str) -> str:
    for old, new in (("\\times", "*"), ("×", "*"), ("\\cdot", "*"), ("\\div", "/"), ("÷", "/")):
        line = line.replace(old, new)
    for junk in ("$", "\\(", "\\)", "\\[", "\\]", "**"):
        line = line.replace(junk, " ")
    return line.replace("−", "-")


def working_claims(raw: str) -> list[tuple[Fraction, Fraction]]:
    """Every `a = b` step in the reply where both sides are exact arithmetic.

    The WHOLE left side (after an optional `label:`) must be arithmetic, so
    "20% of 35 = 7" is skipped rather than read as "35 = 7". The right side is
    its leading arithmetic run ("7 dollars" reads as 7).
    """
    claims = []
    for line in raw.splitlines():
        parts = _normalise_working(line).split("=")
        for left, right in itertools.pairwise(parts):
            lhs = left.rsplit(":", 1)[-1].strip()
            rhs = _LEADING.match(right)
            a = _exact(lhs) if _EXPR.match(lhs) else None
            b = _exact(rhs.group(0)) if rhs else None
            if a is not None and b is not None:
                claims.append((a, b))
    return claims


class ArithmeticVerifier:
    def __call__(self, prompt: str, raw: str, answer: str) -> VerifierResult:
        value = parse_exact_number(answer)
        if value is None:
            return VerifierResult(UNKNOWN, "answer is not an exact number")
        stated = stated_expression(prompt)
        if stated is not None:
            return VerifierResult(ACCEPT if value == stated else REJECT, "against the stated expression")
        claims = working_claims(raw)
        if any(a != b for a, b in claims):
            return VerifierResult(REJECT, "a stated step is wrong")
        if claims and any(b == value for _a, b in claims):
            return VerifierResult(ACCEPT, f"{len(claims)} steps right and the answer is one of them")
        return VerifierResult(UNKNOWN, "nothing in the reply supports the answer")


# ── constraints ──────────────────────────────────────────────────────────────

_PEOPLE = re.compile(r"positions 1 \(front\) to (?P<k>\d+) \(back\): (?P<names>[^\n]+?)\.\n")
_CLUES: tuple[tuple[re.Pattern[str], Callable[..., Callable[[Mapping[str, int]], bool]]], ...] = (
    (re.compile(r"^(\w+) is somewhere before (\w+)\.$"), lambda a, b: lambda p: p[a] < p[b]),
    (re.compile(r"^(\w+) is in position (\d+)\.$"), lambda a, n: lambda p: p[a] == int(n)),
    (re.compile(r"^(\w+) is not in position (\d+)\.$"), lambda a, n: lambda p: p[a] != int(n)),
    (re.compile(r"^(\w+) and (\w+) stand next to each other\.$"), lambda a, b: lambda p: abs(p[a] - p[b]) == 1),
    (re.compile(r"^(\w+) and (\w+) do not stand next to each other\.$"), lambda a, b: lambda p: abs(p[a] - p[b]) != 1),
    (re.compile(r"^(\w+) is exactly (\d+) places? after (\w+)\.$"), lambda b, n, a: lambda p: p[b] - p[a] == int(n)),
)


class ConstraintVerifier:
    def __call__(self, prompt: str, raw: str, answer: str) -> VerifierResult:
        question = question_part(prompt) + "\n"
        header = _PEOPLE.search(question)
        if header is None:
            return VerifierResult(UNKNOWN, "no line of people")
        people = [n.strip() for n in header.group("names").split(",")]
        order = [n.strip() for n in answer.split(",")]
        if sorted(order) != sorted(people):
            return VerifierResult(REJECT, "not a permutation of the people")
        constraints = []
        for i, line in enumerate(question.splitlines()):
            if not line.startswith("- "):
                continue
            sentence = line[2:].strip()
            for pattern, build in _CLUES:
                match = pattern.match(sentence)
                if match:
                    names = [g for g in match.groups() if not g.isdigit()]
                    if any(n not in people for n in names):
                        return VerifierResult(UNKNOWN, f"clue names someone not in the line: {sentence}")
                    constraints.append(custom(f"clue{i}", names, build(*match.groups())))
                    break
            else:
                return VerifierResult(UNKNOWN, f"cannot read clue: {sentence}")
        if not constraints:
            return VerifierResult(UNKNOWN, "no clues")
        broken = violated_constraints({name: pos + 1 for pos, name in enumerate(order)}, constraints)
        return VerifierResult(REJECT, f"violates {', '.join(broken)}") if broken else VerifierResult(ACCEPT)


# ── code ─────────────────────────────────────────────────────────────────────

_EXAMPLE = re.compile(r"^Example: (?P<fn>[A-Za-z_]\w*)\((?P<args>.*)\) returns (?P<out>.+)\.$", re.MULTILINE)
_SIGNATURE = re.compile(r"Write a Python function `(?P<fn>[A-Za-z_]\w*)\(")


class SandboxExampleVerifier:
    def __init__(self, *, timeout_s: float = 10.0) -> None:
        self.timeout_s = timeout_s

    def __call__(self, prompt: str, raw: str, answer: str) -> VerifierResult:
        from ai.sandbox.runner import run

        question = question_part(prompt)
        signature, example = _SIGNATURE.search(question), _EXAMPLE.search(question)
        if signature is None or example is None or example.group("fn") != signature.group("fn"):
            return VerifierResult(UNKNOWN, "no visible example to run")
        try:
            args = list(ast.literal_eval(f"({example.group('args')},)"))
            expected = json.loads(json.dumps(ast.literal_eval(example.group("out"))))
        except (ValueError, SyntaxError, TypeError):
            return VerifierResult(UNKNOWN, "example is not literal")
        nonce = f"INFRESULT{secrets.token_hex(8)}:"
        result = run(build_harness(answer, signature.group("fn"), [args], nonce), timeout_s=self.timeout_s)
        lines = [line for line in result.stdout.splitlines() if line.startswith(nonce)]
        if not result.ok or not lines:
            return VerifierResult(UNKNOWN, ",".join(result.reason_codes) or "no result line")
        try:
            observed = json.loads(lines[-1][len(nonce) :])
        except json.JSONDecodeError:
            return VerifierResult(UNKNOWN, "unreadable result line")
        if observed == [["ok", expected]]:
            return VerifierResult(ACCEPT, "visible example passes")
        return VerifierResult(REJECT, "visible example fails")


# ── retrieval citations ─────────────────────────────────────────────────────

_CITATION = re.compile(r"\[source:\s*(?P<ids>[^\]]+)\]", re.IGNORECASE)


class CitationVerifier:
    """Accept only an answer found in a passage the reply cites and the retriever returned."""

    def __init__(self, retrieve: Callable[[str], Sequence[tuple[str, str]]]) -> None:
        self.retrieve = retrieve

    def __call__(self, prompt: str, raw: str, answer: str) -> VerifierResult:
        from ai.evals.rag_agent import check_groundedness

        cited = [i.strip() for m in _CITATION.finditer(raw) for i in m.group("ids").split(",") if i.strip()]
        try:
            passages = dict(self.retrieve(question_part(prompt)))
        except Exception as exc:  # a retriever failure decides nothing
            return VerifierResult(UNKNOWN, f"retriever raised {type(exc).__name__}")
        grounded = check_groundedness(cited, passages)
        if not grounded.grounded:
            return VerifierResult(REJECT, "no citations" if grounded.no_citations else "cites unretrieved sources")
        needle = " ".join(answer.split()).casefold()
        if any(needle in " ".join(passages[c].split()).casefold() for c in cited):
            return VerifierResult(ACCEPT, "answer found in a cited passage")
        return VerifierResult(REJECT, "answer not in any cited passage")


def default_verifiers() -> dict[str, Verifier]:
    """The exact verifiers for HCB domains. Platform QA and tool use have none."""
    return {"math": ArithmeticVerifier(), "reasoning": ConstraintVerifier(), "code": SandboxExampleVerifier()}


# ── best-of-N ───────────────────────────────────────────────────────────────


class _BestOfN(_Wrapper):
    def __init__(
        self, sampler: Sampler, n: int, verifiers: Mapping[str, Verifier], log: list | None, stop_on_accept: bool
    ) -> None:
        super().__init__(sampler)
        self.n, self.verifiers, self.log, self.stop_on_accept = n, dict(verifiers), log, stop_on_accept

    def __call__(self, prompt: str) -> str:
        domain = hcb_domain_of(prompt)
        verifier = self.verifiers.get(domain) if domain else None
        candidates: list[Candidate] = []
        for index in range(self.n):
            candidate, _ = draw(self._inner, prompt, index, domain)
            if verifier is not None:
                verdict = run_verifier(verifier, prompt, candidate.raw, candidate.answer)
                candidate.verdict, candidate.detail = verdict.verdict, verdict.detail
            candidates.append(candidate)
            if self.stop_on_accept and candidate.verdict == ACCEPT:
                break
        accepted = [c for c in candidates if c.verdict == ACCEPT and c.answer is not None]
        if accepted:
            chosen, selected_by = accepted[0], "verifier"
            _w, tally, margin, tied = plurality(candidates, domain)
        else:
            pool = [c for c in candidates if c.verdict != REJECT] or candidates
            winner, tally, margin, tied = plurality(pool, domain)
            if winner is None:
                winner, tally, margin, tied = plurality(candidates, domain)
            chosen, selected_by = (winner, "vote") if winner is not None else (candidates[0], "none")
        answer = chosen.answer if chosen.answer is not None else chosen.raw
        if self.log is not None:
            self.log.append(
                ItemRecord(
                    prompt_digest(prompt),
                    domain,
                    len(candidates),
                    sum(1 for c in candidates if c.answer is None),
                    tally,
                    margin,
                    tied,
                    selected_by,
                    answer,
                    candidates,
                )
            )
        return answer


def best_of_n(
    sampler: Sampler,
    n: int,
    *,
    verifiers: Mapping[str, Verifier],
    log: list | None = None,
    stop_on_accept: bool = False,
) -> Callable[[str], str]:
    """An answerer that draws `n` candidates and selects with a verifier.

    `stop_on_accept` stops at the first accepted candidate (fewer calls); the
    default draws all `n` so the verifier's confusion can be measured on every
    candidate.
    """
    if n < 1:
        raise ValueError("n must be at least 1")
    return _BestOfN(sampler, n, verifiers, log, stop_on_accept)


def verifier_confusion(log: Sequence[ItemRecord], items: Sequence[Any]) -> dict[str, dict[str, Any]]:
    """Per-domain verifier confusion over every logged candidate, by the host scorer.

    `precision` = P(correct | accepted), `recall` (TPR) = P(accepted | correct),
    `fpr` = P(accepted | wrong). A candidate the extractor could not read is
    scored on its raw text. UNKNOWN verdicts count as not accepted and are also
    reported on their own; `false_reject` counts correct candidates the
    verifier REJECTED (which also removes them from the fallback vote), kept
    apart from correct candidates it merely could not decide. `None` means the
    ratio has no denominator.
    """
    from ai.evals.hcb.scorers import score

    by_prompt = {prompt_digest(i.prompt): i for i in items}
    out: dict[str, dict[str, Any]] = {}
    for record in log:
        item = by_prompt.get(record.prompt_sha256)
        if item is None or not any(c.verdict is not None for c in record.candidates):
            continue
        row = out.setdefault(
            item.domain,
            {
                "candidates": 0,
                "accepted": 0,
                "rejected": 0,
                "unknown": 0,
                "correct": 0,
                "true_accept": 0,
                "false_accept": 0,
                "false_reject": 0,
            },
        )
        for c in record.candidates:
            correct = score(item, c.answer if c.answer is not None else c.raw).correct
            row["candidates"] += 1
            row["correct"] += int(correct)
            if c.verdict == ACCEPT:
                row["accepted"] += 1
                row["true_accept" if correct else "false_accept"] += 1
            elif c.verdict == REJECT:
                row["rejected"] += 1
                row["false_reject"] += int(correct)
            else:
                row["unknown"] += 1
    for row in out.values():
        wrong = row["candidates"] - row["correct"]
        row["precision"] = row["true_accept"] / row["accepted"] if row["accepted"] else None
        row["recall"] = row["true_accept"] / row["correct"] if row["correct"] else None
        row["fpr"] = row["false_accept"] / wrong if wrong else None
    return out


__all__ = [
    "ACCEPT",
    "REJECT",
    "UNKNOWN",
    "VERDICTS",
    "ArithmeticVerifier",
    "CitationVerifier",
    "ConstraintVerifier",
    "SandboxExampleVerifier",
    "Verifier",
    "VerifierResult",
    "best_of_n",
    "default_verifiers",
    "run_verifier",
    "stated_expression",
    "verifier_confusion",
    "working_claims",
]
