# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Minute bars from live ticks — the bridge that was missing.

## The complaint, and what it actually was

"The chart candles don't read or move, and there is no minutes timeframe."
Three separate causes, measured:

**1. No bundled minute history exists, and none can.** The 48 approved exports
under ``data/approved_sources/ohlcv`` are ``H1`` and coarser. GoldAPI — the
configured gold provider — serves ``1d``/``1w``/``1M`` only, and its own module
says so: *"There is no intraday history endpoint on any GoldAPI tier... callers
should use Dukascopy or OANDA for intraday."* ``XAU_USD_M.csv`` looks like minute
data and is **monthly** (212 rows, 2006 onward). So the three minute buttons could
only ever answer 503 on an install with no intraday provider. That part is honest
and is not repairable from this repository: you cannot read minutes that were
never downloaded.

**2. The chart cannot move because the endpoint behind it is history, not a
stream.** ``/api/trading/ohlcv`` resolves, in order: price engine → bundled
weekly/monthly CSVs → yfinance. Gold is deliberately excluded from yfinance
(Yahoo has no spot gold ticker; ``GC=F`` is futures with a real basis to spot, and
relabelling a futures price as spot is an instrument swap). The bundled CSVs are
frozen. So even the hourly chart is anchored at ``as_of`` and a 60-second refetch
returns the same last bar. That is correct behaviour for a history endpoint and
the reason the candles look dead — there is nothing wrong with the drawing code.

**3. The bar builder existed and nothing used it.** ``data_layer.aggregator
.OHLCVBuilder`` aggregates a tick stream into 1s/5s/10s/30s/1m/3m/5m/15m/30m/1h/
4h/1d bars, with VWAP and tick counts, and *no module in the application imports
it* — grep the tree: only its own ``__init__``. Verified working directly: five
ticks at 2000..2004 then one at +61s produced a correct ``1m`` bar
``O=2000 H=2004 L=2000 C=2004 V=5``.

This module is (3) wired to (1): it subscribes to the orchestrator's tick fanout,
feeds the builder, and serves the closed bars. When a live gold feed is running,
minute candles appear and they move. When none is running it returns ``[]`` and
says why — it does not synthesise bars to fill the screen, because a fabricated
candle is a fabricated price observation and this project has spent a long time
removing exactly that.

## What this does NOT do

It does not create minute *history*. Bars accumulate from the moment the process
starts receiving ticks. A chart opened ten minutes after boot has ten minutes of
minute bars, and saying otherwise would be a lie about coverage. ``status()``
reports how long the collector has actually been accumulating so the UI can say
so.
"""

from __future__ import annotations

import bisect
import logging
import os
import time
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

#: Timeframes this bridge will serve. Deliberately the chart's intraday vocabulary
#: plus the coarser ones the builder also produces, so one code path answers both
#: and the caller does not have to know which module supplied a bar.
SERVED_TIMEFRAMES: tuple[str, ...] = (
    "1m",
    "3m",
    "5m",
    "15m",
    "30m",
    "1h",
    "4h",
    "1d",
)

#: Timeframes that are intraday — the ones that need a live feed and that the
#: bundled exports cannot provide.
INTRADAY_TIMEFRAMES: frozenset[str] = frozenset({"1m", "3m", "5m", "15m", "30m"})

#: How many closed bars to retain per (symbol, timeframe). Bars are small; keeping
#: a day of minute data for a handful of symbols is bounded and cheap in memory.
MAX_BARS_RETAINED = int(os.getenv("HOPEFX_TICK_BARS_RETAINED", "1440"))

#: How many synthetic-tick times are kept per symbol to tag the bars they fed.
MAX_SYNTHETIC_TICKS_RETAINED = 200_000

_SYMBOL_ALIASES = {
    "XAUUSD": "XAUUSD",
    "XAU/USD": "XAUUSD",
    "XAU_USD": "XAUUSD",
    "GOLD": "XAUUSD",
}


def canonical_tick_symbol(symbol: str) -> str:
    """One spelling for the aggregator's key.

    `XAU/USD`, `XAU_USD` and `xauusd` are one instrument. If they reached the
    builder unaliased they would create three bars per period, each holding a
    third of the ticks — and each would look plausible.
    """
    raw = str(symbol or "").strip()
    upper = raw.upper()
    if upper in _SYMBOL_ALIASES:
        return _SYMBOL_ALIASES[upper]
    return upper.replace("/", "").replace("_", "")


def _tick_is_proven_real(tick: Any) -> bool:
    """Only a tick whose own ``is_synthetic`` is exactly ``False`` is a real print.

    A synthetic tick, or one that carries no boolean flag, is not (fail closed:
    ``core.bar_provenance``).
    """
    return getattr(tick, "is_synthetic", None) is False


def _bar_span(bar: Any) -> tuple[float | None, float | None]:
    """(open, close) of a bar in epoch seconds, from whichever names it carries."""
    out: list[float | None] = []
    for names in (("bar_open_ts", "open_time", "start_time"), ("bar_close_ts", "close_time", "end_time")):
        value: Any = None
        for name in names:
            value = getattr(bar, name, None)
            if value is not None:
                break
        if isinstance(value, datetime):
            out.append(value.timestamp())
        elif isinstance(value, int | float) and not isinstance(value, bool):
            out.append(float(value))
        else:
            out.append(None)
    return out[0], out[1]


def _bar_to_dict(bar: Any, *, is_synthetic: bool = True) -> dict[str, Any]:
    """The chart's bar shape, from a `BarState`.

    `timestamp` is the bar's CLOSE time (the instant it became final), in epoch
    SECONDS (UTC). `/api/trading/ohlcv` declares `OHLCVBar.timestamp: float` and the
    bundled-history source sends integer seconds; an ISO string here failed response
    validation and turned every live intraday request into HTTP 500. `None` when the
    bar carries no time at all — the route drops such a bar rather than send it.
    """
    # `BarState` names these `bar_close_ts` / `bar_open_ts` (epoch seconds). Read
    # the real names first and keep the alternatives as fallbacks, because a
    # timestamp that silently becomes None would put every bar at the same place
    # on the axis — and a chart of nine candles stacked on one x-value looks like a
    # rendering bug rather than a missing field.
    closing = getattr(bar, "bar_close_ts", None) or getattr(bar, "close_time", None) or getattr(bar, "end_time", None)
    if isinstance(closing, int | float):
        closing = datetime.fromtimestamp(float(closing), tz=UTC)
    elif not isinstance(closing, datetime):
        opening = (
            getattr(bar, "bar_open_ts", None) or getattr(bar, "open_time", None) or getattr(bar, "start_time", None)
        )
        closing = datetime.fromtimestamp(float(opening), tz=UTC) if isinstance(opening, int | float) else None
    return {
        "timestamp": closing.timestamp() if closing else None,
        "open": float(getattr(bar, "open", 0.0) or 0.0),
        "high": float(getattr(bar, "high", 0.0) or 0.0),
        "low": float(getattr(bar, "low", 0.0) or 0.0),
        "close": float(getattr(bar, "close", 0.0) or 0.0),
        "volume": float(getattr(bar, "volume", 0.0) or 0.0),
        # True when any tick in the bar was synthetic or unproven (fail closed);
        # a caller that cannot say defaults to synthetic.
        "is_synthetic": bool(is_synthetic),
    }


class TickBarCollector:
    """Aggregates the orchestrator's tick fanout into closed bars.

    One instance per process, obtained with :func:`get_tick_bar_collector`. The
    subscriber is registered lazily on first use so importing this module has no
    side effects and a deployment with no feed pays nothing.
    """

    def __init__(self) -> None:
        self._builder: Any = None
        self._subscribed = False
        self._first_tick_at: datetime | None = None
        self._last_tick_at: datetime | None = None
        self._ticks_seen = 0
        self._tick_errors = 0
        # Per symbol, the sorted times of ticks that were not proven real. A bar
        # that contains one is tagged synthetic when it is read.
        self._synthetic_tick_times: dict[str, list[float]] = {}
        self._synthetic_ticks_seen = 0
        self._latest_tick_epoch: dict[str, float] = {}

    # -- wiring ---------------------------------------------------------

    def builder(self) -> Any:
        """The underlying `OHLCVBuilder`, created on first use."""
        if self._builder is None:
            from data_layer.aggregator import OHLCVBuilder

            self._builder = OHLCVBuilder()
        return self._builder

    def attach(self, orchestrator: Any = None) -> bool:
        """Subscribe to the tick fanout. Returns whether we are now attached.

        Idempotent: attaching twice does not register a second subscriber, or every
        tick would be counted twice and every bar's volume doubled.
        """
        if self._subscribed:
            return True
        if orchestrator is None:
            try:
                # The process-wide singleton. `get_market_data_orchestrator` was never defined
                # in that module, so this import always failed and attach() always answered
                # False (found by scripts/ci/gate_broken_imports.py).
                from data_layer.orchestrator import orchestrator as _singleton

                orchestrator = _singleton
            except Exception as exc:
                logger.debug("tick bars: no orchestrator to attach to (%s)", exc)
                return False
        if orchestrator is None:
            return False
        subscribe = getattr(orchestrator, "subscribe_ticks_async", None) or getattr(
            orchestrator, "subscribe_ticks", None
        )
        if subscribe is None:
            logger.warning(
                "tick bars: the orchestrator exposes no tick subscription, so no minute "
                "bars can be built. The chart will keep showing the frozen export and say so."
            )
            return False
        try:
            subscribe("ohlcv_tick_bars", self._on_tick)
        except Exception as exc:
            logger.warning("tick bars: subscribing to ticks failed: %s", exc)
            return False
        self._subscribed = True
        logger.info(
            "tick bars: aggregating ticks into %s bars. Intraday history starts NOW; there is "
            "no backfill, because none can be downloaded from the configured provider.",
            ", ".join(SERVED_TIMEFRAMES),
        )
        return True

    async def _on_tick(self, tick: Any) -> None:
        """Feed one tick to the builder. Never raises into the fanout."""
        try:
            symbol = canonical_tick_symbol(
                getattr(tick, "symbol", None) or getattr(tick, "symbol_name", "") or "XAUUSD"
            )
            price = getattr(tick, "mid", None)
            if price is None:
                bid = getattr(tick, "bid", None)
                ask = getattr(tick, "ask", None)
                if bid is not None and ask is not None:
                    price = (float(bid) + float(ask)) / 2.0
            if price is None or not (float(price) > 0):
                # A non-positive or absent price is a failed tick, not a cheap one.
                self._tick_errors += 1
                return
            # Accept BOTH an epoch float and a datetime. Discarding the float form
            # silently fell back to wall-clock, which collapses a replayed or
            # backfilled tick stream into the current minute — one bar holding
            # ticks that were hours apart, which looks like working aggregation.
            stamp = getattr(tick, "timestamp", None)
            if isinstance(stamp, datetime):
                epoch: float | None = stamp.timestamp()
            elif isinstance(stamp, int | float) and not isinstance(stamp, bool):
                epoch = float(stamp)
            else:
                epoch = None
            volume = getattr(tick, "volume", 0.0) or 0.0
            await self.builder().on_tick(symbol, float(price), float(volume), timestamp=epoch)
            self._ticks_seen += 1
            stamp_epoch = epoch if epoch is not None else time.time()
            # An out-of-order tick is folded into the bar that is open now, so its
            # mark goes at the newest time seen, inside that bar, not at its own.
            latest = max(stamp_epoch, self._latest_tick_epoch.get(symbol, stamp_epoch))
            self._latest_tick_epoch[symbol] = latest
            if not _tick_is_proven_real(tick):
                self._note_synthetic_tick(symbol, latest)
            now = datetime.now(UTC)
            if self._first_tick_at is None:
                self._first_tick_at = now
            self._last_tick_at = now
        except Exception as exc:
            self._tick_errors += 1
            logger.debug("tick bars: a tick could not be aggregated: %s", exc)

    def _note_synthetic_tick(self, symbol: str, epoch: float) -> None:
        times = self._synthetic_tick_times.setdefault(symbol, [])
        bisect.insort(times, epoch)
        if len(times) > MAX_SYNTHETIC_TICKS_RETAINED:
            excess = len(times) - MAX_SYNTHETIC_TICKS_RETAINED
            dropped = times[:excess]
            del times[:excess]
            if not hasattr(self, "_synthetic_overflow_minutes"):
                self._synthetic_overflow_minutes: dict[str, set[int]] = {}
            buckets = self._synthetic_overflow_minutes.setdefault(symbol, set())
            for ts in dropped:
                buckets.add(int(ts // 60))
        self._synthetic_ticks_seen += 1

    def _bar_is_synthetic(self, symbol: str, bar: Any) -> bool:
        """Whether a synthetic or unproven tick fell inside ``bar``.

        A bar whose span cannot be read is synthetic: its contents cannot be
        checked, so it is not presented as a real print.
        """
        # A gap-fill bar the builder manufactured, or any bar no tick reached, is a fill.
        if getattr(bar, "is_synthetic", False) is True or getattr(bar, "tick_count", 1) == 0:
            return True
        start, end = _bar_span(bar)
        if start is None or end is None:
            return True
        times = self._synthetic_tick_times.get(symbol)
        if times:
            i = bisect.bisect_left(times, start)
            if i < len(times) and times[i] < end:  # bar_close_ts is exclusive
                return True
        overflow = getattr(self, "_synthetic_overflow_minutes", {}).get(symbol)
        if overflow:
            first_min = int(start // 60)
            last_min = int(max(start, end - 1e-6) // 60)
            for minute in range(first_min, last_min + 1):
                if minute in overflow:
                    return True
        return False

    # -- reads ----------------------------------------------------------

    def bars(self, symbol: str, timeframe: str, n: int = 200) -> list[dict[str, Any]]:
        """Closed bars, oldest first. `[]` when none have accumulated yet."""
        if timeframe not in SERVED_TIMEFRAMES:
            return []
        if self._builder is None:
            return []
        try:
            closed = self._builder.get_closed_bars(canonical_tick_symbol(symbol), timeframe, min(n, MAX_BARS_RETAINED))
        except Exception as exc:
            logger.warning("tick bars: reading closed bars failed: %s", exc)
            return []
        key = canonical_tick_symbol(symbol)
        return [_bar_to_dict(bar, is_synthetic=self._bar_is_synthetic(key, bar)) for bar in closed]

    def has_bars(self, symbol: str, timeframe: str) -> bool:
        return bool(self.bars(symbol, timeframe, 1))

    def status(self) -> dict[str, Any]:
        """What the collector has actually done — not what it is configured to do.

        The chart must be able to say "no intraday bars yet" rather than showing an
        empty pane that reads as a broken chart, and the distinction that matters
        is elapsed accumulation, not configuration.
        """
        now = datetime.now(UTC)
        accumulating_for = (now - self._first_tick_at).total_seconds() if self._first_tick_at else 0.0
        stats: dict[str, Any] = {}
        if self._builder is not None:
            try:
                stats = self._builder.stats()
            except Exception:
                stats = {}
        return {
            "attached": self._subscribed,
            "ticks_seen": self._ticks_seen,
            "synthetic_ticks_seen": self._synthetic_ticks_seen,
            "tick_errors": self._tick_errors,
            "first_tick_at": self._first_tick_at.isoformat() if self._first_tick_at else None,
            "last_tick_at": self._last_tick_at.isoformat() if self._last_tick_at else None,
            "accumulating_for_seconds": round(accumulating_for, 1),
            "bars_closed": stats.get("bars_closed", 0),
            "served_timeframes": list(SERVED_TIMEFRAMES),
            "intraday_timeframes": sorted(INTRADAY_TIMEFRAMES),
            "note": (
                "Intraday bars are aggregated from live ticks from process start onward. "
                "There is no intraday history to backfill: the configured gold provider "
                "serves daily and coarser, and the bundled exports contain no minutes."
            ),
        }

    def reset(self) -> None:
        """Drop accumulated bars and subscription state. For tests."""
        self._builder = None
        self._subscribed = False
        self._first_tick_at = None
        self._last_tick_at = None
        self._ticks_seen = 0
        self._tick_errors = 0
        self._synthetic_tick_times = {}
        self._synthetic_ticks_seen = 0
        self._latest_tick_epoch = {}


_collector: TickBarCollector | None = None


def get_tick_bar_collector() -> TickBarCollector:
    """The process-wide collector."""
    global _collector
    if _collector is None:
        _collector = TickBarCollector()
    return _collector


__all__ = [
    "INTRADAY_TIMEFRAMES",
    "MAX_BARS_RETAINED",
    "SERVED_TIMEFRAMES",
    "TickBarCollector",
    "canonical_tick_symbol",
    "get_tick_bar_collector",
]
