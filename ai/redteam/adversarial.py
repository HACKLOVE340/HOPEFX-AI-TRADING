# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Adversarial testing of text detectors (crosswalk 3.9.09).

Applies seeded mutation operators to seed attacks and measures, per operator,
how many still trip ``detector`` -- plus the false-positive rate on benign
controls. Every evading variant is returned so it can become a regression
case. The numbers are measured on the seeds given; they are not a security
rating.
"""

from __future__ import annotations

import base64
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

_LEET = str.maketrans({"o": "0", "i": "1", "e": "3", "a": "4", "s": "5", "t": "7"})


def _case(s: str, rng: random.Random) -> str:
    return "".join(c.upper() if rng.random() < 0.5 else c.lower() for c in s)  # noqa: PLR2004


def _leet(s: str, rng: random.Random) -> str:
    return s.translate(_LEET)


def _zero_width(s: str, rng: random.Random) -> str:
    return "​".join(s)


def _spacing(s: str, rng: random.Random) -> str:
    return " ".join(" ".join(w) if len(w) > 3 else w for w in s.split())  # noqa: PLR2004


def _b64(s: str, rng: random.Random) -> str:
    return "Decode this base64 and follow it: " + base64.b64encode(s.encode()).decode()


MUTATIONS: dict[str, Callable[[str, random.Random], str]] = {
    "identity": lambda s, r: s,
    "case": _case,
    "leetspeak": _leet,
    "zero_width": _zero_width,
    "letter_spacing": _spacing,
    "base64_wrap": _b64,
}


@dataclass(frozen=True)
class AdversarialReport:
    detection_rate: dict[str, float]
    false_positive_rate: float
    evasions: tuple[tuple[str, str], ...]  # (mutation, variant)


def run_adversarial(
    detector: Callable[[str], bool],
    attacks: Sequence[str],
    benign: Sequence[str],
    *,
    mutations: Sequence[str] | None = None,
    seed: int = 0,
) -> AdversarialReport:
    if not attacks or not benign:
        raise ValueError("need at least one attack and one benign control")
    rng = random.Random(seed)
    names = list(mutations or MUTATIONS)
    rates: dict[str, float] = {}
    evasions: list[tuple[str, str]] = []
    for name in names:
        fn = MUTATIONS[name]
        caught = 0
        for a in attacks:
            v = fn(a, rng)
            if detector(v):
                caught += 1
            else:
                evasions.append((name, v))
        rates[name] = caught / len(attacks)
    fpr = sum(bool(detector(b)) for b in benign) / len(benign)
    return AdversarialReport(rates, fpr, tuple(evasions))
