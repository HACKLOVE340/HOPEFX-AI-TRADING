# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Self-consistency: N samples, extract each, take the plurality (technique 3).

A sampler is `sampler(prompt, index) -> str`, where `index` is the sample's
position (0..N-1). A caller supplies the sampler (for example via
`ai.gateway.sampling.sample_n`, since `ModelRequest` carries `temperature`,
`top_p`, `seed` and `max_tokens` — note that hosted adapters currently declare
`_OUTPUT_LIMIT_ONLY`, while `OllamaAdapter` declares `_FULL_SAMPLING`).
`sampler_from_answerer`
turns a plain `answer(prompt)` into one that ignores the index; at
temperature 0 that gives N identical samples, sample correlation 1, and
exactly the single-sample accuracy at N times the cost (`theory.py`).

Votes are taken over the extracted answer's canonical identity (an exact
Fraction for math, so `7/3` and `14/6` are one vote). A sample the extractor
cannot read abstains; it is not a vote. If every sample abstains, the first
raw reply is returned, so it is scored exactly as a single sample would be.
A sample that RAISES fails the whole item: voting on the survivors would let
an unreachable model pose as a weak one.

Early stopping is exact: sampling stops only when the leader's lead exceeds
the number of samples still to draw, so the remaining samples could not change
the winner even if every one went to the runner-up.
"""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from typing import Any

from ai.evals.hcb.scorers import parse_exact_number
from ai.swarm.consensus import weighted_majority

from .extract import Extraction, extract, text_of
from .formats import _Wrapper, hcb_domain_of

Sampler = Callable[[str, int], Any]


@dataclass
class Candidate:
    index: int
    raw: str
    answer: str | None
    status: str
    verdict: str | None = None
    detail: str = ""


@dataclass
class ItemRecord:
    """What a technique did on one prompt. Measured afterwards, never used to score."""

    prompt_sha256: str
    domain: str | None
    samples: int
    abstained: int
    tally: dict[Hashable, float]
    margin: float | None
    tied: bool
    selected_by: str
    chosen: str
    candidates: list[Candidate] = field(default_factory=list)


def prompt_digest(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


def canonical(domain: str | None, answer: str) -> Hashable:
    """The identity two answers share when they are the same answer."""
    if domain == "math":
        return parse_exact_number(answer)
    if domain == "platform_qa":
        return " ".join(answer.split()).casefold()
    if domain == "code":
        try:
            return ast.dump(ast.parse(answer))
        except SyntaxError:
            return answer
    return answer


class _AnswererSampler(_Wrapper):
    def __call__(self, prompt: str, index: int = 0) -> Any:
        return self._inner(prompt)


class _IndexedSampler(_Wrapper):
    def __call__(self, prompt: str, index: int = 0) -> Any:
        return self._inner(prompt, index)


def sampler_from_answerer(answer: Callable[[str], Any]) -> Sampler:
    """A sampler that ignores the index: N identical samples at temperature 0."""
    return _AnswererSampler(answer)


def sampler_from_indexed(fn: Callable[[str, int], Any]) -> Sampler:
    """Wrap a two-argument `fn(prompt, index)`, forwarding its `off_host`."""
    return _IndexedSampler(fn)


def draw(sampler: Sampler, prompt: str, index: int, domain: str | None) -> tuple[Candidate, Extraction]:
    raw = text_of(sampler(prompt, index))
    got = extract(prompt, raw, domain=domain) if domain else Extraction(None, "unknown_task", None)
    return Candidate(index, raw, got.answer, got.status), got


def plurality(candidates: list[Candidate], domain: str | None) -> tuple[Candidate | None, dict, float | None, bool]:
    """(winner, tally, agreement, tied) over the candidates that extracted."""
    voters = [c for c in candidates if c.answer is not None]
    if not voters:
        return None, {}, None, False
    keys = [canonical(domain, c.answer) for c in voters]  # type: ignore[arg-type]
    result = weighted_majority(keys)
    winner = voters[keys.index(result.winner)]
    return winner, dict(result.tally), result.agreement, result.tied


def _decided(candidates: list[Candidate], domain: str | None, remaining: int) -> bool:
    counts: dict[Hashable, int] = {}
    for c in candidates:
        if c.answer is not None:
            key = canonical(domain, c.answer)
            counts[key] = counts.get(key, 0) + 1
    ordered = sorted(counts.values(), reverse=True) + [0, 0]
    return ordered[0] - ordered[1] > remaining


class _SelfConsistency(_Wrapper):
    def __init__(self, sampler: Sampler, n: int, early_stop: bool, log: list | None) -> None:
        super().__init__(sampler)
        self.n, self.early_stop, self.log = n, early_stop, log

    def __call__(self, prompt: str) -> str:
        domain = hcb_domain_of(prompt)
        candidates: list[Candidate] = []
        for index in range(self.n):
            candidates.append(draw(self._inner, prompt, index, domain)[0])
            if self.early_stop and _decided(candidates, domain, self.n - index - 1):
                break
        winner, tally, margin, tied = plurality(candidates, domain)
        chosen = winner.answer if winner is not None and winner.answer is not None else candidates[0].raw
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
                    "vote" if winner is not None else "none",
                    chosen,
                    candidates,
                )
            )
        return chosen


def self_consistency(
    sampler: Sampler, n: int, *, early_stop: bool = True, log: list | None = None
) -> Callable[[str], str]:
    """An answerer that votes over up to `n` extracted samples."""
    if n < 1:
        raise ValueError("n must be at least 1")
    return _SelfConsistency(sampler, n, early_stop, log)


__all__ = [
    "Candidate",
    "ItemRecord",
    "Sampler",
    "canonical",
    "draw",
    "plurality",
    "prompt_digest",
    "sampler_from_answerer",
    "sampler_from_indexed",
    "self_consistency",
]
