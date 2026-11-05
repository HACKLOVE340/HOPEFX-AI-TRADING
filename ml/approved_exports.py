# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The last N bars of an approved export, read without loading the file.

The council asked the regime detector about one symbol, XAUUSD, and the answer it
got was `UNKNOWN (confidence 0%, 0 bars in it)`. Two things were wrong with that
and only one of them was about gold.

The first is that the detector had **no bars**: it asked the live data layer, which
holds no history on a box with no feed, and correctly refused to name a regime
from nothing. The second is that a question about "the platform's current state"
was answered for a single instrument when eight approved exports sit in the tree,
covering the whole universe the models are trained on. A council that watches one
symbol reports a gap in that symbol, not a gap in the platform.

## Reading, not trading

These functions exist for observation. Nothing here reaches the live sizing path:
the regime router on the signal path must keep using live bars, because a regime
detected from a file that ends on 2026-10-30 is an opinion about last month
dressed as a measurement of now (MASTER_OUTSTANDING §E12, and the same reason
`ml/cached_series.py` refuses to be a fallback for a price).

The council's job is to say what the platform's own approved data contains. That
is worth measuring, and it is not the same as what the market is doing.

## Why a streamed tail and not `read_csv`

Each H1 export is ~70,000 rows compressed. The detector needs the last 50. A
`pandas.read_csv` of eight files would decompress ~120 MB to answer a question
about the last 200 rows of each, on a page load. This keeps a bounded deque of the
raw lines and parses only those, so memory is O(bars) rather than O(file).
"""

from __future__ import annotations

import csv
import gzip
from collections import deque
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
APPROVED_DIR = ROOT / "data" / "approved_sources" / "ohlcv"

#: Columns the detector reads. The exports carry five more; they are dropped here
#: rather than carried around, because a caller that only needs OHLCV should not
#: have to remember which provenance columns exist this month.
OHLCV = ("open", "high", "low", "close", "volume")


def _export_path(symbol: str, timeframe: str, root: Path) -> Path:
    return root / f"{symbol.upper()}_{timeframe.upper()}.csv.gz"


def approved_symbols(timeframe: str = "H1", root: Path | None = None) -> list[str]:
    """Symbols with an approved export at `timeframe`, sorted and de-suffixed."""
    base = root or APPROVED_DIR
    suffix = f"_{timeframe.upper()}.csv.gz"
    if not base.is_dir():
        return []
    return sorted(p.name[: -len(suffix)] for p in base.glob(f"*{suffix}"))


def tail_bars(
    symbol: str,
    *,
    bars: int = 250,
    timeframe: str = "H1",
    root: Path | None = None,
) -> tuple[pd.DataFrame | None, str]:
    """The last `bars` rows of one export, or `(None, reason)`.

    A reason rather than an exception: "this symbol has no approved export" is a
    fact the callers report per symbol, and one missing file must not abort a
    survey of eight.
    """
    if bars <= 0:
        return None, "bars must be positive"
    path = _export_path(symbol, timeframe, root or APPROVED_DIR)
    if not path.exists():
        return None, f"no approved export at {path.name}"

    try:
        with gzip.open(path, "rt", newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            try:
                header = next(reader)
            except StopIteration:
                return None, f"{path.name} is empty"
            keep = deque(maxlen=bars)
            for row in reader:
                if row:
                    keep.append(row)
    except (OSError, EOFError, UnicodeDecodeError) as exc:
        return None, f"{path.name} could not be read: {type(exc).__name__}"

    if not keep:
        return None, f"{path.name} has a header and no rows"

    frame = pd.DataFrame(list(keep), columns=[c.strip().lower() for c in header])
    stamp = "timestamp_utc" if "timestamp_utc" in frame.columns else "date" if "date" in frame.columns else ""
    if not stamp:
        return None, f"{path.name} has no timestamp column (found {list(frame.columns)[:4]})"
    missing = [c for c in OHLCV if c not in frame.columns]
    if missing:
        return None, f"{path.name} is missing column(s) {missing}"

    frame[stamp] = pd.to_datetime(frame[stamp], utc=True, errors="coerce")
    frame = frame.dropna(subset=[stamp]).set_index(stamp).sort_index()
    for column in OHLCV:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=list(OHLCV))
    if frame.empty:
        return None, f"{path.name} has no usable OHLCV rows in its tail"
    return frame[list(OHLCV)], ""


def coverage(timeframe: str = "H1", root: Path | None = None) -> dict[str, Any]:
    """What the approved exports can and cannot answer, without running anything."""
    base = root or APPROVED_DIR
    symbols = approved_symbols(timeframe, root=base)
    detail: dict[str, str] = {}
    for symbol in symbols:
        frame, reason = tail_bars(symbol, bars=1, timeframe=timeframe, root=base)
        if frame is None:
            detail[symbol] = reason
    return {
        "directory": str(base),
        "timeframe": timeframe.upper(),
        "symbols": symbols,
        "unreadable": detail,
    }


__all__ = ["APPROVED_DIR", "OHLCV", "approved_symbols", "coverage", "tail_bars"]
