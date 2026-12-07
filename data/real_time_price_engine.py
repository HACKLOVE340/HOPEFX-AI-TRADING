# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Real-Time Price Engine
WebSocket and REST hybrid data feed with automatic failover
"""

import abc
import asyncio
from core.task_handles import spawn
import contextlib
import json
import logging
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from typing import Any

import numpy as np

try:
    import aiohttp
    import aiohttp.web

    AIOHTTP_AVAILABLE = True
except ImportError:
    AIOHTTP_AVAILABLE = False

try:
    import websockets

    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False

logger = logging.getLogger(__name__)

# ── yfinance OHLCV cache ──────────────────────────────────────────────────────
#
# Shared across instances and keyed by symbol+timeframe only. TTL is scaled to
# the bar it serves: a 1h candle changes once an hour, so refetching it every
# few seconds is pure waste and the main reason the deployed logs showed
# yfinance being called several times a second for the same series.
#
# Overridable per deployment; the defaults are roughly one refresh per bar.
_YF_CACHE: dict[str, tuple[float, list]] = {}
_YF_CACHE_TTL: dict[str, int] = {
    "1m": int(os.getenv("OHLCV_TTL_1M", "30")),
    "5m": int(os.getenv("OHLCV_TTL_5M", "120")),
    "15m": int(os.getenv("OHLCV_TTL_15M", "300")),
    "30m": int(os.getenv("OHLCV_TTL_30M", "600")),
    "1h": int(os.getenv("OHLCV_TTL_1H", "900")),
    "4h": int(os.getenv("OHLCV_TTL_4H", "1800")),
    "1d": int(os.getenv("OHLCV_TTL_1D", "3600")),
    "1w": int(os.getenv("OHLCV_TTL_1W", "3600")),
}


@dataclass
class Tick:
    """Price tick data"""

    symbol: str
    timestamp: float
    bid: float
    ask: float
    mid: float
    volume: float = 0.0
    bid_volume: float = 0.0
    ask_volume: float = 0.0
    # Where the tick came from: "websocket", "rest", or "simulated".  The
    # simulated feed sets this so no consumer can mistake model-generated
    # prices for live market data (see tests/support/simulated_feed.py, dev/test only).
    source: str = "websocket"

    @property
    def spread(self) -> float:
        return self.ask - self.bid if self.ask > self.bid else 0.0

    @property
    def spread_pct(self) -> float:
        return (self.spread / self.mid * 100) if self.mid > 0 else 0.0


@dataclass
class OHLCV:
    """OHLCV candle data"""

    timestamp: float
    open: float
    high: float
    low: float
    close: float
    volume: float

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


class PriceFeedBase(abc.ABC):
    """
    Abstract base class for all price feed implementations.

    Concrete subclasses must implement ``connect``, ``disconnect``, and
    ``get_ohlcv``.  Attempting to instantiate a subclass with any of these
    unimplemented raises ``TypeError`` at construction time.

    ``register_callback``, ``_notify_callbacks``, and ``get_last_price``
    are concrete helpers shared by all implementations.
    """

    def __init__(self, symbols: list[str], config: dict[str, Any]):
        self.symbols = symbols
        self.config = config
        self.active = False
        self._callbacks: list[Callable] = []
        self._last_prices: dict[str, Tick] = {}
        self._lock = asyncio.Lock()

    @abc.abstractmethod
    async def connect(self) -> None:
        """Open the feed connection and begin streaming prices."""

    @abc.abstractmethod
    async def disconnect(self) -> None:
        """Close the feed connection and release resources."""

    def register_callback(self, callback: Callable[[Tick], None]) -> None:
        """Register a callback invoked on every new price tick."""
        self._callbacks.append(callback)

    def _notify_callbacks(self, tick: Tick) -> None:
        """Invoke all registered callbacks with the latest tick."""
        for callback in self._callbacks:
            try:
                callback(tick)
            except Exception as exc:
                logger.error("Price callback error: %s", exc)

    def get_last_price(self, symbol: str) -> Tick | None:
        """Return the most recent tick for *symbol*, or None if unseen."""
        return self._last_prices.get(symbol)

    @abc.abstractmethod
    async def get_ohlcv(self, symbol: str, timeframe: str, limit: int = 100) -> list[OHLCV]:
        """Return up to *limit* OHLCV bars for *symbol* at *timeframe*."""


class WebSocketPriceFeed(PriceFeedBase):
    """
    WebSocket-based real-time price feed
    Automatic reconnection with exponential backoff
    """

    def __init__(self, symbols: list[str], config: dict[str, Any]):
        super().__init__(symbols, config)
        self.ws_url = config.get("websocket_url", "wss://ws-feed.exchange.coinbase.com")
        self.reconnect_delay = config.get("reconnect_delay", 1.0)
        self.max_reconnect_delay = config.get("max_reconnect_delay", 60.0)
        self.heartbeat_interval = config.get("heartbeat_interval", 30.0)

        self._websocket = None
        self._reconnect_attempts = 0
        self._running = False
        self._heartbeat_task = None
        self._receive_task = None
        self._ohlcv_buffers: dict[str, dict[str, deque]] = defaultdict(lambda: defaultdict(lambda: deque(maxlen=1000)))

    async def connect(self):
        """Connect to WebSocket feed"""
        if not WEBSOCKETS_AVAILABLE:
            raise ImportError("websockets library required: pip install websockets")

        self._running = True

        while self._running:
            try:
                logger.info("Connecting to WebSocket: %s", self.ws_url)

                self._websocket = await websockets.connect(
                    self.ws_url, ping_interval=self.heartbeat_interval, ping_timeout=10
                )

                # Subscribe to channels
                subscribe_msg = {
                    "type": "subscribe",
                    "product_ids": self.symbols,
                    "channels": ["ticker", "heartbeat"],
                }
                await self._websocket.send(json.dumps(subscribe_msg))

                self.active = True
                self._reconnect_attempts = 0

                logger.info("WebSocket connected, subscribed to %s symbols", len(self.symbols))

                # Cancel any leftover tasks from a previous connection cycle
                for _dangling in (
                    getattr(self, "_receive_task", None),
                    getattr(self, "_heartbeat_task", None),
                ):
                    if _dangling is not None and not _dangling.done():
                        _dangling.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await _dangling

                # Start tasks
                self._receive_task = asyncio.create_task(self._receive_loop())
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

                # Wait for disconnect
                await self._receive_task

            except Exception as e:
                logger.error("WebSocket error: %s", e)

                self.active = False

                if not self._running:
                    break

                # Exponential backoff
                delay = min(
                    self.reconnect_delay * (2**self._reconnect_attempts),
                    self.max_reconnect_delay,
                )
                self._reconnect_attempts += 1

                logger.info("Reconnecting in %ss (attempt %s)", delay, self._reconnect_attempts)

                await asyncio.sleep(delay)

    async def disconnect(self):
        """Disconnect from WebSocket"""
        self._running = False
        self.active = False

        if self._heartbeat_task:
            self._heartbeat_task.cancel()

        if self._receive_task:
            self._receive_task.cancel()

        if self._websocket:
            await self._websocket.close()

        logger.info("WebSocket disconnected")

    async def _receive_loop(self):
        """Main receive loop"""
        try:
            async for message in self._websocket:
                try:
                    data = json.loads(message)
                    await self._process_message(data)
                except json.JSONDecodeError:
                    logger.warning("Invalid JSON received: %s", message)

                except Exception as e:
                    logger.error("Message processing error: %s", e)

        except asyncio.CancelledError:
            ...  # nosec B110
        except Exception as e:
            logger.error("Receive loop error: %s", e)
        finally:
            # A stream that ends is not an active feed.
            #
            # `async for` returns silently when the server closes the socket
            # cleanly — no exception, no error path — so without this the flag
            # stayed True until someone called disconnect(), and nothing calls
            # disconnect() when the *other* end goes away. Health output and
            # every "is the feed up?" check read this flag, so a dead feed was
            # indistinguishable from a live one in exactly the window those
            # checks exist to catch.
            #
            # The reconnect loop in connect() sets it back to True once a new
            # connection is established, so this does not fight reconnection —
            # it only stops the interim from being reported as healthy.
            if self.active:
                logger.warning("WebSocket receive loop ended; marking feed inactive")
            self.active = False

    async def _process_message(self, data: dict):
        """Process incoming message"""
        msg_type = data.get("type")

        if msg_type == "ticker":
            # Process tick
            symbol = data.get("product_id")
            if symbol not in self.symbols:
                return

            # Prefer feed-provided timestamp to avoid local-clock skew
            _raw_ts = data.get("time")
            if _raw_ts:
                try:
                    _tick_ts = datetime.fromisoformat(str(_raw_ts).rstrip("Z")).replace(tzinfo=UTC).timestamp()
                except (ValueError, TypeError):
                    _tick_ts = time.time()
            else:
                _tick_ts = time.time()

            tick = Tick(
                symbol=symbol,
                timestamp=_tick_ts,
                bid=float(data.get("best_bid", 0)),
                ask=float(data.get("best_ask", 0)),
                mid=(float(data.get("best_bid", 0)) + float(data.get("best_ask", 0))) / 2,
                volume=float(data.get("volume_24h", 0)),
                bid_volume=float(data.get("bid_volume", 0)),
                ask_volume=float(data.get("ask_volume", 0)),
            )

            async with self._lock:
                self._last_prices[symbol] = tick

            # Update OHLCV buffers
            self._update_ohlcv_buffers(symbol, tick)

            # Notify callbacks
            self._notify_callbacks(tick)

        elif msg_type == "heartbeat":
            logger.debug("Heartbeat received")

        elif msg_type == "error":
            logger.error("WebSocket error message: %s", data)

    def _update_ohlcv_buffers(self, symbol: str, tick: Tick):
        """Update OHLCV buffers with new tick"""
        now = datetime.now(UTC)

        for timeframe, seconds in [
            ("1m", 60),
            ("5m", 300),
            ("15m", 900),
            ("1h", 3600),
            ("4h", 14400),
            ("1d", 86400),
        ]:
            bucket_time = int(now.timestamp() / seconds) * seconds

            buffer = self._ohlcv_buffers[symbol][timeframe]

            if buffer and buffer[-1].timestamp == bucket_time:
                # Update existing candle
                candle = buffer[-1]
                candle.high = max(candle.high, tick.mid)
                candle.low = min(candle.low, tick.mid)
                candle.close = tick.mid
                candle.volume += tick.volume
            else:
                # New candle
                new_candle = OHLCV(
                    timestamp=bucket_time,
                    open=tick.mid,
                    high=tick.mid,
                    low=tick.mid,
                    close=tick.mid,
                    volume=tick.volume,
                )
                buffer.append(new_candle)

    async def _heartbeat_loop(self):
        """Send periodic heartbeats"""
        try:
            while self._running:
                await asyncio.sleep(self.heartbeat_interval)
                if self._websocket and self._websocket.open:
                    try:
                        await self._websocket.send(json.dumps({"type": "heartbeat"}))
                    except Exception as e:
                        logger.warning("Heartbeat send failed: %s", e)

        except asyncio.CancelledError:
            ...  # nosec B110

    async def get_ohlcv(self, symbol: str, timeframe: str, limit: int = 100) -> list[OHLCV]:
        """Get OHLCV from buffer"""
        if symbol not in self._ohlcv_buffers or timeframe not in self._ohlcv_buffers[symbol]:
            return []

        buffer = self._ohlcv_buffers[symbol][timeframe]
        return list(buffer)[-limit:]

    def get_spread(self, symbol: str) -> float | None:
        """Get current spread for symbol"""
        tick = self.get_last_price(symbol)
        return tick.spread if tick else None


class RESTPriceFeed(PriceFeedBase):
    """
    REST API fallback for historical data
    """

    def __init__(self, symbols: list[str], config: dict[str, Any]):
        super().__init__(symbols, config)
        self.rest_url = config.get("rest_url", "https://api.exchange.coinbase.com")
        self.rate_limit_per_sec = config.get("rate_limit_per_sec", 10)
        self._session: aiohttp.ClientSession | None = None
        self._request_times: deque = deque(maxlen=100)
        self._cache: dict[str, Any] = {}
        self._cache_ttl = 5  # seconds

    async def connect(self):
        """Initialize REST client"""
        if not AIOHTTP_AVAILABLE:
            raise ImportError("aiohttp required: pip install aiohttp")

        self._session = aiohttp.ClientSession(
            headers={"Accept": "application/json"},
            timeout=aiohttp.ClientTimeout(total=30),
        )
        self.active = True
        logger.info("REST price feed initialized")

    async def disconnect(self):
        """Close REST client"""
        if self._session:
            await self._session.close()
        self.active = False

    async def _rate_limited_request(self, url: str) -> dict:
        """Make rate-limited request"""
        # Enforce rate limit
        now = time.time()
        while self._request_times and now - self._request_times[0] < 1.0:
            if len(self._request_times) >= self.rate_limit_per_sec:
                await asyncio.sleep(0.1)
                now = time.time()
            else:
                break

        self._request_times.append(now)

        async with self._session.get(url) as response:  # type: ignore[union-attr]
            if response.status == 200:
                return await response.json()
            raise ValueError(f"HTTP {response.status}: {await response.text()}")

    # Coinbase only lists crypto products.  Forex and commodity symbols are
    # never available on this endpoint — skip them immediately so the caller
    # falls through to yfinance without an ERROR log on every poll cycle.
    _COINBASE_SYMBOL_PREFIXES = ("BTC", "ETH", "SOL", "LTC", "BCH", "XRP", "DOGE", "ADA", "MATIC", "AVAX")

    def _is_coinbase_symbol(self, symbol: str) -> bool:
        """Return True only for symbols Coinbase Exchange actually carries."""
        s = symbol.upper().replace("-", "").replace("/", "")
        return any(s.startswith(p) for p in self._COINBASE_SYMBOL_PREFIXES)

    async def get_ohlcv(self, symbol: str, timeframe: str, limit: int = 100) -> list[OHLCV]:
        """Get OHLCV from Coinbase REST API.

        Returns an empty list immediately for non-crypto symbols (forex, gold,
        commodities) so the caller falls through to yfinance without making a
        doomed HTTP request or logging a spurious ERROR.
        """
        # Fast-path: Coinbase does not carry forex or commodity symbols.
        if not self._is_coinbase_symbol(symbol):
            logger.debug("REST feed: skipping %s (not a Coinbase product)", symbol)
            return []

        cache_key = f"{symbol}_{timeframe}_{limit}"

        # Check cache
        if cache_key in self._cache:
            cached_time, data = self._cache[cache_key]
            if time.time() - cached_time < self._cache_ttl:
                return data

        # Map timeframe to API granularity
        granularity_map = {
            "1m": 60,
            "5m": 300,
            "15m": 900,
            "1h": 3600,
            "6h": 21600,
            "1d": 86400,
        }
        granularity = granularity_map.get(timeframe, 3600)

        # Calculate time range
        end_time = datetime.now(UTC)
        start_time = end_time - timedelta(seconds=granularity * limit)

        url = (
            f"{self.rest_url}/products/{symbol}/candles?"
            f"granularity={granularity}&"
            f"start={start_time.isoformat()}&"
            f"end={end_time.isoformat()}"
        )

        try:
            raw = await self._rate_limited_request(url)

            # Coinbase Exchange (legacy) returns a bare list:
            #   [[time, low, high, open, close, volume], ...]
            # Coinbase Advanced Trade API returns a dict:
            #   {"candles": [{"start": ..., "low": ..., ...}, ...]}
            candles_raw = raw.get("candles", []) if isinstance(raw, dict) else raw  # already a list

            ohlcv_list = []
            for candle in reversed(candles_raw):  # newest-first → reverse to chronological
                if isinstance(candle, dict):
                    # Advanced Trade format
                    ohlcv_list.append(
                        OHLCV(
                            timestamp=int(candle.get("start", candle.get("time", 0))),  # type: ignore[arg-type]
                            low=float(candle.get("low", 0)),
                            high=float(candle.get("high", 0)),
                            open=float(candle.get("open", 0)),
                            close=float(candle.get("close", 0)),
                            volume=float(candle.get("volume", 0)),
                        )
                    )
                else:
                    # Legacy Exchange format: [time, low, high, open, close, volume]
                    ohlcv_list.append(
                        OHLCV(
                            timestamp=candle[0],
                            low=float(candle[1]),
                            high=float(candle[2]),
                            open=float(candle[3]),
                            close=float(candle[4]),
                            volume=float(candle[5]),
                        )
                    )

            # Cache result
            self._cache[cache_key] = (time.time(), ohlcv_list)

            return ohlcv_list

        except Exception as e:
            # Demote to WARNING — yfinance is the intended fallback for crypto
            # too, so a transient Coinbase outage is not an ERROR condition.
            logger.warning("REST feed error for %s: %s", symbol, e)
            return []


class RealTimePriceEngine:
    """
    Hybrid price engine with WebSocket primary and REST fallback.

    Features:
    - Automatic failover between WebSocket and REST
    - OHLCV aggregation from ticks
    - Spread monitoring
    - Latency tracking
    - Persistent tick storage via SQLAlchemy (batch-flushed to tick_data table)

    Tick persistence
    ----------------
    Pass a SQLAlchemy ``session_factory`` (e.g. the app's ``SessionLocal``) to
    enable durable tick storage.  Ticks are buffered in memory and flushed to
    the database in batches every ``tick_flush_interval`` seconds (default 5 s)
    or when the buffer reaches ``tick_batch_size`` entries (default 500).

    Without a session_factory the engine runs in memory-only mode — ticks are
    still available via the in-process deque buffers and Redis cache, but are
    lost on restart.

    Environment overrides
    ---------------------
    TICK_FLUSH_INTERVAL_SEC  — flush period in seconds (default 5)
    TICK_BATCH_SIZE          — max ticks per flush (default 500)
    TICK_PERSIST_ENABLED     — set to "0" to disable persistence even when a
                               session_factory is provided (useful in tests)
    """

    def __init__(self, config: dict[str, Any], session_factory=None, simulated_feed=None):
        """``simulated_feed`` is an optional dev/test harness object exposing the
        simulated-feed interface (``register_callback``/``start``/``stop``/
        ``get_ohlcv``/``get_last_price``/``get_status``). Production never passes
        one, so the engine cannot serve model-generated prices by default.
        See docs/audit/MERGE_AND_FIX_PLAN_2026-10-09.md (D1)."""
        self.config = config
        self.symbols = config.get("symbols", ["EURUSD", "XAUUSD"])

        # Primary and fallback feeds
        self._ws_feed = WebSocketPriceFeed(self.symbols, config)
        self._rest_feed = RESTPriceFeed(self.symbols, config)

        # Simulated feed: dev/test only. The production engine has no simulated
        # feed unless a harness injects one, and every simulated tick is labelled
        # source="simulated".  Without an injected feed every simulated mode is a
        # logged no-op, so no model-generated price can reach the app.
        self._sim_feed = simulated_feed
        # auto     — start the injected simulation only when no real tick has arrived
        # simulated — always on, when a feed was injected (operator/harness override)
        # off      — never (the default)
        self._feed_mode = os.getenv("PRICE_FEED_MODE", "off").strip().lower()
        self._sim_start_after_s = float(os.getenv("SIMULATED_START_AFTER_S", "20"))
        self._sim_started = False
        self._sim_started_at: float | None = None
        self._last_real_tick_at: float | None = None
        self._last_sim_tick_at: float | None = None
        self._started_at = time.time()

        # State
        self.active = False
        self._primary_active = False
        self._fallback_active = False
        self._latency_metrics: deque = deque(maxlen=1000)
        self._spread_metrics: dict[str, deque] = {s: deque(maxlen=100) for s in self.symbols}

        # Callbacks
        self._price_callbacks: list[Callable[[Tick], None]] = []
        self._candle_callbacks: list[Callable[[str, str, OHLCV], None]] = []

        # Tasks
        self._tasks: list[asyncio.Task] = []
        self._monitor_task: asyncio.Task | None = None
        self._tick_flush_task: asyncio.Task | None = None
        self._sim_watchdog_task: asyncio.Task | None = None

        # ── Tick persistence ──────────────────────────────────────────────────
        import os as _os

        self._session_factory = session_factory
        self._tick_persist_enabled: bool = (
            session_factory is not None and _os.getenv("TICK_PERSIST_ENABLED", "1") != "0"
        )
        self._tick_flush_interval: float = float(_os.getenv("TICK_FLUSH_INTERVAL_SEC", "5"))
        self._tick_batch_size: int = int(_os.getenv("TICK_BATCH_SIZE", "500"))
        # Pending ticks waiting to be flushed; bounded to avoid unbounded growth
        # if the DB is slow.  Oldest ticks are dropped when the buffer is full
        # (same behaviour as the existing deque(maxlen=1000) OHLCV buffers).
        self._tick_buffer: deque = deque(maxlen=self._tick_batch_size * 4)
        self._tick_buffer_lock = asyncio.Lock()

        # How many times OHLCV validation could not run at all. Kept as a
        # counter rather than left to the logs alone because a log line nobody
        # reads is not observability: this is checkable, and a non-zero value
        # means the engine has been handing out no bars instead of unchecked
        # ones, which an operator needs to be able to see.
        self._ohlcv_validation_failures: int = 0

    async def start(self):
        """Start price engine"""
        logger.info("Starting price engine for %s symbols", len(self.symbols))

        # Start fallback first
        try:
            await self._rest_feed.connect()
            self._fallback_active = True
            logger.info("REST fallback active")
        except Exception as e:
            logger.warning("REST fallback failed: %s", e)

        # Start primary WebSocket — skip when no URL is configured (e.g. tests)
        ws_url = self.config.get("websocket_url", "")
        if ws_url:
            try:
                ws_task = asyncio.create_task(self._ws_feed.connect())
                self._tasks.append(ws_task)
                self._primary_active = True

                # Register for updates
                self._ws_feed.register_callback(self._on_price_update)

                logger.info("WebSocket feed active")
            except Exception as e:
                logger.warning("WebSocket failed, using REST only: %s", e)

                self._primary_active = False
        else:
            logger.info("No WebSocket URL configured — running REST-only mode")

        self.active = self._primary_active or self._fallback_active

        # Start monitoring
        self._monitor_task = asyncio.create_task(self._monitor_loop())

        # Simulated-feed watchdog: starts the simulation when no real feed is
        # producing ticks, and stands it down when a real feed resumes.
        if self._sim_feed is not None:
            self._sim_watchdog_task = asyncio.create_task(self._sim_watchdog_loop())
        if self._feed_mode == "simulated":
            await self._start_sim_feed()

        # Start tick persistence flush loop if a session factory was provided
        if self._tick_persist_enabled:
            self._tick_flush_task = asyncio.create_task(self._tick_flush_loop(), name="tick_flush")
            logger.info(
                "Tick persistence enabled: flush every %.0fs, batch size %d",
                self._tick_flush_interval,
                self._tick_batch_size,
            )
        else:
            logger.info("Tick persistence disabled (no session_factory or TICK_PERSIST_ENABLED=0)")

        logger.info("Price engine started")

    async def stop(self):
        """Stop price engine"""
        logger.info("Stopping price engine")

        # Cancel tasks
        for task in self._tasks:
            task.cancel()

        if self._monitor_task:
            self._monitor_task.cancel()

        if self._sim_watchdog_task:
            self._sim_watchdog_task.cancel()
        await self._stop_sim_feed()

        # Stop tick flush loop and drain any remaining buffered ticks
        if self._tick_flush_task and not self._tick_flush_task.done():
            self._tick_flush_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._tick_flush_task
        if self._tick_persist_enabled and self._tick_buffer:
            await self._flush_ticks()

        # Disconnect feeds
        await self._ws_feed.disconnect()
        await self._rest_feed.disconnect()

        self.active = False
        logger.info("Price engine stopped")

    def _fan_out_tick(self, tick: Tick) -> None:
        """Metrics, persistence buffer and callback fan-out — shared by real
        and simulated ticks so both reach the broker and the tick table."""
        # Record metrics
        self._spread_metrics[tick.symbol].append(tick.spread)

        # Buffer tick for DB persistence (non-blocking — flush loop drains async)
        if self._tick_persist_enabled:
            self._tick_buffer.append(tick)

        # Notify callbacks
        for callback in self._price_callbacks:
            try:
                callback(tick)
            except Exception as e:
                logger.error("Price callback error: %s", e)

    def _on_price_update(self, tick: Tick):
        """Handle price update from WebSocket (a REAL tick)."""
        self._last_real_tick_at = time.time()
        self._fan_out_tick(tick)

    def _on_sim_tick(self, tick: Tick) -> None:
        """Handle a tick from the simulated feed.

        The broker and the tick table get the same treatment as a real tick —
        that is what makes the platform usable offline — but the tick never
        counts as real-feed evidence, and it is published to the event bus so
        the /ws/live broadcaster streams it like any other tick.
        """
        self._last_sim_tick_at = time.time()
        self._fan_out_tick(tick)
        # `spawn(require_loop=True)` is this pair of lines with the reference added: a
        # tick published to the bus on a loop nobody holds on to is a tick that may not
        # reach it, and the per-tick path is exactly where a dropped task turns into a
        # silent gap rather than one missing event. No loop (unit tests) is expected and
        # says nothing — the fan-out above already ran; a per-tick log line here would be
        # the only thing some test runs print.
        with contextlib.suppress(RuntimeError):
            spawn(self._publish_tick_to_bus(tick), name="tick_publish", require_loop=True)

    async def _publish_tick_to_bus(self, tick: Tick) -> None:
        """Publish a tick to the EventBus CH_TICK channel (fire-and-forget)."""
        try:
            from core.event_bus import bus

            await bus.publish_tick(
                {
                    "symbol": tick.symbol,
                    "bid": tick.bid,
                    "ask": tick.ask,
                    "mid": tick.mid,
                    "timestamp": tick.timestamp,
                    "source": getattr(tick, "source", "websocket"),
                }
            )
        except Exception as exc:
            logger.debug("Sim tick event-bus publish failed: %s", exc)

    async def _start_sim_feed(self) -> None:
        if self._sim_started:
            return
        if self._sim_feed is None:
            logger.error(
                "PRICE_FEED_MODE=%s requested a simulated feed, but none is injected. "
                "The simulated feed is dev/test-only; no simulated prices will be served.",
                self._feed_mode,
            )
            return
        self._sim_feed.register_callback(self._on_sim_tick)
        await self._sim_feed.start()
        self._sim_started = True
        self._sim_started_at = time.time()
        logger.warning(
            "Simulated price feed STARTED (mode=%s) — no live market data is "
            "reachable; prices are model-generated and labelled source='simulated'.",
            self._feed_mode,
        )

    async def _stop_sim_feed(self) -> None:
        if not self._sim_started:
            return
        await self._sim_feed.stop()
        self._sim_started = False
        self._sim_started_at = None
        logger.info("Simulated price feed stood down — a real feed is delivering ticks.")

    async def _sim_watchdog_loop(self) -> None:
        """Start/stop the simulated feed based on real-feed evidence.

        auto:      start once no real tick has arrived within
                   SIMULATED_START_AFTER_S of engine start; stand down when a
                   real tick arrives (the real feed wins from then on).
        simulated: always on (started in start()).
        off:       never.

        The check runs BEFORE the sleep so a zero start-after delay takes
        effect on the first pass rather than one interval in.
        """
        while self.active:
            try:
                if self._feed_mode == "simulated":
                    if not self._sim_started:
                        await self._start_sim_feed()
                elif self._feed_mode != "off":
                    if not self._sim_started:
                        idle_for = time.time() - self._started_at
                        if self._last_real_tick_at is not None:
                            idle_for = time.time() - self._last_real_tick_at
                        if idle_for >= self._sim_start_after_s:
                            await self._start_sim_feed()
                    elif (
                        # A real tick arrived AFTER the simulation started —
                        # the live feed is back and wins from here on.  If it
                        # dies again, the auto branch above restarts the
                        # simulation once no real tick has arrived for
                        # SIMULATED_START_AFTER_S.
                        self._last_real_tick_at is not None
                        and self._sim_started_at is not None
                        and self._last_real_tick_at >= self._sim_started_at
                    ):
                        await self._stop_sim_feed()
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Sim watchdog loop error: %s", exc)
                await asyncio.sleep(5)

    async def _tick_flush_loop(self) -> None:
        """Periodically flush buffered ticks to the tick_data table."""
        while True:
            try:
                await asyncio.sleep(self._tick_flush_interval)
                if self._tick_buffer:
                    await self._flush_ticks()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Tick flush loop error: %s", exc)

    async def _flush_ticks(self) -> None:
        """
        Drain the tick buffer and batch-insert into the tick_data table.

        Runs in a thread-pool executor so the SQLAlchemy synchronous session
        does not block the event loop.
        """
        if not self._tick_buffer:
            return

        # Drain up to _tick_batch_size ticks atomically
        async with self._tick_buffer_lock:
            batch = []
            for _ in range(min(self._tick_batch_size, len(self._tick_buffer))):
                if self._tick_buffer:
                    batch.append(self._tick_buffer.popleft())

        if not batch:
            return

        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, self._persist_tick_batch, batch)
            logger.debug("Tick flush: persisted %d ticks to DB", len(batch))
        except Exception as exc:
            requeued, dropped = self._requeue_failed_batch(batch)
            logger.error(
                "Tick flush: DB write failed (%s) — %d ticks requeued for retry, %d lost (buffer full)",
                exc,
                requeued,
                dropped,
            )

    def _requeue_failed_batch(self, batch: list) -> tuple[int, int]:
        """Put a batch whose write failed back at the head of the buffer.

        The batch has already been drained, so without this a failed write
        loses it outright: popped from the buffer, handed to an insert that
        raised, gone. A failed insert is usually transient — a locked table,
        a reconnect in progress, a disk that clears — and the retry one flush
        interval later succeeds. Discarding the batch treats every blip as
        permanent, and the cost is not visible where it happens: a gap in the
        tick table is indistinguishable from a market that did not trade, and
        every backfill and OHLCV rollup built on that table inherits it
        silently.

        Returns ``(requeued, dropped)``. The buffer is finite, so an outage
        that never clears cannot grow it without bound; when the batch will
        not fit, the *oldest* ticks are the ones dropped, because of two ticks
        that cannot both be kept the recent one is worth more. That same
        bound is what stops a permanently unwritable row from wedging the
        flush: new ticks keep evicting the old head, so the buffer stays a
        moving window of the newest ticks rather than a backlog that never
        drains.
        """
        capacity = self._tick_buffer.maxlen
        combined = list(batch) + list(self._tick_buffer)  # oldest first
        kept = combined[-capacity:] if capacity else combined
        dropped = len(combined) - len(kept)

        self._tick_buffer.clear()
        self._tick_buffer.extend(kept)
        return len(kept), dropped

    def _persist_tick_batch(self, batch: list) -> None:
        """
        Synchronous DB write — called from a thread-pool executor.

        Inserts a batch of Tick objects into the tick_data table using the
        SQLAlchemy TickData model.  A single transaction covers the whole batch
        so a partial failure rolls back cleanly.
        """
        try:
            from database.models import TickData
        except ImportError as exc:
            logger.error("Tick persistence: could not import TickData model: %s", exc)
            return

        try:
            with self._session_factory() as session:
                rows = [
                    TickData(
                        symbol=tick.symbol,
                        bid=tick.bid,
                        ask=tick.ask,
                        last_price=tick.mid,
                        volume=tick.volume,
                        timestamp=datetime.fromtimestamp(tick.timestamp, tz=UTC),
                        source=getattr(tick, "source", "websocket"),
                    )
                    for tick in batch
                ]
                session.bulk_save_objects(rows)
                session.commit()
        except Exception as exc:
            logger.error("Tick persistence: session write failed: %s", exc)
            raise

    def register_price_callback(self, callback: Callable[[Tick], None]):
        """Register for price updates"""
        self._price_callbacks.append(callback)

    def register_candle_callback(self, callback: Callable[[str, str, OHLCV], None]):
        """Register for candle updates"""
        self._candle_callbacks.append(callback)

    async def get_ohlcv(self, symbol: str, timeframe: str, limit: int = 100) -> list[OHLCV]:
        """
        Get OHLCV data, validated for price sanity and temporal ordering.

        Resolution order:
        1. WebSocket in-memory buffer (when primary feed is active)
        2. REST feed (Coinbase / configured endpoint)
        3. Simulated feed — a MOVING, warm-started series when no real source
           is reachable, so charts and pattern detection have real candles to
           work with.  Only runs while the watchdog has started it; the bars
           come from ticks labelled source="simulated".
        4. yfinance only when config/multi_source_feed.yaml declares a ticker
        5. Paper broker market_prices synthetic bars (last resort, deliberately
           degenerate and rejected by trading/ML callers that require movement)

        A different contract/future is never substituted for the requested
        instrument. An empty yfinance_ticker in the feed config is an explicit
        refusal, not a hole to fill with a proxy.

        Applies the data validation layer before returning bars to callers so
        that strategies and the ML pipeline never receive malformed data.
        """
        # 1. WebSocket buffer
        if self._primary_active:
            data = self._ws_feed.get_ohlcv(symbol, timeframe, limit)
            if data:
                return self._validate_ohlcv_list(data, symbol)  # type: ignore[arg-type]

        # 2. REST feed
        raw = await self._rest_feed.get_ohlcv(symbol, timeframe, limit)
        if raw:
            return self._validate_ohlcv_list(raw, symbol)

        # 3. Simulated feed — moving candles when offline (labelled simulated)
        if self._sim_started:
            sim_bars = self._sim_feed.get_ohlcv(symbol, timeframe, limit)
            if sim_bars:
                return self._validate_ohlcv_list(sim_bars, symbol)

        # 4. yfinance fallback — free, no API key required
        yf_data = await self._get_ohlcv_yfinance(symbol, timeframe, limit)
        if yf_data:
            return self._validate_ohlcv_list(yf_data, symbol)

        # 5. Paper broker synthetic bars (last resort — uses static market_prices)
        synth = self._get_ohlcv_from_broker(symbol, limit)
        return self._validate_ohlcv_list(synth, symbol)

    # ── yfinance OHLCV fallback ───────────────────────────────────────────────

    @staticmethod
    def _configured_yfinance_ticker(symbol: str) -> str | None:
        """Return the canonical configured Yahoo ticker, or None to refuse.

        config/multi_source_feed.yaml is the one source of truth. In
        particular, spot metals and oil intentionally carry an empty ticker
        because their futures/ETF proxies are different instruments.
        """
        try:
            from pathlib import Path
            import yaml

            config_path = Path(__file__).resolve().parent.parent / "config" / "multi_source_feed.yaml"
            with config_path.open("r", encoding="utf-8") as fh:
                cfg = yaml.safe_load(fh) or {}
            symbols = (cfg.get("multi_source_feed") or {}).get("symbols") or {}
            canonical = symbol.replace("/", "").replace("_", "").upper()
            entry = symbols.get(canonical)
            if not isinstance(entry, dict) or "yfinance_ticker" not in entry:
                logger.warning(
                    "OHLCV yfinance: %s has no declared ticker in multi_source_feed.yaml — refusing fallback",
                    symbol,
                )
                return None
            ticker = str(entry.get("yfinance_ticker") or "").strip()
            return ticker or None
        except Exception as exc:
            logger.warning(
                "OHLCV yfinance config unavailable for %s (%s) — refusing fallback rather than guessing a ticker",
                symbol,
                exc,
            )
            return None

    _YF_INTERVAL_MAP: dict[str, str] = {
        "1m": "1m",
        "5m": "5m",
        "15m": "15m",
        "30m": "30m",
        "1h": "1h",
        "4h": "1h",  # yfinance has no 4h; use 1h and let caller aggregate
        "1d": "1d",
        "1w": "1wk",
    }

    async def _get_ohlcv_yfinance(self, symbol: str, timeframe: str, limit: int) -> list[OHLCV]:
        """Fetch OHLCV from yfinance in a thread pool (non-blocking)."""
        # Cache consulted BEFORE importing yfinance, so a cached series is still
        # served when the library is unavailable — the import raises first
        # otherwise and a perfectly good cached result is thrown away.
        #
        # Keyed by symbol+timeframe only — NOT by limit.
        #
        # This path had no cache at all, and the Coinbase feed's cache above
        # keys on f"{symbol}_{timeframe}_{limit}", so callers asking for
        # different depths each triggered their own fetch. The deployed logs
        # showed XAUUSD 1h fetched at 50 bars and at 100 bars within the same
        # second, repeatedly — well past what yfinance tolerates, and about
        # to get much worse now that a single call can pull 2,000+ bars.
        #
        # One fetch at full depth serves every caller; shallower requests are
        # sliced from the tail on the way out.
        cache_key = f"{symbol}:{timeframe}"
        ttl = _YF_CACHE_TTL.get(timeframe, 60)
        cached = _YF_CACHE.get(cache_key)
        if cached and (time.time() - cached[0]) < ttl:
            bars = cached[1]
            return bars[-limit:] if limit else bars

        try:
            import yfinance as yf  # type: ignore[import-untyped]
            import pandas as pd

            ticker_sym = self._configured_yfinance_ticker(symbol)
            if not ticker_sym:
                logger.info(
                    "OHLCV yfinance: no valid configured fallback for %s — leaving data unavailable",
                    symbol,
                )
                return []
            interval = self._YF_INTERVAL_MAP.get(timeframe, "1h")

            # Determine period based on limit + interval.
            _period_map = {
                "1m": "7d",
                "5m": "60d",
                "15m": "60d",
                "30m": "60d",
                # 1h was "60d" — about 1,440 bars at best, and far fewer for
                # instruments that only trade in session hours. That capped the
                # chart no matter how large a `limit` the caller asked for.
                # yfinance serves 1h back to 730 days, which is ~17,500 bars
                # continuous and comfortably over the 2,000 the charts want.
                "1h": "730d",
                "1d": "10y",
                "1wk": "10y",
            }
            period = _period_map.get(interval, "60d")

            loop = asyncio.get_running_loop()

            def _fetch() -> list[OHLCV]:
                ticker = yf.Ticker(ticker_sym)
                df: pd.DataFrame = ticker.history(period=period, interval=interval, auto_adjust=True)
                if df.empty:
                    return []
                df = df.tail(limit)
                result: list[OHLCV] = []
                for ts, row in df.iterrows():
                    result.append(
                        OHLCV(
                            timestamp=int(ts.timestamp()),  # type: ignore[attr-defined]
                            open=float(row["Open"]),
                            high=float(row["High"]),
                            low=float(row["Low"]),
                            close=float(row["Close"]),
                            volume=float(row.get("Volume", 0)),
                        )
                    )
                return result

            data = await loop.run_in_executor(None, _fetch)
            if data:
                _YF_CACHE[cache_key] = (time.time(), data)
                logger.info(
                    "OHLCV yfinance: %s %s — %d bars fetched (cached %ds)",
                    symbol,
                    timeframe,
                    len(data),
                    ttl,
                )
            return data[-limit:] if limit else data
        except Exception as exc:
            logger.warning("OHLCV yfinance fallback failed for %s: %s", symbol, exc)
            return []

    def _get_ohlcv_from_broker(self, symbol: str, limit: int) -> list[OHLCV]:
        """
        Build synthetic OHLCV bars from the paper broker's static market_prices.
        Used only as a last resort when all real data sources are unavailable.
        Each bar spans 1 hour; price is constant (no movement fabricated).
        """
        try:
            from core.app_state import app_state

            broker = getattr(app_state, "broker", None)
            market_prices = getattr(broker, "market_prices", {}) if broker else {}
            price = market_prices.get(symbol)
            if not price or price <= 0:
                return []

            now = int(time.time())
            bars: list[OHLCV] = []
            for i in range(limit):
                ts = now - (limit - i) * 3600
                bars.append(
                    OHLCV(
                        timestamp=ts,
                        open=price,
                        high=price,
                        low=price,
                        close=price,
                        volume=0.0,
                    )
                )
            logger.debug(
                "OHLCV broker fallback: %s — %d synthetic bars (static price %.2f)",
                symbol,
                len(bars),
                price,
            )
            return bars
        except Exception as exc:
            logger.debug("OHLCV broker fallback failed for %s: %s", symbol, exc)
            return []

    def get_last_price(self, symbol: str) -> "Tick | None":
        """
        Return the most recent tick for *symbol*.

        Resolution order:
        1. WebSocket feed in-memory buffer
        2. REST feed in-memory buffer

        Seed prices in PaperTradingBroker are not a live feed and are therefore
        never converted into a fresh current-time tick here. Callers that need
        offline/demo seed prices can read the paper broker explicitly; callers
        using this interface are asking for observed market data.
        """
        from data_layer.orchestrator import canonical_symbol, fresh_quote, get_market_quote

        symbol = canonical_symbol(symbol)
        canonical = get_market_quote(symbol)
        if canonical is not None:
            return canonical  # type: ignore[return-value]
        # 1. WebSocket buffer
        tick = self._ws_feed.get_last_price(symbol)
        if fresh_quote(tick, symbol) is not None:
            return tick

        # 2. REST buffer
        tick = self._rest_feed.get_last_price(symbol)
        if fresh_quote(tick, symbol) is not None:
            return tick

        # 3. Simulated buffer (last resort — moving, but model-generated)
        if self._sim_started:
            tick = self._sim_feed.get_last_price(symbol)
            if fresh_quote(tick, symbol) is not None:
                return tick

        return None

    def _validate_ohlcv_list(self, bars: list, symbol: str) -> list:
        """
        Validate a list of OHLCV namedtuples/objects.

        Converts to DataFrame, runs validate_ohlcv, then converts back.
        Returns an empty list if validation is unavailable or fails: bars
        that were never checked are not handed to a caller that will
        trade on them. `self._ohlcv_validation_failures` counts how often
        that happened, so the condition is observable rather than silent.
        """
        if not bars:
            return bars
        try:
            import pandas as pd
            from data_layer.orchestrator import validate_ohlcv

            df = pd.DataFrame(
                [
                    {
                        "timestamp": getattr(b, "timestamp", i),
                        "open": getattr(b, "open", 0.0),
                        "high": getattr(b, "high", 0.0),
                        "low": getattr(b, "low", 0.0),
                        "close": getattr(b, "close", 0.0),
                        "volume": getattr(b, "volume", 0.0),
                    }
                    for i, b in enumerate(bars)
                ]
            )
            df = validate_ohlcv(df, symbol=symbol, strict=False, drop_bad_rows=True)
            # Reconstruct OHLCV objects from validated rows
            OHLCVType = type(bars[0])
            validated = []
            for _, row in df.iterrows():
                with contextlib.suppress(Exception):  # skip rows that can't be reconstructed
                    validated.append(
                        OHLCVType(
                            timestamp=row["timestamp"],
                            open=row["open"],
                            high=row["high"],
                            low=row["low"],
                            close=row["close"],
                            volume=row["volume"],
                        )
                    )
            if not validated:
                # Every bar failed validation.
                #
                # This used to be `return validated if validated else bars`,
                # which handed back the unvalidated input whenever validation
                # removed everything. A caller cannot distinguish "these bars
                # passed" from "these bars were so bad that all of them were
                # removed, so here they are anyway", and they go on to feed
                # strategies that place orders. A check that returns exactly
                # what it rejected is worse than no check at all, because the
                # caller believes the data was examined.
                logger.warning(
                    "OHLCV validation rejected every bar for %s (%d rows) — "
                    "returning none rather than passing through unvalidated data",
                    symbol,
                    len(bars),
                )
                return []
            return validated
        except ImportError as exc:
            # Validation could not run at all — a missing dependency, most
            # likely. It is tempting to treat that as "non-fatal for the live
            # feed" and carry on with the unchecked bars, and that is exactly
            # what this branch used to do. It is how OHLCV validation was
            # silently disabled for a period: the import failed, every bar was
            # returned unverified, and the tests still passed because they were
            # no longer exercising anything.
            #
            # The comment was half right — a validation crash should not take
            # the feed down. It was wrong about the remedy. Not crashing is not
            # the same as passing along data that was never checked.
            self._ohlcv_validation_failures += 1
            logger.critical(
                "OHLCV validation unavailable for %s (%s) — returning no bars rather than %d unvalidated ones",
                symbol,
                exc,
                len(bars),
            )
            return []
        except Exception as exc:
            self._ohlcv_validation_failures += 1
            logger.error(
                "OHLCV validation failed for %s (%s: %s) — returning no bars rather than %d unvalidated ones",
                symbol,
                type(exc).__name__,
                exc,
                len(bars),
            )
            return []

    async def _monitor_loop(self):
        """Monitor feed health"""
        while self.active:
            try:
                # Check WebSocket health
                if self._primary_active and not self._ws_feed.active:
                    logger.warning("WebSocket disconnected, activating REST fallback")
                    self._primary_active = False

                # Log statistics
                avg_spreads = {
                    s: np.mean(list(self._spread_metrics[s])) if self._spread_metrics[s] else 0 for s in self.symbols
                }

                logger.debug("Price engine stats: %s", avg_spreads)

                await asyncio.sleep(60)  # Check every minute

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Monitor loop error: %s", e)

                await asyncio.sleep(5)

    def get_status(self) -> dict[str, Any]:
        """Get engine status"""
        now = time.time()
        return {
            "active": self.active,
            "primary_active": self._primary_active,
            "fallback_active": self._fallback_active,
            "symbols": self.symbols,
            "websocket_connected": self._ws_feed.active if self._ws_feed else False,
            "rest_available": self._rest_feed.active if self._rest_feed else False,
            # Simulated-feed transparency: the UI badges these prices as
            # model-generated rather than live.
            "feed_mode": self._feed_mode,
            "simulated_active": self._sim_started,
            "simulated_status": self._sim_feed.get_status() if self._sim_started else None,
            "last_real_tick_age_s": (round(now - self._last_real_tick_at, 1) if self._last_real_tick_at else None),
            "last_sim_tick_age_s": (round(now - self._last_sim_tick_at, 1) if self._last_sim_tick_at else None),
        }


# Convenience function
async def create_price_engine(config: dict[str, Any]) -> RealTimePriceEngine:
    """Factory function to create price engine"""
    engine = RealTimePriceEngine(config)
    await engine.start()
    return engine
