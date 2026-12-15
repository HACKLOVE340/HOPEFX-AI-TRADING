# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Find missing bars in a stored series.

A gap is a span where at least one bar was expected and none is stored. For a
24x5 market (spot FX, spot metals) the weekend is not a gap: anything that
falls between Friday 20:00 UTC and Sunday 23:00 UTC is treated as closed, a
deliberately wide window so the New York daylight-saving shift (21:00/22:00)
never reports a false gap. Holidays are not modelled, so a holiday reports as a
gap; that errs on the side of looking.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import pairwise
from dataclasses import dataclass
from datetime import datetime

from .model import Bar, Timeframe, step

SESSIONS = ("24x7", "24x5")


@dataclass(frozen=True)
class Gap:
    start: datetime  # first missing bar's open time
    end: datetime  # open time of the next stored bar
    missing: int  # bars expected and absent


def market_open(ts: datetime, tf: Timeframe, session: str) -> bool:
    if session == "24x7":
        return True
    if session != "24x5":
        raise ValueError(f"session must be one of {SESSIONS}")
    wd = ts.weekday()
    if tf in (Timeframe.W1, Timeframe.MN1):
        return True
    if tf is Timeframe.D1:
        return wd < 5 or wd == 6  # some brokers stamp the Sunday open as a daily bar
    minute = ts.hour * 60 + ts.minute
    if wd == 4 and minute >= 20 * 60:
        return False
    if wd == 5:
        return False
    return not (wd == 6 and minute < 23 * 60)


def find_gaps(bars: Iterable[Bar], tf: Timeframe, session: str = "24x7") -> list[Gap]:
    ordered = sorted(bars, key=lambda b: b.open_time)
    out: list[Gap] = []
    for prev, nxt in pairwise(ordered):
        expected = step(prev.open_time, tf)
        if expected >= nxt.open_time:
            continue
        missing = 0
        first: datetime | None = None
        ts = expected
        while ts < nxt.open_time:
            if market_open(ts, tf, session):
                missing += 1
                first = first or ts
            ts = step(ts, tf)
        if missing:
            out.append(Gap(first, nxt.open_time, missing))
    return out
