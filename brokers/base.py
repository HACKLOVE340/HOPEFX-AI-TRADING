# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Base Broker Connector

Abstract base class for all broker integrations.
"""

import asyncio
import functools
import logging
import math
import inspect
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, TypeVar, cast

from core.side import LONG_SPELLINGS, SHORT_SPELLINGS

logger = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., Any])


class OrderOutcomeUnknownError(RuntimeError):
    """The order may have reached the venue and its outcome is not known.

    Never a rejection: a caller must not resend or re-route it, only
    reconcile it at the venue (by client order id where one was sent).
    """


class BrokerUnavailableError(RuntimeError):
    """The broker is disconnected or a broker request failed.

    Raised by broker adapters when a position/order query cannot reach the
    venue. Callers must distinguish this from a genuine empty result:
    "the account is flat" and "the broker is unreachable" are different
    facts, and treating the second as the first destroys local position
    state.
    """


def with_retry(
    max_attempts: int = 3,
    backoff: float = 1.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[_F], _F]:
    """
    Decorator: retry a broker call up to *max_attempts* times with exponential
    backoff.  Works on both sync and async callables.

    Args:
        max_attempts: Maximum number of attempts (default 3).
        backoff: Base backoff in seconds, doubled each attempt (default 1.0).
        exceptions: Exception types to catch and retry on.
    """

    def decorator(fn: _F) -> _F:
        if asyncio.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                delay = backoff
                last_exc: Exception = RuntimeError("no attempts made")
                for attempt in range(1, max_attempts + 1):
                    try:
                        return await fn(*args, **kwargs)
                    except exceptions as exc:
                        last_exc = exc
                        if attempt < max_attempts:
                            logger.warning(
                                "%s attempt %d/%d failed (%s); retrying in %.1fs",
                                fn.__qualname__,
                                attempt,
                                max_attempts,
                                exc,
                                delay,
                            )
                            await asyncio.sleep(delay)
                            delay *= 2
                        else:
                            logger.error(
                                "%s failed after %d attempts: %s",
                                fn.__qualname__,
                                max_attempts,
                                exc,
                            )
                raise last_exc

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(fn)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = backoff
            last_exc: Exception = RuntimeError("no attempts made")
            for attempt in range(1, max_attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    if attempt < max_attempts:
                        logger.warning(
                            "%s attempt %d/%d failed (%s); retrying in %.1fs",
                            fn.__qualname__,
                            attempt,
                            max_attempts,
                            exc,
                            delay,
                        )
                        time.sleep(delay)
                        delay *= 2
                    else:
                        logger.error(
                            "%s failed after %d attempts: %s",
                            fn.__qualname__,
                            max_attempts,
                            exc,
                        )
            raise last_exc

        return sync_wrapper  # type: ignore[return-value]

    return decorator


class RateLimiter:
    """
    Token-bucket rate limiter for broker API calls.

    Args:
        calls_per_second: Maximum calls allowed per second (default 10).
    """

    def __init__(self, calls_per_second: float = 10.0) -> None:
        self._rate = calls_per_second
        self._tokens = calls_per_second
        self._last: float = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Block until a token is available."""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last
            self._last = now
            self._tokens = min(self._rate, self._tokens + elapsed * self._rate)
            if self._tokens < 1.0:
                wait = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait)
                self._tokens = 0.0
            else:
                self._tokens -= 1.0


class OrderType(Enum):
    """Order types"""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class OrderSide(Enum):
    """Order side"""

    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(Enum):
    """Order status"""

    PENDING = "pending"
    OPEN = "open"
    FILLED = "filled"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class Order:
    """Order data structure.

    Canonical fields
    ----------------
    average_price : float | None
        Fill price set by the broker after execution.

    Aliases (read-only properties)
    --------------------------------
    average_fill_price  — same as average_price (legacy name used by brokers/__init__.py)
    filled_price        — same as average_price (legacy name used by cme_comex, cpp_shim)
    """

    id: str
    symbol: str
    side: OrderSide
    type: OrderType
    quantity: float
    price: float | None = None
    stop_price: float | None = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    average_price: float | None = None
    timestamp: datetime | None = None
    metadata: dict[str, Any] | None = None
    # Bracket order tracking, set by paper trading and OCO helpers.
    brackets_requested: bool = False
    brackets_applied: bool = False

    @property
    def average_fill_price(self) -> float | None:
        """Alias for average_price (brokers/__init__.py legacy name)."""
        return self.average_price

    @property
    def filled_price(self) -> float | None:
        """Alias for average_price (cme_comex / cpp_shim legacy name)."""
        return self.average_price


# Canonical side values accepted by Position.from_side_str(). One vocabulary for
# the whole repository lives in core/side.py (MASTER_OUTSTANDING §A9); these are
# the same objects, compared after strip().lower().
_SIDE_BUY_ALIASES = LONG_SPELLINGS
_SIDE_SELL_ALIASES = SHORT_SPELLINGS


@dataclass
class Position:
    """Position data structure.

    ``side`` is normalised to ``OrderSide`` (BUY / SELL) on construction.
    Legacy string values "LONG"/"SHORT"/"BUY"/"SELL" are accepted and
    automatically converted by ``__post_init__`` — no callers need changing.

    Backward-compat helpers
    -----------------------
    side_str  — returns "LONG" / "SHORT" for code that expects the old format
    """

    symbol: str
    side: "OrderSide | str"  # accepts str; normalised to OrderSide in __post_init__
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float
    realized_pnl: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    timestamp: datetime | None = None
    id: str = ""  # position identifier (defaults to symbol if empty)
    # Extended attributes set by paper trading when restoring positions.
    entry_commission: float = 0.0
    # The pre-slippage mid the entry fill was priced from. Kept so realised
    # execution cost is measurable: the paper broker's costs are paid in the fill
    # PRICE (half-spread + slippage), while `commission_per_lot` defaults to 0.0.
    entry_mid: float | None = None
    model_version: str | None = None
    model_realized_pnl: float = 0.0
    model_outcome_pnl: float | None = None

    def __post_init__(self) -> None:
        """Normalise side to OrderSide enum regardless of what was passed."""
        if isinstance(self.side, str):
            _s = self.side.strip().lower()
            if _s in _SIDE_BUY_ALIASES:
                object.__setattr__(self, "side", OrderSide.BUY)
            elif _s in _SIDE_SELL_ALIASES:
                object.__setattr__(self, "side", OrderSide.SELL)
            else:
                raise ValueError(
                    f"Position.side {self.side!r} is not recognised. Use 'BUY', 'SELL', 'LONG', or 'SHORT'."
                )

    @property
    def side_str(self) -> str:
        """Return 'LONG' / 'SHORT' for legacy callers that expect the old str format."""
        return "LONG" if self.side == OrderSide.BUY else "SHORT"

    @classmethod
    def from_side_str(
        cls,
        symbol: str,
        side: "str | OrderSide",
        quantity: float,
        entry_price: float,
        current_price: float,
        unrealized_pnl: float,
        **kwargs,
    ) -> "Position":
        """Construct a Position accepting 'LONG'/'SHORT'/'BUY'/'SELL' or OrderSide."""
        return cls(
            symbol=symbol,
            side=side,  # __post_init__ handles normalisation
            quantity=quantity,
            entry_price=entry_price,
            current_price=current_price,
            unrealized_pnl=unrealized_pnl,
            **kwargs,
        )


def closing_side(position: "Position") -> "OrderSide":
    """The side that flattens *position*.

    Four adapters wrote this inline as::

        close_side = OrderSide.SELL if pos.side == "LONG" else OrderSide.BUY

    and `Position.__post_init__` normalises `side` to an `OrderSide`, so that
    comparison put an enum member against a string and was False for every
    position ever constructed. The dead branch's `else` ran every time: closing
    a SHORT bought, which is right, and closing a LONG *also* bought, which
    doubled the position instead of flattening it.

    Reading the normalised value is the fix; a single named function is so the
    four adapters cannot drift apart again, and so the behaviour has somewhere
    to be tested. See `tests/unit/test_closing_a_long_sells_it.py`.
    """
    return OrderSide.SELL if position.side == OrderSide.BUY else OrderSide.BUY


@dataclass
class AccountInfo:
    """Account information.

    **This is the only AccountInfo type.** ``brokers/oanda.py`` previously
    defined a second dataclass of the same name with ``nav`` instead of
    ``equity`` and no dict accessors; because the live money path reads account
    info with ``.get("equity")`` (``risk/manager.py`` ``assess_risk``,
    ``api/ws_live.py`` equity broadcaster), wiring the async OANDA broker made
    every pre-trade risk assessment raise ``AttributeError`` — swallowed and
    reported as a risk-limit block. Do not reintroduce a broker-local variant;
    add optional fields here instead.

    ``equity`` is the mark-to-market account value (OANDA calls it NAV): it
    includes unrealised P&L on open positions. Drawdown gates must use it
    rather than ``balance``, which excludes floating losses.
    """

    balance: float
    equity: float
    margin_used: float
    margin_available: float
    positions_count: int
    timestamp: datetime | None = None
    # Optional venue metadata — defaulted so every existing constructor keeps
    # working, and so brokers that report them do not have to drop the data.
    account_id: str = ""
    currency: str = "USD"
    unrealized_pnl: float = 0.0
    #: Open positions whose unrealized P&L cannot be measured in ``currency``
    #: (a paper cross pair with no live quote->USD rate). Their P&L is left
    #: out of ``unrealized_pnl`` and ``equity``, which are then incomplete.
    pnl_unmeasured_symbols: tuple[str, ...] = ()
    # Positions whose margin could not be measured (no contract-spec row, or no
    # live USD rate). ``margin_used`` excludes them rather than inventing a
    # figure, and ``margin_available`` is then 0.0 as a refusal, not a measure.
    margin_unmeasured_symbols: tuple[str, ...] = ()

    @property
    def nav(self) -> float:
        """Alias for :attr:`equity` — OANDA's name for the same quantity."""
        return self.equity

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-style read used across the live path.

        Note this is ``getattr``-based, so a **missing field returns the
        caller's default**. Callers must not pass a plausible-looking default
        for a value they cannot safely fabricate — notably account equity,
        where a default would be sized against as if it were real.
        """
        return getattr(self, key, default)


@dataclass
class MarketOrderResult:
    """Normalised market-order fill result.

    Returned by ``BrokerConnector.place_market_order`` so the live order router
    can read ``order_id`` / ``average_fill_price`` / ``filled_quantity`` /
    ``status`` uniformly regardless of each broker's native ``Order`` shape
    (some expose ``id`` + ``average_price``, others ``order_id`` +
    ``average_fill_price``).
    """

    order_id: str
    average_fill_price: float | None
    filled_quantity: float | None
    status: str
    pnl: float = 0.0
    commission: float = 0.0
    slippage: float = 0.0
    raw: Any = None
    # False when a stop_loss/take_profit was supplied by the caller but NOT
    # placed with the broker. The base adapter cannot attach brackets at market
    # entry, and silently returning success for a stop that does not exist is
    # how a trader ends up believing they are protected. Callers that accepted a
    # bracket from a user MUST surface this. See docs/audit F151.
    brackets_applied: bool = True
    brackets_requested: bool = False

    @property
    def fill_price(self) -> float | None:
        """Alias used by some call sites."""
        return self.average_fill_price

    @classmethod
    def from_order(cls, order: Any) -> "MarketOrderResult":
        """Build from any broker Order/result by probing common field names."""

        def _g(*names: str, default: Any = None) -> Any:
            for n in names:
                v = order.get(n) if isinstance(order, dict) else getattr(order, n, None)
                if v is not None:
                    return v
            return default

        def _measurement(*names: str) -> float | None:
            value = _g(*names)
            if value is None or isinstance(value, bool):
                return None
            try:
                measured = float(value)
            except (ValueError, TypeError, OverflowError):
                return None
            return measured if math.isfinite(measured) else None

        status = _g("status", default="")
        status_str = str(getattr(status, "value", status) or "").lower()
        if status_str in {"partially_filled", "partial_fill"}:
            status_str = "partial"
        order_id = str(_g("order_id", "id", default="") or "")
        # Requested quantity and limit price describe intent, never execution.
        # Keep missing measurements unavailable so every downstream caller can
        # reconcile the acknowledgement without counting a fictional fill.
        fill_price = _measurement("average_fill_price", "average_price", "fill_price", "filled_price")
        filled_quantity = _measurement("filled_quantity")
        if status_str in {"filled", "partial"} and (not order_id or filled_quantity is None or filled_quantity <= 0):
            status_str = "uncertain"
        return cls(
            order_id=order_id,
            average_fill_price=fill_price,
            filled_quantity=filled_quantity,
            status=status_str,
            pnl=float(_g("pnl", "realized_pnl", default=0.0) or 0.0),
            commission=float(_g("commission", default=0.0) or 0.0),
            slippage=float(_g("slippage", default=0.0) or 0.0),
            raw=order,
        )


class BrokerConnector(ABC):
    """
    Abstract base class for all broker connectors.

    All lifecycle methods are declared as async to match the real network I/O
    contract of live broker integrations (OANDA REST, MT5 SDK, IBKR TWS).
    Sync brokers (e.g. PaperTradingBroker) may implement sync bodies — Python
    allows a concrete class to override an async abstract method with a sync
    method as long as the caller awaits the result only when it is a coroutine.

    Required implementations:
    - connect() / disconnect()
    - place_order() / cancel_order() / get_order()
    - get_positions() / close_position()
    - get_account_info()
    - get_market_data()
    """

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.connected = False
        self.name = self.__class__.__name__
        # A token bucket only limits anything if some request path awaits it.
        #
        # Measured 2026-11-17: this constructor built a `RateLimiter` on *every* connector
        # from a `rate_limit_rps` config key, and `acquire()` had exactly zero call sites
        # outside its own unit tests — repo-wide. So the attribute read as an armed control to
        # anyone grepping for rate limiting, the config key changed nothing, and `brokers/*`
        # carried a limiter object whose only effect was memory. (The paths that really are
        # bounded — `execution/async_engine.py` per-venue semaphores, `brokers/__init__.py`,
        # OANDA's reactive 429/Retry-After backoff — are separate mechanisms and still work.)
        #
        # It is opt-in now. `enable_rate_limiting()` builds it, `throttle()` awaits it, and a
        # connector that sets the key without calling either hears about it once, because the
        # key is evidence that someone wanted the limit.
        self.rate_limiter: RateLimiter | None = None
        if config.get("rate_limit_rps") is not None:
            logger.warning(
                "%s: config sets rate_limit_rps=%r, but no request path in this connector "
                "awaits a limiter — call enable_rate_limiting() and `await self.throttle()` "
                "around the calls that need pacing, or drop the key so it stops looking "
                "configured",
                self.name,
                config["rate_limit_rps"],
            )
        logger.info("Initialized %s broker connector", self.name)

    def enable_rate_limiting(self) -> RateLimiter:
        """Build this connector's token bucket, sized by `rate_limit_rps` (default 10 req/s).

        Kept separate from the constructor on purpose: a connector that never awaits
        `throttle()` should not own a limiter that looks active, and a connector that does
        should say so at one call site rather than rely on a default.
        """
        self.rate_limiter = RateLimiter(
            calls_per_second=float(self.config.get("rate_limit_rps", 10.0)),
        )
        return self.rate_limiter

    async def throttle(self) -> None:
        """Wait for one request token; a no-op while `rate_limiter` is None."""
        if self.rate_limiter is not None:
            await self.rate_limiter.acquire()

    @abstractmethod
    async def connect(self) -> bool:
        """Open connection to the broker. Returns True on success."""

    @abstractmethod
    async def disconnect(self) -> bool:
        """Close connection to the broker. Returns True on success."""

    @abstractmethod
    async def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: float,
        price: float | None = None,
        stop_price: float | None = None,
        **kwargs: Any,
    ) -> Order:
        """
        Place an order.

        Args:
            symbol: Trading symbol
            side: Buy or sell
            order_type: Market, limit, stop, etc.
            quantity: Order quantity in units
            price: Limit price (limit orders only)
            stop_price: Stop trigger price (stop orders only)
            **kwargs: Broker-specific parameters

        Returns:
            Filled or pending Order object
        """

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order. Returns True if successfully cancelled."""

    @abstractmethod
    async def get_order(self, order_id: str) -> Order | None:
        """Fetch a single order by ID. Returns None if not found."""

    @abstractmethod
    async def get_positions(self) -> list[Position]:
        """Return all currently open positions."""

    @abstractmethod
    async def close_position(self, symbol: str) -> bool:
        """Close the open position for *symbol*. Returns True on success."""

    def get_last_close_fill_price(self, position_ref: str) -> float | None:
        """Actual fill price of the most recent close for *position_ref*.

        ``position_ref`` is whatever identifier was passed to
        :meth:`close_position` (symbol or position id). Returns ``None`` when
        the broker does not record close fills — callers must then fall back to
        the last known mark price. This default keeps existing adapters
        unchanged; brokers that know the real close fill (e.g. paper, and
        eventually the live adapters) override it so realised P&L is booked at
        the executed price rather than a stale cached mark."""
        return None

    @abstractmethod
    async def get_account_info(self) -> AccountInfo:
        """Return current account balance, equity, and margin details."""

    @abstractmethod
    async def get_market_data(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Return OHLCV bars for *symbol*.

        Args:
            symbol: Trading symbol (e.g. "XAU_USD")
            timeframe: Bar timeframe string (e.g. "1h", "4h", "1d")
            limit: Number of bars to return

        Returns:
            List of dicts with keys: timestamp, open, high, low, close, volume
        """

    async def cancel_all_orders(self) -> list[str]:
        """
        Cancel all open/pending orders and close all positions at market.

        Called by the kill switch on activation. Default implementation
        iterates get_positions() and calls close_position() for each.
        Brokers with a native mass-cancel API (IBKR reqGlobalCancel,
        OANDA bulk close) should override this method.

        Returns list of successfully cancelled/closed position IDs.
        """
        cancelled: list[str] = []
        try:
            positions_result = self.get_positions()
            # Support sync overrides as well as the async base contract.
            if inspect.isawaitable(positions_result):
                positions = await asyncio.wait_for(cast(Awaitable[list[Position]], positions_result), timeout=10.0)
            else:
                positions = cast(list[Position], positions_result)
        except Exception as exc:
            logger.warning("%s.cancel_all_orders: get_positions failed: %s", self.name, exc)
            return cancelled

        if not positions:
            logger.info("%s.cancel_all_orders: no open positions", self.name)
            return cancelled

        for pos in positions:
            symbol = pos.symbol if hasattr(pos, "symbol") else str(pos)
            try:
                close_result = self.close_position(symbol)
                if inspect.isawaitable(close_result):
                    closed = await asyncio.wait_for(cast(Awaitable[bool], close_result), timeout=5.0)
                else:
                    closed = cast(bool, close_result)
                if closed:
                    cancelled.append(symbol)
                    logger.info("%s.cancel_all_orders: closed %s", self.name, symbol)
                else:
                    logger.warning("%s.cancel_all_orders: close_position(%s) returned False", self.name, symbol)
            except Exception as exc:
                logger.error("%s.cancel_all_orders: close_position(%s) raised: %s", self.name, symbol, exc)

        return cancelled

    async def place_market_order(
        self,
        symbol: str,
        side: "OrderSide | str",
        quantity: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        **kwargs: Any,
    ) -> MarketOrderResult:
        """Uniform market-order entry point used by the live order router.

        Adapts the connector's ``place_order()`` (OrderSide/OrderType enums,
        broker-native Order return) to the ``(symbol, side, quantity)`` contract
        the router calls, and normalises the result to ``MarketOrderResult`` so
        ``order_id`` / ``average_fill_price`` / ``filled_quantity`` / ``status``
        are readable regardless of broker. Handles both sync and async
        ``place_order`` bodies.

        Bracket ``stop_loss`` / ``take_profit`` are not applied at market entry
        here (per-broker support varies); they are logged and ignored so a
        connector without bracket support never raises on extra kwargs.
        """
        side_enum = side if isinstance(side, OrderSide) else OrderSide(str(side).upper())
        _brackets_requested = stop_loss is not None or take_profit is not None
        if _brackets_requested:
            # WARNING, not DEBUG: the caller asked for a stop and is not getting
            # one. At DEBUG this was invisible at the default log level, so a
            # user-entered stop-loss was accepted by the UI, forwarded by the
            # API, discarded here, and the order still returned 201 Created.
            logger.warning(
                "%s.place_market_order: bracket SL/TP NOT placed with the broker "
                "(no bracket support in this adapter); SL=%s TP=%s — the position "
                "is UNPROTECTED unless a stop is placed separately.",
                self.name,
                stop_loss,
                take_profit,
            )
        order_result = self.place_order(
            symbol=symbol,
            side=side_enum,
            order_type=OrderType.MARKET,
            quantity=quantity,
            price=None,
            stop_price=None,
        )
        if inspect.isawaitable(order_result):
            order = await cast(Awaitable[Order], order_result)
        else:
            order = cast(Order, order_result)
        if order is None:
            raise RuntimeError(f"{self.name}: market order rejected (place_order returned None)")
        normalised = MarketOrderResult.from_order(order)
        # Record truthfully whether the caller's bracket made it to the broker.
        normalised.brackets_requested = _brackets_requested
        normalised.brackets_applied = not _brackets_requested
        return normalised

    def is_connected(self) -> bool:
        """
        Check if connected to broker.

        Returns:
            Connection status
        """
        return self.connected

    def __repr__(self) -> str:
        return f"{self.name}(connected={self.connected})"
