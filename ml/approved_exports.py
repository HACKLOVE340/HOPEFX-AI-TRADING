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
from typing import Any, cast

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
            keep = deque(maxlen=bars)  # type: ignore[var-annotated]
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


__all__ = [
    "APPROVED_DIR",
    "CHART_TIMEFRAMES",
    "OHLCV",
    "approved_symbols",
    "coverage",
    "export_timeframes",
    "history_bars",
    "tail_bars",
    "timeframe_span",
]


# ── Chart history ────────────────────────────────────────────────────────────
#
# The chart asked the price engine, then yfinance, and on a box with no feed and
# no Yahoo it had nothing to draw — so an operator with fourteen years of approved
# EURUSD export in the tree saw a 503, or sixty days of Yahoo, and concluded the
# platform had no history. The exports are the deployment's own data; a chart is
# exactly what they are for, provided the bars say where they came from and when
# they stop.

#: Timeframes the chart can ask for, and the export granularity each needs.
#: Anything finer than `H1` has no export in this repository — that is a fact
#: about the data, not a fallback to hide.
CHART_TIMEFRAMES: tuple[str, ...] = ("1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1M")

#: Finest export granularity that can produce a requested timeframe, best first.
_RESAMPLE_PLAN: dict[str, tuple[tuple[str, str | None], ...]] = {
    # requested: ((export timeframe, pandas rule or None meaning "as is"), ...)
    "1h": (("H1", None),),
    "4h": (("H4", None), ("H1", "4h")),
    "1d": (("D1", None), ("H4", "1D"), ("H1", "1D")),
    "1w": (("W1", None), ("D1", "1W"), ("H4", "1W"), ("H1", "1W")),
    "1M": (("MN1", None), ("W1", "1ME"), ("D1", "1ME"), ("H1", "1ME")),
}

#: Roughly how many source bars one requested bar needs, for the tail read.
_BARS_PER_BAR = {"1h": 1, "4h": 4, "1d": 24, "1w": 120, "1M": 520}


def _canonical_timeframe(timeframe: str) -> str:
    """Normalise the spellings the API and the chart send into one vocabulary."""
    raw = str(timeframe or "").strip()
    if not raw:
        return "1h"
    # Case carries meaning at this one place: "1M" is a month and "1m" is a
    # minute, and lowercasing first turned a monthly chart request into an
    # intraday one that no export can serve.
    if raw in ("1M", "MN1", "MN", "1MO"):
        return "1M"
    lowered = raw.lower()
    aliases = {
        "m1": "1m",
        "1min": "1m",
        "m5": "5m",
        "5min": "5m",
        "m15": "15m",
        "15min": "15m",
        "m30": "30m",
        "30min": "30m",
        "h1": "1h",
        "1hour": "1h",
        "60m": "1h",
        "h4": "4h",
        "4hour": "4h",
        "d1": "1d",
        "1day": "1d",
        "daily": "1d",
        "w1": "1w",
        "1wk": "1w",
        "weekly": "1w",
        "mn1": "1M",
        "1mo": "1M",
        "monthly": "1M",
    }
    return aliases.get(lowered, lowered)


def history_bars(
    symbol: str,
    *,
    timeframe: str = "1h",
    limit: int = 500,
    root: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Chart bars for *symbol* from the bundled exports, or a reason there are none.

    Returns ``(bars, meta)``. When bars are returned, ``meta`` carries
    ``source="bundled_history"``, ``historical_only=True`` and ``as_of`` — the
    last bar's timestamp. Nothing here claims to be current: the exports end when
    they end, and a chart that draws them without saying so is the same defect as
    a stale tick served as live.

    A finer requested timeframe than any export is refused with the reason and
    the list of timeframes that would work, rather than resampled *up* from daily
    bars and presented as intraday.
    """
    requested = _canonical_timeframe(timeframe)
    base = root or APPROVED_DIR
    empty: dict[str, Any] = {
        "source": "bundled_history",
        "historical_only": True,
        "symbol": symbol.upper(),
        "timeframe": requested,
        "as_of": None,
        "export_timeframe": None,
        "available_timeframes": export_timeframes(symbol, root=base),
    }
    plan = _RESAMPLE_PLAN.get(requested)
    if not plan:
        empty["reason"] = (
            f"no bundled export can produce {requested} bars: this repository holds "
            f"{timeframe_span(symbol, root=base)} and nothing finer than hourly"
        )
        return [], empty

    limit = max(int(limit), 1)
    worst_reason = ""
    for export_tf, rule in plan:
        needed = min(limit * _BARS_PER_BAR.get(requested, 1) + 10, 60_000)
        frame, reason = tail_bars(symbol, bars=needed, timeframe=export_tf, root=base)
        if frame is None:
            worst_reason = worst_reason or reason
            continue
        if rule:
            frame = (
                frame.resample(rule)
                .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
                .dropna(subset=["open", "close"])
            )
        frame = frame.tail(limit)
        if frame.empty:
            worst_reason = worst_reason or f"{export_tf} export produced no {requested} bars"
            continue
        bars = [
            {
                "timestamp": int(cast(pd.Timestamp, ts).timestamp()),
                "open": round(float(row["open"]), 5),
                "high": round(float(row["high"]), 5),
                "low": round(float(row["low"]), 5),
                "close": round(float(row["close"]), 5),
                "volume": round(float(row["volume"] or 0.0), 2),
            }
            for ts, row in frame.iterrows()
        ]
        meta = {
            **empty,
            "export_timeframe": export_tf,
            "resampled": rule,
            "as_of": bars[-1]["timestamp"],
            "bars": len(bars),
        }
        return bars, meta

    empty["reason"] = worst_reason or f"no bundled export for {symbol.upper()}"
    return [], empty


def export_timeframes(symbol: str, root: Path | None = None) -> list[str]:
    """Which export granularities exist on disk for *symbol* (``H1``, ``D1``…)."""
    base = root or APPROVED_DIR
    symbol = symbol.upper()
    if not base.is_dir():
        return []
    found = []
    for path in base.glob(f"{symbol}_*.csv.gz"):
        stem = path.name[: -len(".csv.gz")]
        found.append(stem.rsplit("_", 1)[-1])
    return sorted(found)


def timeframe_span(symbol: str, root: Path | None = None) -> str:
    """The coarsest-to-finest sentence about what exists for *symbol*."""
    found = export_timeframes(symbol, root=root)
    return ", ".join(found) if found else "no exports"
