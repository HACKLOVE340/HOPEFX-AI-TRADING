# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build one longer history from several brokers, without touching their raw bars.

Every broker's bars stay stored separately and are never overwritten
(:mod:`.store`). This module *reads* them and produces a consolidated series:
for each bar time it takes the bar from the best-ranked broker that has one,
so a gap in one broker is filled from another, and the result runs from the
oldest bar any compatible broker holds.

How the best broker is chosen (deterministic, so two runs give the same series):

1. An explicit ``priority`` list from the owner, if given, wins.
2. Otherwise each source gets a quality score over the requested range:
   ``coverage`` (share of expected bars present) minus ``gap_rate`` (gaps per
   100 expected bars) minus ``disagreement`` (share of its bars that differ
   from the cross-source median close by more than ``tolerance_bps``). Higher
   is better; ties break on the source name.

What it refuses to splice, because the prices are not the same thing:

* bars of a different price **basis** (mid, bid, ask, last) from the first
  ranked source: a bid bar beside a mid bar would invent a spread-sized jump;
* daily, weekly and monthly bars whose open time is not on the canonical UTC
  boundary (00:00 UTC; weeks on Monday): some brokers close the day at 17:00
  New York, and those days hold different hours.

Refused sources are listed in the report with the reason. Wherever two sources
both have a bar and their closes differ by more than ``tolerance_bps``, the bar
is listed in ``disagreements`` with both prices; the consolidated series still
takes the ranked source's bar, so nothing is replaced silently.

Every consolidated bar keeps its ``source``. Research and backtests that need
one broker only should read :meth:`HistoryStore.bars` with ``source=`` instead.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from statistics import median

from .gaps import find_gaps
from .model import Bar, Timeframe, floor_open, is_intraday, step
from .store import HistoryStore


@dataclass(frozen=True)
class SourceScore:
    source: str
    basis: str
    bars: int
    coverage: float
    gap_rate: float
    disagreement: float
    score: float


@dataclass(frozen=True)
class Disagreement:
    open_time: datetime
    chosen: str
    chosen_close: Decimal
    other: str
    other_close: Decimal
    bps: float


@dataclass
class Consolidated:
    symbol: str
    timeframe: Timeframe
    bars: list[Bar] = field(default_factory=list)
    ranking: list[SourceScore] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)
    disagreements: list[Disagreement] = field(default_factory=list)
    filled_from: dict[str, int] = field(default_factory=dict)


def _bps(a: Decimal, b: Decimal) -> float:
    return float(abs(a - b) / b * Decimal(10_000)) if b else float("inf")


def _expected(first: datetime, last: datetime, tf: Timeframe, session: str) -> int:
    from .gaps import market_open

    n, ts = 0, first
    while ts <= last:
        if market_open(ts, tf, session):
            n += 1
        ts = step(ts, tf)
    return max(n, 1)


def consolidate(
    store: HistoryStore,
    symbol: str,
    timeframe: Timeframe | str,
    start: datetime | None = None,
    end: datetime | None = None,
    priority: list[str] | None = None,
    tolerance_bps: float = 25.0,
    session: str = "24x7",
) -> Consolidated:
    tf = Timeframe.parse(timeframe)
    out = Consolidated(symbol, tf)
    by_source: dict[str, dict[datetime, Bar]] = defaultdict(dict)
    for bar in store.bars(symbol, tf, start=start, end=end):
        by_source[bar.source][bar.open_time] = bar
    if not by_source:
        return out

    # Refuse daily-and-up bars that are not on the canonical boundary.
    for src, series in list(by_source.items()):
        if not is_intraday(tf):
            off = [t for t in series if floor_open(t, tf) != t]
            if off:
                out.refused[src] = (
                    f"{len(off)} {tf.value} bars open off the 00:00 UTC boundary "
                    f"(first {off[0].isoformat()}); its days hold different hours"
                )
                del by_source[src]
        bases = {b.basis for b in series.values()}
        if src in by_source and len(bases) != 1:
            out.refused[src] = f"mixes price bases {sorted(bases)}"
            del by_source[src]
    if not by_source:
        return out

    # Cross-source median close at each time, for the disagreement score.
    closes: dict[datetime, list[Decimal]] = defaultdict(list)
    for series in by_source.values():
        for t, b in series.items():
            closes[t].append(b.close)
    med = {t: Decimal(str(median([float(c) for c in v]))) for t, v in closes.items() if len(v) >= 2}

    scores: list[SourceScore] = []
    for src, series in by_source.items():
        times = sorted(series)
        expected = _expected(times[0], times[-1], tf, session)
        gaps = find_gaps(series.values(), tf, session)
        compared = [t for t in times if t in med]
        off = sum(1 for t in compared if _bps(series[t].close, med[t]) > tolerance_bps)
        coverage = min(len(times) / expected, 1.0)
        gap_rate = len(gaps) * 100 / expected
        disagree = off / len(compared) if compared else 0.0
        basis = next(iter(series.values())).basis
        scores.append(SourceScore(src, basis, len(times), coverage, gap_rate, disagree, coverage - gap_rate - disagree))

    if priority:
        rank = {s: i for i, s in enumerate(priority)}
        scores.sort(key=lambda s: (rank.get(s.source, len(rank)), -s.score, s.source))
    else:
        scores.sort(key=lambda s: (-s.score, s.source))

    lead_basis = scores[0].basis
    ranked: list[str] = []
    for s in scores:
        if s.basis != lead_basis:
            out.refused[s.source] = f"price basis {s.basis} differs from {scores[0].source}'s {lead_basis}"
        else:
            ranked.append(s.source)
    out.ranking = [s for s in scores if s.source in ranked]

    all_times = sorted({t for src in ranked for t in by_source[src]})
    for t in all_times:
        chosen = next(src for src in ranked if t in by_source[src])
        bar = by_source[chosen][t]
        out.bars.append(bar)
        out.filled_from[chosen] = out.filled_from.get(chosen, 0) + 1
        for other in ranked:
            if other == chosen or t not in by_source[other]:
                continue
            ob = by_source[other][t]
            bps = _bps(ob.close, bar.close)
            if bps > tolerance_bps:
                out.disagreements.append(Disagreement(t, chosen, bar.close, other, ob.close, bps))
    return out
