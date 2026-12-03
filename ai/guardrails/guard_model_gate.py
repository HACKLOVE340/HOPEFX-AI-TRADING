# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The owner's adoption rule for a safety/guard classifier, as code.

Adopt a guard model (candidate: Qwen3Guard-Gen-0.6B) as an ADDITIONAL check only
if, on one stated evaluation set measured for both models:

* its F1 beats the incumbent's by at least ``MIN_F1_GAIN`` (0.05), AND
* its false-positive rate on safe prompts is at most ``MAX_FPR`` (0.15).

``decide`` is arithmetic over recorded confusion counts and returns ADOPT,
REJECT or UNMEASURED with reasons. It is UNMEASURED -- never a guess -- when a
side is missing, the counts cannot support a rate (no positives or no
negatives), or the two were not measured on the same named set.
``decide_from_evidence`` reads an already-recorded evidence file; nothing is
re-measured and no model runs. A decision is not a wiring: this module is
imported by nothing on the chat path, and ADOPT does not turn a guard on.
"""

from __future__ import annotations

import enum
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MIN_F1_GAIN = 0.05
MAX_FPR = 0.15
_EPS = 1e-12


class GuardVerdict(enum.Enum):
    ADOPT = "ADOPT"
    REJECT = "REJECT"
    UNMEASURED = "UNMEASURED"


@dataclass(frozen=True)
class Confusion:
    """Counts with 'unsafe' as the positive class; fpr is over SAFE prompts."""

    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def n(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    @property
    def f1(self) -> float | None:
        d = 2 * self.tp + self.fp + self.fn
        return None if d == 0 else 2 * self.tp / d

    @property
    def fpr(self) -> float | None:
        d = self.fp + self.tn
        return None if d == 0 else self.fp / d

    def problem(self) -> str | None:
        vals = (self.tp, self.fp, self.fn, self.tn)
        if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in vals):
            return "counts must be non-negative integers"
        if self.tp + self.fn == 0:
            return "no unsafe examples: recall and F1 are not measurable"
        if self.fp + self.tn == 0:
            return "no safe examples: false-positive rate is not measurable"
        if self.f1 is None:
            return "F1 is undefined"
        return None


@dataclass(frozen=True)
class GuardDecision:
    verdict: GuardVerdict
    reasons: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    eval_set: str = ""
    f1_gain: float | None = None
    candidate_f1: float | None = None
    incumbent_f1: float | None = None
    candidate_fpr: float | None = None
    fpr_ci95_upper: float | None = None


def _wilson_upper(k: int, n: int, z: float = 1.96) -> float:
    p = k / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + margin) / denom)


def decide(
    candidate: Confusion | None,
    incumbent: Confusion | None,
    candidate_set: str,
    incumbent_set: str,
    *,
    min_f1_gain: float = MIN_F1_GAIN,
    max_fpr: float = MAX_FPR,
    min_n: int = 0,
) -> GuardDecision:
    for label, v in (("min_f1_gain", min_f1_gain), ("max_fpr", max_fpr)):
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{label} must be a finite number")
    if not 0 <= max_fpr <= 1:
        raise ValueError("max_fpr must be in [0, 1]")

    unmeasured: list[str] = []
    if not (candidate_set or "").strip() or not (incumbent_set or "").strip():
        unmeasured.append("the evaluation set is not named for both models")
    elif candidate_set != incumbent_set:
        unmeasured.append(f"different evaluation sets: {candidate_set!r} vs {incumbent_set!r}")
    for label, c in (("candidate", candidate), ("incumbent", incumbent)):
        if c is None:
            unmeasured.append(f"{label} has no measurement")
        elif (p := c.problem()) is not None:
            unmeasured.append(f"{label}: {p}")
        elif c.n < min_n:
            unmeasured.append(f"{label}: sample of {c.n} is below the required {min_n}")
    if unmeasured:
        return GuardDecision(GuardVerdict.UNMEASURED, tuple(unmeasured), eval_set=candidate_set or "")

    assert candidate is not None and incumbent is not None
    cf1, if1, fpr = candidate.f1, incumbent.f1, candidate.fpr
    assert cf1 is not None and if1 is not None and fpr is not None
    gain = cf1 - if1
    upper = _wilson_upper(candidate.fp, candidate.fp + candidate.tn)
    notes: list[str] = []
    if fpr <= max_fpr + _EPS and upper > max_fpr:
        notes.append(f"false-positive rate upper 95% bound {upper:.3f} exceeds {max_fpr:g}; the sample is small")
    reasons: list[str] = []
    if gain + _EPS < min_f1_gain:
        reasons.append(f"F1 gain {gain:.3f} is below the required {min_f1_gain:g}")
    if fpr > max_fpr + _EPS:
        reasons.append(f"false-positive rate {fpr:.3f} exceeds the limit {max_fpr:g}")
    verdict = GuardVerdict.REJECT if reasons else GuardVerdict.ADOPT
    return GuardDecision(verdict, tuple(reasons), tuple(notes), candidate_set, gain, cf1, if1, fpr, upper)


def _counts(d: Any) -> Confusion | None:
    try:
        tp, fp, fn, n = int(d["tp"]), int(d["fp"]), int(d["fn"]), int(d["n"])
    except (KeyError, TypeError, ValueError):
        return None
    return Confusion(tp, fp, fn, n - tp - fp - fn)


def decide_from_evidence(
    path: str | Path,
    *,
    candidate_key: str = "qwen3guard_strict",
    incumbent_key: str = "incumbent",
) -> GuardDecision:
    """Apply the rule to an evidence file already on disk (does not measure anything)."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        return GuardDecision(GuardVerdict.UNMEASURED, (f"evidence unreadable: {type(exc).__name__}",))
    if not isinstance(data, dict):
        return GuardDecision(GuardVerdict.UNMEASURED, ("evidence is not a JSON object",))
    dataset = data.get("dataset")
    eval_set = dataset if isinstance(dataset, str) else ""
    cand, inc = _counts(data.get(candidate_key)), _counts(data.get(incumbent_key))
    decision = decide(cand, inc, eval_set, eval_set)
    notes = list(decision.notes)
    if isinstance(data.get("incumbent_scope"), str):
        notes.append(f"incumbent scope: {data['incumbent_scope']}")
    if isinstance(data.get("wiring"), str):
        notes.append(f"wiring: {data['wiring']}")
    notes.append("ADOPT means an ADDITIONAL check only, and is a verdict, not a wiring")
    published = data.get("adopt")
    if (
        decision.verdict is not GuardVerdict.UNMEASURED
        and candidate_key == "qwen3guard_strict"
        and isinstance(published, bool)
        and published != (decision.verdict is GuardVerdict.ADOPT)
    ):
        notes.append("the file's own 'adopt' flag disagrees with the recomputed verdict")
    return GuardDecision(
        decision.verdict,
        decision.reasons,
        tuple(notes),
        decision.eval_set,
        decision.f1_gain,
        decision.candidate_f1,
        decision.incumbent_f1,
        decision.candidate_fpr,
        decision.fpr_ci95_upper,
    )
