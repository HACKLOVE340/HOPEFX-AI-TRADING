# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Read-only history sources: one small adapter per broker.

An adapter turns one broker's historical-candle call into :class:`Bar` objects.
It is handed an object the existing broker code already built (so credentials
stay on the existing path) and calls exactly one read method on it. No adapter
calls an order method; a test walks this module and fails if one does.

What each adapter can reach is the broker's limit, not ours:

* **OANDA** (``OandaBroker.get_ohlcv_candles``): mid candles M1..MN, 5,000 per
  request. Depth varies by instrument; OANDA documents no fixed start. That
  method returns ``[]`` on an HTTP or network error as well as on "no data", so
  an error can look like the start of history. ``Backfiller`` therefore needs
  several empty windows in a row before it records the start, and
  ``--recheck-earliest`` clears that record.
* **ccxt** (any exchange: Binance, Bybit, ...; ``exchange.fetch_ohlcv``): last-
  price candles, from the exchange's first listing where the exchange serves it
  (exchange-dependent; many cap 1m depth). No API key is needed for public
  candles, but each exchange's market-data terms still apply.
* **MT5** (``MetaTrader5.copy_rates_range``): the terminal's own history, which
  is only as deep as the broker's server lets the terminal download. Bid
  candles.

* **IBKR** (``ib_insync`` ``IB.reqHistoricalDataAsync`` on a connection of its
  own, not ``brokers.ibkr.IBKRBroker``, which is execution only and refuses
  market data by design). Intraday only (M1..H4): IBKR daily, weekly and
  monthly bars follow the exchange session, not 00:00 UTC. Pacing: at most 60
  requests in ten minutes, so one request every 10.5 s. IBKR needs a Level 1
  market-data subscription to return history. Earliest date per contract comes
  from ``reqHeadTimeStamp``; nothing documented fixes it per timeframe.

Not built: Alpaca, prop-firm platforms. Depth and data terms quoted from each
broker's own documentation: ``docs/ai/data-plant/BROKER_HISTORY.md``.
"""

from __future__ import annotations

import abc
import asyncio
import inspect
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .model import Bar, Timeframe, make_bar


class SourceError(RuntimeError):
    """A read failed. The backfill stops for that series and records nothing as 'no data'."""


class HistorySource(abc.ABC):
    """One broker's historical candles. Subclasses implement :meth:`_fetch`."""

    #: name recorded on every bar (e.g. ``"oanda:practice"``)
    name: str
    #: most bars one request returns
    max_bars: int = 5000
    #: seconds to wait between requests (the broker's rate limit)
    min_interval_s: float = 0.5
    #: which price the candles are built from
    basis: str = "mid"
    #: timeframes the broker serves natively
    timeframes: frozenset[Timeframe] = frozenset(Timeframe)

    def __init__(self, name: str) -> None:
        if not name:
            raise ValueError("a source needs a name; it is recorded on every bar")
        self.name = name

    def bars_per_request(self, tf: Timeframe) -> int:
        """Most bars one request returns for ``tf``; sizes the backfill's windows."""
        return self.max_bars

    async def fetch(self, symbol: str, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        """Completed bars with ``start <= open < end``, oldest first."""
        if tf not in self.timeframes:
            raise SourceError(f"{self.name} does not serve {tf.value}")
        try:
            rows = await self._fetch(raw_symbol, tf, start, end)
        except SourceError:
            raise
        except Exception as exc:  # the broker's own error type varies
            raise SourceError(f"{self.name}: {type(exc).__name__}") from exc
        out: list[Bar] = []
        for row in rows:
            bar = self._to_bar(symbol, tf, row)
            if start <= bar.open_time < end:
                out.append(bar)
        out.sort(key=lambda b: b.open_time)
        return out

    @abc.abstractmethod
    async def _fetch(self, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Any]: ...

    @abc.abstractmethod
    def _to_bar(self, symbol: str, tf: Timeframe, row: Any) -> Bar: ...


async def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


def _rfc3339(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


_OANDA_TF = {
    Timeframe.M1: "M1",
    Timeframe.M5: "M5",
    Timeframe.M15: "M15",
    Timeframe.M30: "M30",
    Timeframe.H1: "H1",
    Timeframe.H4: "H4",
    Timeframe.D1: "D",
    Timeframe.W1: "W",
    Timeframe.MN1: "M",
}


class OandaHistory(HistorySource):
    max_bars = 5000
    min_interval_s = 0.6  # OANDA asks for at most ~120 requests a minute on practice
    basis = "mid"

    def __init__(self, broker: Any, name: str = "oanda") -> None:
        super().__init__(name)
        self._read = broker.get_ohlcv_candles

    async def _fetch(self, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Any]:
        return list(
            await _call(
                self._read,
                instrument=raw_symbol,
                granularity=_OANDA_TF[tf],
                from_time=_rfc3339(start),
                to_time=_rfc3339(end),
            )
            or []
        )

    def _to_bar(self, symbol: str, tf: Timeframe, row: Any) -> Bar:
        ts = datetime.fromisoformat(str(row["time"]).replace("Z", "+00:00").split(".")[0] + "+00:00")
        return make_bar(
            self.name, symbol, tf, ts, row["open"], row["high"], row["low"], row["close"], row.get("volume"), self.basis
        )


_CCXT_TF = {
    Timeframe.M1: "1m",
    Timeframe.M5: "5m",
    Timeframe.M15: "15m",
    Timeframe.M30: "30m",
    Timeframe.H1: "1h",
    Timeframe.H4: "4h",
    Timeframe.D1: "1d",
    Timeframe.W1: "1w",
    Timeframe.MN1: "1M",
}


class CcxtHistory(HistorySource):
    max_bars = 1000
    basis = "last"

    def __init__(self, exchange: Any, name: str | None = None) -> None:
        super().__init__(name or f"ccxt:{getattr(exchange, 'id', 'exchange')}")
        self._read = exchange.fetch_ohlcv
        rate_ms = getattr(exchange, "rateLimit", None)
        if isinstance(rate_ms, (int, float)) and rate_ms > 0:
            self.min_interval_s = rate_ms / 1000.0

    async def _fetch(self, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Any]:
        since = int(start.timestamp() * 1000)
        return list(await _call(self._read, raw_symbol, _CCXT_TF[tf], since=since, limit=self.max_bars) or [])

    def _to_bar(self, symbol: str, tf: Timeframe, row: Any) -> Bar:
        ts = datetime.fromtimestamp(int(row[0]) / 1000, tz=UTC)
        return make_bar(self.name, symbol, tf, ts, row[1], row[2], row[3], row[4], row[5], self.basis)


class Mt5History(HistorySource):
    max_bars = 100_000
    min_interval_s = 0.1
    basis = "bid"

    def __init__(self, mt5_module: Any, name: str = "mt5") -> None:
        super().__init__(name)
        self._mt5 = mt5_module
        self._read = mt5_module.copy_rates_range

    def _tf(self, tf: Timeframe) -> Any:
        names = {
            Timeframe.M1: "TIMEFRAME_M1",
            Timeframe.M5: "TIMEFRAME_M5",
            Timeframe.M15: "TIMEFRAME_M15",
            Timeframe.M30: "TIMEFRAME_M30",
            Timeframe.H1: "TIMEFRAME_H1",
            Timeframe.H4: "TIMEFRAME_H4",
            Timeframe.D1: "TIMEFRAME_D1",
            Timeframe.W1: "TIMEFRAME_W1",
            Timeframe.MN1: "TIMEFRAME_MN1",
        }
        return getattr(self._mt5, names[tf])

    async def _fetch(self, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Any]:
        rates = await _call(self._read, raw_symbol, self._tf(tf), start, end)
        if rates is None:
            # MT5 answers None for an error; it answers an empty array for "no bars".
            raise SourceError(f"{self.name}: copy_rates_range returned no answer")
        return list(rates)

    def _to_bar(self, symbol: str, tf: Timeframe, row: Any) -> Bar:
        ts = datetime.fromtimestamp(int(row["time"]), tz=UTC)
        return make_bar(
            self.name,
            symbol,
            tf,
            ts,
            row["open"],
            row["high"],
            row["low"],
            row["close"],
            row["tick_volume"],
            self.basis,
        )


# IBKR: one request per window. Each duration is the longest that the TWS
# "valid duration and bar size" table allows for the bar size.
_IBKR = {
    Timeframe.M1: ("1 min", "1 D", 1440),
    Timeframe.M5: ("5 mins", "1 W", 2016),
    Timeframe.M15: ("15 mins", "1 W", 672),
    Timeframe.M30: ("30 mins", "1 M", 1440),
    Timeframe.H1: ("1 hour", "1 M", 720),
    Timeframe.H4: ("4 hours", "1 M", 180),
}


class IbkrHistory(HistorySource):
    """Read-only IBKR history over an ``ib_insync.IB`` connection used for data only."""

    min_interval_s = 10.5  # IBKR pacing: no more than 60 historical requests in ten minutes
    timeframes = frozenset(_IBKR)

    def __init__(
        self,
        ib: Any,
        contract_for: Callable[[str], Any],
        what_to_show: str = "MIDPOINT",
        name: str = "ibkr",
    ) -> None:
        super().__init__(name)
        if what_to_show not in ("MIDPOINT", "BID", "ASK", "TRADES"):
            raise ValueError(f"what_to_show {what_to_show!r} is not one this adapter maps to a price basis")
        self._read = ib.reqHistoricalDataAsync
        self._contract_for = contract_for
        self._what = what_to_show
        self.basis = {"MIDPOINT": "mid", "BID": "bid", "ASK": "ask", "TRADES": "last"}[what_to_show]
        self.max_bars = min(v[2] for v in _IBKR.values())

    def bars_per_request(self, tf: Timeframe) -> int:
        return _IBKR[tf][2] if tf in _IBKR else self.max_bars

    async def _fetch(self, raw_symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Any]:
        bar_size, duration, _ = _IBKR[tf]
        return list(
            await self._read(
                self._contract_for(raw_symbol),
                endDateTime=end.astimezone(UTC),
                durationStr=duration,
                barSizeSetting=bar_size,
                whatToShow=self._what,
                useRTH=False,
                formatDate=2,
            )
            or []
        )

    def _to_bar(self, symbol: str, tf: Timeframe, row: Any) -> Bar:
        ts = row.date
        if not isinstance(ts, datetime):
            raise SourceError(f"{self.name}: intraday bar without a time ({ts!r})")
        volume = getattr(row, "volume", None)
        if volume is not None and volume < 0:  # IBKR sends -1 when it has no volume
            volume = None
        return make_bar(self.name, symbol, tf, ts, row.open, row.high, row.low, row.close, volume, self.basis)
