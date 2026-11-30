"""Reply-timing evaluation for the presence (Gate B item g; GATE_A_REPORT 5b).

Modelled on Nuance Labs' "overlap with human reply timing" metric (R-92): of
our recorded turns, what share of reply gaps (end of the user's speech to the
first audible frame of the presence's reply) fall inside the central band of a
human reference distribution of gaps. Early and late tails are reported apart,
because "interrupted too soon" and "waited too long" are different failures,
and barge-ins are counted from what actually happened on each turn.

With no recorded turns, or no human reference, the result is UNMEASURED with
its reason. It is never zero, and it is never borrowed from a vendor's figure.
The human reference must be our own consented recordings or a corpus whose
terms have been read (R-97 CANDOR: licence v2.2 read 2026-11-30, research
evaluation allowed; gaps from ``ai.evals.candor_reference`` over a local copy).
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

#: The central band of the human gap distribution counted as "human-timed".
BAND_QUANTILES = (0.10, 0.90)
N_BOOT = 2000


@dataclass(frozen=True)
class Turn:
    """One recorded turn. Times are ms on one clock.

    ``reply_start_ms`` is the first audible frame of the reply (the voice
    lease's media `playing` event), or None when no reply audio played.
    """

    user_end_ms: float
    reply_start_ms: float | None
    user_barged_in: bool = False
    presence_stopped: bool = False


def _quantile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def evaluate_turn_timing(turns: Sequence[Turn], human_gaps_ms: Sequence[float], *, seed: int = 0) -> dict[str, Any]:
    """Score recorded turns against a human reference. See the module docstring."""
    if not human_gaps_ms:
        return {"status": "UNMEASURED", "reason": "no human reference gaps supplied", "overlap": None}
    gaps = [t.reply_start_ms - t.user_end_ms for t in turns if t.reply_start_ms is not None]
    no_reply = sum(1 for t in turns if t.reply_start_ms is None)
    missed = sum(1 for t in turns if t.user_barged_in and not t.presence_stopped)
    false_bi = sum(1 for t in turns if t.presence_stopped and not t.user_barged_in)
    if not gaps:
        return {
            "status": "UNMEASURED",
            "reason": "no recorded turns with reply audio",
            "overlap": None,
            "no_reply": no_reply,
            "missed_barge_ins": missed,
            "false_barge_ins": false_bi,
        }
    lo = _quantile(human_gaps_ms, BAND_QUANTILES[0])
    hi = _quantile(human_gaps_ms, BAND_QUANTILES[1])

    def share(sample: Sequence[float]) -> float:
        return sum(1 for g in sample if lo <= g <= hi) / len(sample)

    rng = random.Random(seed)
    boots = sorted(share([rng.choice(gaps) for _ in gaps]) for _ in range(N_BOOT))
    return {
        "status": "MEASURED",
        "n": len(gaps),
        "overlap": share(gaps),
        "overlap_ci95": (boots[int(0.025 * N_BOOT)], boots[int(0.975 * N_BOOT) - 1]),
        "early_share": sum(1 for g in gaps if g < lo) / len(gaps),
        "late_share": sum(1 for g in gaps if g > hi) / len(gaps),
        "human_band_ms": (lo, hi),
        "band_quantiles": BAND_QUANTILES,
        "no_reply": no_reply,
        "missed_barge_ins": missed,
        "false_barge_ins": false_bi,
    }
