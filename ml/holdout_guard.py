#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Prospective untouched holdout: a boundary, an enforced read, and a ledger.

Why this exists
===============
Every model in this repository was evaluated on data that had already been
seen. The gold family OOS window runs 2023-02-20 → 2026-02-24, the served
XAUUSD model runs 2023-12-18 → 2026-10-29, and the price file ends
2026-10-30. There is therefore **no retroactive slice** of the available
history that is genuinely untouched: reserving "the last two years" would
carve bars out of windows all five models already scored against, and
labelling that "untouched test data" would be a false claim.

The only truthful form of an untouched set is prospective. A boundary is
sealed at the last date present in the data; nothing at or after it may be
used to fit, select, tune, or promote any model that exists today. The set
starts empty and accumulates as new bars arrive.

This module is the mechanism, not the policy document
=====================================================
* `HoldoutBoundary` seals an ISO date and names the evidence for why that
  date is the boundary.
* `read_prices(sealed=False)` raises `HoldoutViolation` if asked for rows at
  or after the boundary without explicitly asking to audit the sealed set.
  An accidental read is a hard error, not a silent truncation.
* `HoldoutLedger` is an append-only JSON file. Every model that was measured
  on sealed data is recorded with what it saw and what it found, so the
  number of looks is knowable and can be corrected for. Repeated looks at
  sealed data are the same multiple-testing problem the family corrections
  handle, and the ledger is what makes the count measurable.

Status today
============
The sealed set is **empty**: no bar exists past 2026-10-30. `ledger_status`
reports this honestly, and `has_evidence()` returns False. Anything that
reports a holdout result before bars exist is claiming something that cannot
be true.

Nothing here promotes a model, enables trading, or touches the promotion
gate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
# The FROZEN cleaned artifact. The holdout boundary is defined in terms of the
# bars a model could have seen, so it must be measured against the same series
# training reads — pointing it at the raw file (441 impossible bars, 31 weekend
# bars) meant the sealed count was computed on rows no clean run ever touches.
# Falls back to the raw file only if the frozen tree is absent.
_FROZEN = REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv"
PRICE_FILE = _FROZEN if _FROZEN.exists() else REPO / "data" / "XAUUSD_40Y.csv"
DEFAULT_LEDGER = REPO / "artifacts" / "holdout_ledger.json"

# The last date present in the committed price file. Sealing here means no
# existing model can have consumed a sealed bar: every recorded OOS window
# ends on or before this date.
SEALED_FROM = "2026-10-31"

# Earlier rows are excluded from every read in this project because the
# series before 2020 is a clamped reconstruction, not observed prices.
CLEAN_SINCE = "2020-01-01"


class HoldoutViolation(RuntimeError):
    """Raised when code tries to read sealed data without declaring intent."""


@dataclass(frozen=True)
class HoldoutBoundary:
    """An immutable date boundary with the evidence for its position."""

    sealed_from: str = SEALED_FROM
    clean_since: str = CLEAN_SINCE
    rationale: str = (
        "Sealed at the last date in data/XAUUSD_40Y.csv (2026-10-30). Every "
        "recorded OOS window in ml/saved_models/*_meta.json ends on or before "
        "this date, so no existing model consumed a sealed bar."
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "sealed_from": self.sealed_from,
            "clean_since": self.clean_since,
            "rationale": self.rationale,
        }

    def split(self, frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Split into (permitted, sealed) without raising."""
        cut = pd.Timestamp(self.sealed_from)
        return frame[frame.index < cut], frame[frame.index >= cut]


def read_prices(*, sealed: bool = False, path: Path | None = None) -> pd.DataFrame:
    """Load prices, refusing sealed rows unless `sealed=True` is explicit.

    Callers performing ordinary research get only the permitted window. A
    caller that genuinely needs the sealed set (an audit) must pass
    `sealed=True`, which is greppable in review.
    """
    boundary = HoldoutBoundary()
    frame = pd.read_csv(path or PRICE_FILE, index_col=0, parse_dates=True)
    frame = frame[frame.index >= pd.Timestamp(boundary.clean_since)]
    permitted, held = boundary.split(frame)
    if sealed:
        return frame
    if len(held):
        raise HoldoutViolation(
            f"{len(held)} rows at or after {boundary.sealed_from} are sealed. "
            "Pass sealed=True only for an audited evaluation, and record the "
            "look in the holdout ledger."
        )
    return permitted


def holdout_status(path: Path | None = None) -> dict[str, Any]:
    """Describe the sealed set: how many bars exist in it today."""
    boundary = HoldoutBoundary()
    try:
        frame = pd.read_csv(path or PRICE_FILE, index_col=0, parse_dates=True)
        frame = frame[frame.index >= pd.Timestamp(boundary.clean_since)]
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "boundary": boundary.as_dict(),
            "status": "unavailable",
            "error": f"{type(exc).__name__}: {exc}",
            "sealed_bars": 0,
            "has_evidence": False,
        }
    _, held = boundary.split(frame)
    n = int(len(held))
    if n == 0:
        status = "empty"
        note = (
            "No bar exists after the boundary yet. No holdout result is "
            "possible today; any claim of one would be false."
        )
    else:
        status = "accumulating"
        note = (
            f"{n} sealed bars available. A result measured here is the first "
            "number in this project that no model saw during development."
        )
    return {
        "boundary": boundary.as_dict(),
        "status": status,
        "sealed_bars": n,
        "sealed_range": (
            [held.index[0].date().isoformat(), held.index[-1].date().isoformat()] if n else None
        ),
        "has_evidence": n > 0,
        "note": note,
    }


@dataclass
class HoldoutLedger:
    """Append-only record of every look at sealed data."""

    path: Path = DEFAULT_LEDGER
    looks: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self.looks = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
        looks = payload.get("looks", [])
        return looks if isinstance(looks, list) else []

    def record(
        self,
        *,
        model_id: str,
        sealed_bars: int,
        window: str,
        outcome: dict[str, Any],
        recorded_by: str,
    ) -> dict[str, Any]:
        """Record one evaluation of a sealed window. Returns the entry."""
        entry = {
            "model_id": str(model_id),
            "sealed_bars": int(sealed_bars),
            "window": str(window),
            "outcome": outcome,
            "recorded_by": str(recorded_by),
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        self.looks.append(entry)
        self.flush()
        return entry

    def look_count(self, model_id: str) -> int:
        return sum(1 for look in self.looks if look.get("model_id") == model_id)

    def as_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for look in self.looks:
            key = str(look.get("model_id"))
            counts[key] = counts.get(key, 0) + 1
        return {
            "path": str(self.path.relative_to(REPO)) if self.path.is_relative_to(REPO) else str(self.path),
            "total_looks": len(self.looks),
            "looks_per_model": counts,
            "repeated_look_models": sorted(k for k, v in counts.items() if v > 1),
            "looks": self.looks,
        }

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "hopefx.holdout_ledger/1",
            "boundary": HoldoutBoundary().as_dict(),
            "sealed_from": SEALED_FROM,
            "looks": self.looks,
        }
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def sealed_today(as_of: date | None = None) -> str:
    """The boundary, for display in reports."""
    return HoldoutBoundary().sealed_from
