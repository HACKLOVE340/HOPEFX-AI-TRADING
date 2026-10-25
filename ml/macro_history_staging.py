"""Load a staged historical macro CSV for batch retrains, failing loudly.

Used when ``ML_MACRO_HISTORY_CSV`` is set. The staged file replaces the live
macro fetch, so every way it can be wrong must stop the run rather than fall
back silently:

- the configured path does not exist (no fallback to a live fetch);
- the index is not dates, or contains missing or duplicated dates;
- a required series is missing;
- the file does not cover the training window (a short file would forward-fill
  stale values across the rest of the window).

Dates are read as UTC. A naive index is taken to be UTC and recorded as such.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

REQUIRED_MACRO_SERIES = ("dxy", "yield_10y", "yield_5y", "gold", "silver")
#: Weekends and exchange holidays mean a daily series never starts or ends
#: exactly on the window boundary. A week of slack covers that and nothing more.
COVERAGE_SLACK = timedelta(days=7)


def _utc(value: datetime) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


class MacroStagingError(RuntimeError):
    """The staged macro history is unusable. The run must stop."""


def load_staged_macro_history(path: str | Path, *, start: datetime, end: datetime) -> pd.DataFrame:
    target = Path(path)
    if not target.is_file():
        raise MacroStagingError(f"staged macro history not found: {target}")

    try:
        frame = pd.read_csv(target, index_col=0)
    except Exception as exc:  # unreadable file is a refusal, not a fallback
        raise MacroStagingError(f"staged macro history is unreadable: {exc}") from exc

    try:
        index = pd.to_datetime(frame.index, utc=True, errors="raise")
    except (ValueError, TypeError) as exc:
        raise MacroStagingError("staged macro index is not a date column") from exc
    if index.isna().any():
        raise MacroStagingError("staged macro index contains missing dates")
    if index.has_duplicates:
        raise MacroStagingError("staged macro index contains duplicate dates")

    frame.index = index
    frame = frame.sort_index()

    missing = sorted(set(REQUIRED_MACRO_SERIES) - set(frame.columns))
    if missing:
        raise MacroStagingError("staged macro history is missing required series: " + ", ".join(missing))

    frame = frame.apply(pd.to_numeric, errors="coerce")
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna(how="all")
    if frame.empty:
        raise MacroStagingError("staged macro history contains no finite observations")

    first, last = frame.index[0], frame.index[-1]
    window_start, window_end = _utc(start), _utc(end)
    if first > window_start + COVERAGE_SLACK or last < window_end - COVERAGE_SLACK:
        raise MacroStagingError(
            f"staged macro history covers {first.date()}..{last.date()} but the training window is "
            f"{window_start.date()}..{window_end.date()}"
        )
    return frame
