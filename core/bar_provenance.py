# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Real or synthetic: one rule for every bar and tick row, shared by writers and readers.

Why this exists
---------------
The 0.5734 accuracy once recorded for ``xgb_horizon5_v3`` was not an edge. Part of
it came from bars that no market printed: flat bars (open == high == low == close)
that filled gaps with a price, about 37% of the 2016+ bars of
``data/XAUUSD_50Y.csv``. A model trained on them learns the fill, not the market.

The repository already had detectors (``data_layer.validation.detect_synthetic_bars``)
and an opt-in loader flag (``ml.cached_series.load_cached_daily(exclude_flat=True)``),
but no row carried a tag of its own, and the default kept the fills in. This module
is the tag: every writer stamps it, and every training or gate reader drops the rows
it marks unless the caller asks to keep them.

What the tag means
------------------
``is_synthetic`` is True when the row is known or suspected not to be a venue print:

* the row's own ``is_synthetic`` says so (the writer knew it was generated);
* the row's ``is_synthetic`` is missing or is not a real boolean while the frame
  carries the column at all (fail closed: an unproven row is not a real one);
* the bar has no range: open == high == low == close (a close-only or gap fill).

False means "not known to be synthetic". For a historical CSV that is the strongest
claim available: a CSV has no tick-level provenance, so a ranged bar is presumed a
print, not proven one. Ticks and tick-built bars carry the writer's own flag.

Stdlib and pandas only, so ``ml`` and ``data_feed`` can import it without the
market-data runtime.
"""

from __future__ import annotations

import math
from typing import Any

SYNTHETIC_COLUMN = "is_synthetic"

#: ``data_quality`` value for a row whose writer never said whether it was real.
PROVENANCE_UNKNOWN = "provenance_unknown"

#: Reason codes, reported with the counts so a caller can see why rows went.
REASON_FLAGGED = "flagged_by_writer"
REASON_UNKNOWN = "provenance_unknown"
REASON_FLAT = "flat_bar"


def is_flat_bar(open_: Any, high: Any, low: Any, close: Any) -> bool:
    """open == high == low == close, all finite."""
    try:
        o, h, lo, c = float(open_), float(high), float(low), float(close)
    except (TypeError, ValueError):
        return False
    if not all(math.isfinite(v) for v in (o, h, lo, c)):
        return False
    return o == h == lo == c


def stamp_tick_provenance(
    payload: dict[str, Any],
    *,
    is_synthetic: Any = None,
    source_type: str | None = None,
    source_id: str | None = None,
    environment: str | None = None,
    data_quality: str | None = None,
) -> dict[str, Any]:
    """Write the five provenance fields onto a serialised tick, failing closed.

    The field names are ``data_layer.types.PROVENANCE_FIELDS``, which is what
    ``data_layer.types.provenance_from_record`` reads back. A writer that does not
    pass a real boolean ``is_synthetic`` has not proven its price came from a feed,
    so the row is stamped synthetic with ``data_quality=provenance_unknown``.
    Returns the same dict.
    """
    if isinstance(is_synthetic, bool):
        payload["is_synthetic"] = is_synthetic
        payload["data_quality"] = data_quality
    else:
        payload["is_synthetic"] = True
        payload["data_quality"] = PROVENANCE_UNKNOWN
    payload["source_type"] = source_type
    payload["source_id"] = source_id
    payload["environment"] = environment
    return payload


def ensure_tick_provenance(record: dict[str, Any]) -> dict[str, Any]:
    """A copy of ``record`` whose provenance is explicit, failing closed.

    For writers that receive a tick dict from elsewhere (the market-data cache):
    a dict that already carries a boolean ``is_synthetic`` keeps every field it
    has; one that does not is stamped synthetic / provenance_unknown.
    """
    out = dict(record)
    if isinstance(out.get("is_synthetic"), bool):
        for key in ("source_type", "source_id", "environment", "data_quality"):
            out.setdefault(key, None)
        return out
    return stamp_tick_provenance(
        out,
        is_synthetic=None,
        source_type=out.get("source_type"),
        source_id=out.get("source_id"),
        environment=out.get("environment"),
    )


def synthetic_reasons(frame: Any) -> Any:
    """Per-row reason a bar is synthetic, '' for a bar not known to be.

    ``frame`` is a pandas DataFrame with open/high/low/close columns (any case).
    Returns a pandas Series of strings aligned to ``frame.index``. The writer's
    own flag wins; an unproven flag is next; a flat bar is last.
    """
    import pandas as pd

    cols = {str(c).lower(): c for c in frame.columns}
    reasons = pd.Series("", index=frame.index, dtype=object)
    if all(k in cols for k in ("open", "high", "low", "close")):
        o, h, lo, c = (frame[cols[k]] for k in ("open", "high", "low", "close"))
        flat = (o == h) & (h == lo) & (lo == c)
        reasons[flat.fillna(False).astype(bool)] = REASON_FLAT
    if SYNTHETIC_COLUMN in cols:
        flag = frame[cols[SYNTHETIC_COLUMN]]
        proven_bool = flag.map(lambda v: isinstance(v, bool) or type(v).__name__ == "bool_")
        unknown = ~proven_bool
        flagged = proven_bool & flag.map(lambda v: bool(v) if not _is_missing(v) else False)
        reasons[unknown] = REASON_UNKNOWN
        reasons[flagged] = REASON_FLAGGED
    return reasons


def _is_missing(value: Any) -> bool:
    try:
        return value is None or (isinstance(value, float) and math.isnan(value))
    except TypeError:
        return False


def tag_synthetic_bars(frame: Any) -> Any:
    """A copy of ``frame`` with an ``is_synthetic`` bool column (see module docstring)."""
    out = frame.copy()
    reasons = synthetic_reasons(frame)
    cols = {str(c).lower(): c for c in out.columns}
    target = cols.get(SYNTHETIC_COLUMN, SYNTHETIC_COLUMN)
    out[target] = (reasons != "").astype(bool)
    return out


def drop_synthetic_bars(frame: Any) -> tuple[Any, dict[str, int]]:
    """``frame`` without the rows tagged synthetic, and how many went per reason.

    The frame's columns are unchanged (no tag column is added), so a reader can
    swap this in without changing what its features see.
    """
    reasons = synthetic_reasons(frame)
    keep = reasons == ""
    counts = {str(k): int(v) for k, v in reasons[~keep].value_counts().items()}
    return frame[keep.values], counts
