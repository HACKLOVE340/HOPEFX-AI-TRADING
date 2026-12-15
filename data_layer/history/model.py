# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bars, timeframes and calendar arithmetic for the broker history store.

Prices are kept as :class:`decimal.Decimal` exactly as the broker sent them;
nothing here rounds a price. Times are UTC and timezone-aware; a naive time is
refused rather than guessed.
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any


PRICE_BASES = frozenset({"mid", "bid", "ask", "last"})
"""Which price a bar is built from. Bars of different bases are never spliced together."""


class Timeframe(enum.Enum):
    """Supported bar sizes, one minute to one month."""

    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"
    MN1 = "MN1"

    @classmethod
    def parse(cls, value: str | Timeframe) -> Timeframe:
        if isinstance(value, Timeframe):
            return value
        try:
            return cls(str(value).upper())
        except ValueError as exc:
            raise ValueError(f"unknown timeframe {value!r}; use one of {[t.value for t in cls]}") from exc


ALL_TIMEFRAMES: tuple[Timeframe, ...] = tuple(Timeframe)

_FIXED = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(weeks=1),
}


def is_intraday(tf: Timeframe) -> bool:
    return tf in (Timeframe.M1, Timeframe.M5, Timeframe.M15, Timeframe.M30, Timeframe.H1, Timeframe.H4)


def require_utc(ts: datetime, what: str = "time") -> datetime:
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"{what} {ts!r} has no time zone; refusing to guess one")
    return ts.astimezone(UTC)


def step(ts: datetime, tf: Timeframe, n: int = 1) -> datetime:
    """``ts`` moved by ``n`` bars of ``tf`` (calendar months for MN1)."""
    ts = require_utc(ts)
    if tf is Timeframe.MN1:
        month = ts.month - 1 + n
        year = ts.year + month // 12
        return ts.replace(year=year, month=month % 12 + 1)
    return ts + _FIXED[tf] * n


def approx_span(tf: Timeframe, bars: int) -> timedelta:
    """Wall-clock span of ``bars`` bars (31 days per month, an upper bound)."""
    if tf is Timeframe.MN1:
        return timedelta(days=31 * bars)
    return _FIXED[tf] * bars


def floor_open(ts: datetime, tf: Timeframe) -> datetime:
    """Open time of the ``tf`` bar that contains ``ts`` (weeks open Monday 00:00 UTC)."""
    ts = require_utc(ts)
    if tf is Timeframe.MN1:
        return ts.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if tf is Timeframe.W1:
        day = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        return day - timedelta(days=day.weekday())
    if tf is Timeframe.D1:
        return ts.replace(hour=0, minute=0, second=0, microsecond=0)
    seconds = int(_FIXED[tf].total_seconds())
    epoch = int(ts.timestamp())
    return datetime.fromtimestamp(epoch - epoch % seconds, tz=UTC)


def to_decimal(value: Any, what: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{what} is a bool, not a price")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{what} is not finite")
    try:
        # str() of a float is its shortest round-trip form, which is what the broker sent.
        out = Decimal(str(value)) if not isinstance(value, Decimal) else value
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{what} {value!r} is not a number") from exc
    if not out.is_finite():
        raise ValueError(f"{what} is not finite")
    return out


@dataclass(frozen=True)
class Bar:
    """One completed OHLCV bar from one broker."""

    source: str
    symbol: str
    timeframe: Timeframe
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None
    basis: str = "mid"

    def problems(self) -> list[str]:
        """Reasons this bar must not be stored; empty when it is well formed."""
        out: list[str] = []
        if not self.source or not self.symbol:
            out.append("missing source or symbol")
        if self.open_time.tzinfo is None:
            out.append("open_time has no time zone")
        for name in ("open", "high", "low", "close"):
            if getattr(self, name) <= 0:
                out.append(f"{name} is not positive")
        if self.high < self.low:
            out.append("high is below low")
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            out.append("open or close is outside the high-low range")
        if self.volume is not None and self.volume < 0:
            out.append("volume is negative")
        if self.basis not in PRICE_BASES:
            out.append(f"price basis {self.basis!r} is not one of {sorted(PRICE_BASES)}")
        return out


def make_bar(
    source: str,
    symbol: str,
    timeframe: Timeframe | str,
    open_time: datetime,
    o: Any,
    h: Any,
    lo: Any,
    c: Any,
    volume: Any = None,
    basis: str = "mid",
) -> Bar:
    return Bar(
        source=source,
        symbol=symbol,
        timeframe=Timeframe.parse(timeframe),
        open_time=require_utc(open_time, "open_time"),
        open=to_decimal(o, "open"),
        high=to_decimal(h, "high"),
        low=to_decimal(lo, "low"),
        close=to_decimal(c, "close"),
        volume=None if volume is None else to_decimal(volume, "volume"),
        basis=basis,
    )
