# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One small adapter per broker source, all read-only.

Each adapter takes a broker connection that the platform's existing broker
code has already built and connected (so credentials stay on the existing
secrets and config path), wraps it in :class:`ReadOnlyBroker`, calls that
broker's existing quote method, and returns the quote in one shape::

    {"bid", "ask", "mid", "last", "bid_size", "ask_size", "volume", "ts"}

Any key may be ``None``. ``ts`` is the source's own time in whatever form the
source sends it (epoch seconds, milliseconds or an ISO string); normalisation
turns it into UTC. Adapters never log payloads.
"""

from __future__ import annotations

import abc
import asyncio
import inspect
from typing import Any, Callable

from .readonly import ReadOnlyBroker
from .symbols import SymbolMap
from .types import InstrumentClass

QuoteFields = dict[str, Any]


class AdapterError(RuntimeError):
    """A source answered with something the adapter cannot read."""


class AdapterUnsupported(RuntimeError):
    """The broker object does not expose the read this adapter needs."""


async def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    result = await asyncio.to_thread(fn, *args, **kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise AdapterError(f"non-numeric field: {type(value).__name__}") from None


class QuoteAdapter(abc.ABC):
    #: Short source name used in symbol maps and records.
    source: str = ""
    #: The broker attribute names this adapter reads; nothing else is reachable.
    reads: tuple[str, ...] = ()
    #: The method that returns a quote; must be one of ``reads``.
    quote_method: str = ""
    #: False when the feed re-serves another feed's prices.
    independent: bool = True

    def __init__(
        self,
        broker: Any,
        *,
        feed_id: str,
        environment: str,
        symbols: SymbolMap | None = None,
    ) -> None:
        if not feed_id:
            raise ValueError("feed_id is required")
        if environment not in {"live", "practice", "testnet", "paper"}:
            raise ValueError(f"unknown environment {environment!r}")
        self.feed_id = feed_id
        self.environment = environment
        self.symbols = symbols or SymbolMap(self.source)
        self.broker = ReadOnlyBroker(broker, self.reads, f"{self.source}:{feed_id}")
        if not self.broker.has(self.quote_method):
            raise AdapterUnsupported(f"{self.source}: broker {type(broker).__name__} has no '{self.quote_method}' read")

    @abc.abstractmethod
    async def read(self, raw_symbol: str) -> QuoteFields | None:
        """Return the source's quote fields for *raw_symbol*, or None when it has none."""

    def describe(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "feed_id": self.feed_id,
            "environment": self.environment,
            "independent": self.independent,
            "symbols": self.symbols.raw_symbols(),
        }


class OandaAdapter(QuoteAdapter):
    """``OandaBroker.get_tick(instrument)`` -> bid/ask. OANDA's pricing reply has no time here."""

    source = "oanda"
    reads = ("get_tick",)
    quote_method = "get_tick"

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        tick = await _call(self.broker.get_tick, raw_symbol)
        if not tick:
            return None
        return {
            "bid": _num(tick.get("bid")),
            "ask": _num(tick.get("ask")),
            "mid": _num(tick.get("mid")),
            "ts": tick.get("time"),
            "flags": () if tick.get("tradeable", True) else ("not_tradeable",),
        }


class MT5Adapter(QuoteAdapter):
    """``MT5Broker.get_tick(symbol)``; ``time`` is the terminal's epoch seconds."""

    source = "mt5"
    reads = ("get_tick",)
    quote_method = "get_tick"

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        tick = await _call(self.broker.get_tick, raw_symbol)
        if not tick:
            return None
        return {
            "bid": _num(tick.get("bid")),
            "ask": _num(tick.get("ask")),
            "last": _num(tick.get("last")),
            "volume": _num(tick.get("volume")),
            "ts": tick.get("time_msc") if tick.get("time_msc") is not None else tick.get("time"),
            "ts_unit": "ms" if tick.get("time_msc") is not None else "s",
        }


class IBKRAdapter(QuoteAdapter):
    """``IBKRBroker.get_tick(symbol, sec_type, exchange, currency)`` snapshot."""

    source = "ibkr"
    reads = ("get_tick",)
    quote_method = "get_tick"

    def contract_for(self, raw_symbol: str) -> tuple[str, str, str, str]:
        spec = self.symbols.resolve(raw_symbol)
        if spec is None:
            raise AdapterError(f"ibkr: {raw_symbol} is not mapped")
        if spec.instrument_class is InstrumentClass.SPOT_FX:
            return spec.canonical[:3], "CASH", "IDEALPRO", spec.canonical[3:]
        if spec.instrument_class is InstrumentClass.SPOT_METAL:
            return spec.canonical, "CMDTY", "SMART", spec.canonical[3:]
        raise AdapterError(f"ibkr: no contract rule for {spec.instrument_class.value}")

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        symbol, sec_type, exchange, currency = self.contract_for(raw_symbol)
        tick = await _call(self.broker.get_tick, symbol, sec_type, exchange, currency)
        if not tick:
            return None
        return {
            "bid": _num(tick.get("bid")),
            "ask": _num(tick.get("ask")),
            "last": _num(tick.get("last")),
            "ts": tick.get("time"),
        }


class AlpacaAdapter(QuoteAdapter):
    """``AlpacaBroker.get_quote(symbol)`` (stock quotes) with sizes and a time."""

    source = "alpaca"
    reads = ("get_quote",)
    quote_method = "get_quote"

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        q = await _call(self.broker.get_quote, raw_symbol)
        if not q:
            return None
        return {
            "bid": _num(q.get("bid")),
            "ask": _num(q.get("ask")),
            "bid_size": _num(q.get("bid_size")),
            "ask_size": _num(q.get("ask_size")),
            "ts": q.get("timestamp"),
        }


class CCXTAdapter(QuoteAdapter):
    """``CCXTConnector.get_ticker(symbol)`` (a ccxt unified ticker)."""

    source = "ccxt"
    reads = ("get_ticker",)
    quote_method = "get_ticker"

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        t = await _call(self.broker.get_ticker, raw_symbol)
        if not t:
            return None
        return {
            "bid": _num(t.get("bid")),
            "ask": _num(t.get("ask")),
            "last": _num(t.get("last")),
            "bid_size": _num(t.get("bidVolume")),
            "ask_size": _num(t.get("askVolume")),
            "volume": _num(t.get("baseVolume")),  # rolling 24 h, not per quote
            "ts": t.get("timestamp"),
            "ts_unit": "ms",
        }


class BybitAdapter(CCXTAdapter):
    """``BybitConnector.get_ticker(symbol)``, the ccxt ticker of the connector it wraps."""

    source = "bybit"


class BinanceAdapter(QuoteAdapter):
    """Binance best bid/ask through the connector's own HTTP session (unsigned GET).

    The connector has no quote method, so this reads the public
    ``/api/v3/ticker/bookTicker`` endpoint on the session the connector
    already opened. It is a GET with no signature: it cannot change anything.
    """

    source = "binance"
    reads = ("session", "base_url")
    quote_method = "session"

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        session = self.broker.session
        if session is None:
            raise AdapterError("binance: connector is not connected")
        url = f"{self.broker.base_url}/api/v3/ticker/bookTicker"

        def _get() -> dict[str, Any]:
            resp = session.get(url, params={"symbol": raw_symbol})
            resp.raise_for_status()
            return resp.json()

        data = await asyncio.to_thread(_get)
        if not data:
            return None
        return {
            "bid": _num(data.get("bidPrice")),
            "ask": _num(data.get("askPrice")),
            "bid_size": _num(data.get("bidQty")),
            "ask_size": _num(data.get("askQty")),
            "ts": None,  # bookTicker sends no time; receipt time is used
        }


class PaperAdapter(QuoteAdapter):
    """The paper broker's own market price. It re-serves another feed, so it
    is recorded but never counted as an independent source in cross-checks."""

    source = "paper"
    reads = ("get_market_price",)
    quote_method = "get_market_price"
    independent = False

    async def read(self, raw_symbol: str) -> QuoteFields | None:
        price = await _call(self.broker.get_market_price, raw_symbol)
        if price is None:
            return None
        return {"mid": _num(price), "ts": None, "flags": ("mid_only",)}


ADAPTERS: dict[str, type[QuoteAdapter]] = {
    cls.source: cls
    for cls in (
        OandaAdapter,
        MT5Adapter,
        IBKRAdapter,
        AlpacaAdapter,
        CCXTAdapter,
        BybitAdapter,
        BinanceAdapter,
        PaperAdapter,
    )
}
