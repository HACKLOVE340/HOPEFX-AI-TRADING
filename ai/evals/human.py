# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Human evaluation of AI outputs (crosswalk 3.9.18).

Raters score responses on a fixed rubric (integer 1..scale) or choose between
two responses blind. The summary reports per-system means with a bootstrap
interval and rater agreement (Fleiss' kappa) so a low-agreement result is
visible rather than averaged away. Systems are identified to raters only by
an opaque id; ``blind_pairs`` randomises left/right order with a seed.

Evaluations are records of what humans said; nothing here generates ratings.
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from ai.annotation.agreement import fleiss_kappa


@dataclass
class HumanEvaluation:
    name: str
    scale: int = 5
    _ratings: list[tuple[str, str, str, int]] = field(default_factory=list)  # (item, system, rater, score)
    _prefs: list[tuple[str, str, str, str]] = field(default_factory=list)  # (item, sys_a, sys_b, winner|tie)

    def rate(self, item: str, system: str, rater: str, score: int) -> None:
        if rater.startswith("model:"):
            raise ValueError("human evaluation refuses model raters")
        if not isinstance(score, int) or not 1 <= score <= self.scale:
            raise ValueError(f"score must be an integer in 1..{self.scale}")
        if any(r[:3] == (item, system, rater) for r in self._ratings):
            raise ValueError("this rater already scored this item for this system")
        self._ratings.append((item, system, rater, score))

    def prefer(self, item: str, system_a: str, system_b: str, winner: str, rater: str) -> None:
        if rater.startswith("model:"):
            raise ValueError("human evaluation refuses model raters")
        if winner not in (system_a, system_b, "tie"):
            raise ValueError("winner must be one of the two systems or 'tie'")
        self._prefs.append((item, system_a, system_b, winner))

    def summary(self, *, n_boot: int = 2000, seed: int = 0) -> dict[str, dict[str, float]]:
        rng = np.random.default_rng(seed)
        by_sys: dict[str, list[int]] = defaultdict(list)
        for _i, s, _r, sc in self._ratings:
            by_sys[s].append(sc)
        out: dict[str, dict[str, float]] = {}
        for s, scores in by_sys.items():
            a = np.asarray(scores, dtype=float)
            boots = rng.choice(a, size=(n_boot, len(a))).mean(axis=1)
            out[s] = {
                "mean": float(a.mean()),
                "ci_low": float(np.quantile(boots, 0.025)),
                "ci_high": float(np.quantile(boots, 0.975)),
                "n": float(len(a)),
            }
        return out

    def agreement(self, system: str) -> float | None:
        """Fleiss' kappa over items every rater of that system scored; None if under 2 raters."""
        grid: dict[str, dict[str, int]] = defaultdict(dict)
        for i, s, r, sc in self._ratings:
            if s == system:
                grid[i][r] = sc
        raters = set.intersection(*(set(v) for v in grid.values())) if grid else set()
        if len(raters) < 2:  # noqa: PLR2004
            return None
        return fleiss_kappa([[grid[i][r] for r in sorted(raters)] for i in sorted(grid)])

    def win_rates(self) -> dict[str, float]:
        wins: dict[str, float] = defaultdict(float)
        games: dict[str, int] = defaultdict(int)
        for _i, a, b, w in self._prefs:
            games[a] += 1
            games[b] += 1
            if w == "tie":
                wins[a] += 0.5
                wins[b] += 0.5
            else:
                wins[w] += 1
        return {s: wins[s] / games[s] for s in games}


def blind_pairs(items: list[str], system_a: str, system_b: str, *, seed: int = 0) -> list[tuple[str, str, str]]:
    rng = random.Random(seed)
    return [(i, *((system_a, system_b) if rng.random() < 0.5 else (system_b, system_a))) for i in items]  # noqa: PLR2004
