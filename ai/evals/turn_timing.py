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

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The committed human reference: aggregates only (CANDOR licence 3(b)(iii)),
#: written from ``ai.evals.candor_reference.summarise`` over a local copy.
DEFAULT_REFERENCE = Path(__file__).resolve().parents[2] / "docs" / "audit" / "evidence" / "candor-reply-gaps.json"
#: Published human band (Levinson & Torreira 2015, Front. Psychol. 6:731, CC BY):
#: the bulk of floor transfers fall in -100..500 ms; a gap over ~600 ms invites
#: inference. The default reference while no CANDOR aggregate is measured.
PUBLISHED_REFERENCE = DEFAULT_REFERENCE.parent / "published-turn-timing-2026-11-30.json"
PUBLISHED_BAND_MS: tuple[float, float] = (-100.0, 500.0)
PUBLISHED_LONG_GAP_MS = 600.0
#: The format ``frontend/src/hub/TurnExportButton.tsx`` writes.
EXPORT_FORMAT = "hopefx.presence.turns/1"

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
    lo = _quantile(human_gaps_ms, BAND_QUANTILES[0])
    hi = _quantile(human_gaps_ms, BAND_QUANTILES[1])
    return evaluate_turn_timing_against_band(turns, (lo, hi), seed=seed)


def evaluate_turn_timing_against_band(
    turns: Sequence[Turn], band_ms: tuple[float, float], *, seed: int = 0
) -> dict[str, Any]:
    """Score turns against a human band already reduced to (p10, p90) ms."""
    lo, hi = float(band_ms[0]), float(band_ms[1])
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


def _published() -> dict[str, Any]:
    return {
        "status": "MEASURED",
        "band_ms": PUBLISHED_BAND_MS,
        "n": None,
        "path": str(PUBLISHED_REFERENCE),
        "source": "published",
    }


def load_reference_band(path: Path | str = DEFAULT_REFERENCE, *, fallback: str | None = None) -> dict[str, Any]:
    """The human p10/p90 band from the committed aggregate, or UNMEASURED with why.

    With ``fallback="published"`` an unmeasured aggregate yields the published band.
    """
    out = _load_candor_band(path)
    if out["status"] != "MEASURED" and fallback == "published":
        return {**_published(), "candor_reason": out["reason"]}
    return out


def _load_candor_band(path: Path | str) -> dict[str, Any]:
    p = Path(path)
    try:
        body = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "UNMEASURED", "reason": f"no human reference at {p}"}
    except (OSError, ValueError) as exc:
        return {"status": "UNMEASURED", "reason": f"human reference at {p} unreadable: {exc}"}
    if body.get("status") != "MEASURED":
        return {"status": "UNMEASURED", "reason": f"human reference is {body.get('status')}: {body.get('reason', '')}"}
    q = body.get("quantiles_ms") or {}
    try:
        lo, hi = float(q["p10"]), float(q["p90"])
    except (KeyError, TypeError, ValueError):
        return {"status": "UNMEASURED", "reason": "human reference carries no p10/p90"}
    return {"status": "MEASURED", "band_ms": (lo, hi), "n": body.get("n"), "path": str(p), "source": "candor"}


def evaluate_exported_turns(
    export_path: Path | str, reference_path: Path | str = DEFAULT_REFERENCE, *, seed: int = 0
) -> dict[str, Any]:
    """Score a TurnExportButton JSON file against the committed human band."""
    ref = load_reference_band(reference_path)
    if ref["status"] != "MEASURED":
        return {"status": "UNMEASURED", "reason": f"human reference: {ref['reason']}", "overlap": None}
    body = json.loads(Path(export_path).read_text(encoding="utf-8"))
    if body.get("format") != EXPORT_FORMAT:
        return {
            "status": "UNMEASURED",
            "reason": f"export format {body.get('format')!r} is not {EXPORT_FORMAT}",
            "overlap": None,
        }
    turns = _turns(body)
    out = evaluate_turn_timing_against_band(turns, ref["band_ms"], seed=seed)
    out["reference"] = ref["path"]
    return out


def evaluate_exported_turns_all(
    export_path: Path | str, *, candor_path: Path | str = DEFAULT_REFERENCE, seed: int = 0
) -> dict[str, Any]:
    """Score an export against the published band (always) and the CANDOR band (when measured)."""
    body = json.loads(Path(export_path).read_text(encoding="utf-8"))
    if body.get("format") != EXPORT_FORMAT:
        reason = f"export format {body.get('format')!r} is not {EXPORT_FORMAT}"
        return {
            "published": {"status": "UNMEASURED", "reason": reason},
            "candor": {"status": "UNMEASURED", "reason": reason},
        }
    turns = _turns(body)
    pub = evaluate_turn_timing_against_band(turns, PUBLISHED_BAND_MS, seed=seed)
    pub["long_gaps"] = sum(
        1 for t in turns if t.reply_start_ms is not None and t.reply_start_ms - t.user_end_ms > PUBLISHED_LONG_GAP_MS
    )
    pub["reference"] = str(PUBLISHED_REFERENCE)
    kinds: dict[str, int] = {}
    for t in body.get("turns", []):
        k = str(t.get("kind", "turn"))
        kinds[k] = kinds.get(k, 0) + 1
    pub["kinds"] = kinds
    pub["backchannels"] = kinds.get("backchannel", 0)
    ref = _load_candor_band(candor_path)
    if ref["status"] == "MEASURED":
        candor = evaluate_turn_timing_against_band(turns, ref["band_ms"], seed=seed)
        candor["reference"] = ref["path"]
    else:
        candor = {"status": "UNMEASURED", "reason": f"human reference: {ref['reason']}", "overlap": None}
    return {"published": pub, "candor": candor}


def _turns(body: dict[str, Any]) -> list[Turn]:
    return [
        Turn(
            user_end_ms=float(t["user_end_ms"]),
            reply_start_ms=None if t.get("reply_start_ms") is None else float(t["reply_start_ms"]),
            user_barged_in=bool(t.get("user_barged_in", False)),
            presence_stopped=bool(t.get("presence_stopped", False)),
        )
        for t in body.get("turns", [])
        if t.get("kind") != "backchannel"
    ]
