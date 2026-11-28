# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Broker Module - PRODUCTION VERSION
Fixed: Thread safety, proper position tracking, realistic simulation, timeouts
"""

import abc
import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import timezone
from enum import Enum
from typing import Any

from brokers.base import BrokerConnector

UTC = timezone.utc

logger = logging.getLogger(__name__)

try:
    import aiohttp

    AIOHTTP_AVAILABLE = True
except ImportError:
    AIOHTTP_AVAILABLE = False
    logger.warning("aiohttp not available, OANDA broker disabled")

try:
    import numpy as np  # noqa: F401

    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    ERROR = "error"


@dataclass
class Order:
    id: str
    symbol: str
    side: OrderSide
    type: OrderType
    quantity: float
    price: float | None = None
    stop_price: float | None = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    average_fill_price: float = 0.0
    created_at: float = field(default_factory=time.time)
    filled_at: float | None = None
    rejected_reason: str | None = None
    commission: float = 0.0
    slippage: float = 0.0
    # Bracket order tracking, set by paper trading and OCO helpers.
    brackets_requested: bool = False
    brackets_applied: bool = False

    @property
    def remaining_quantity(self) -> float:
        return self.quantity - self.filled_quantity

    @property
    def is_complete(self) -> bool:
        return self.status in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
        )

    @property
    def average_price(self) -> float:
        """Alias for average_fill_price (brokers/base.py canonical name)."""
        return self.average_fill_price

    @property
    def filled_price(self) -> float:
        """Alias for average_fill_price (cme_comex / cpp_shim legacy name)."""
        return self.average_fill_price

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side.value,
            "type": self.type.value,
            "quantity": self.quantity,
            "price": self.price,
            "status": self.status.value,
            "filled_quantity": self.filled_quantity,
            "average_fill_price": self.average_fill_price,
            "commission": self.commission,
            "slippage": self.slippage,
            "created_at": self.created_at,
        }


@dataclass
class Position:
    id: str
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0
    opened_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    stop_loss: float | None = None
    take_profit: float | None = None
    total_commission: float = 0.0
    # Extended attributes set by paper trading when restoring positions.
    entry_commission: float = 0.0
    model_version: str | None = None
    model_realized_pnl: float = 0.0
    model_outcome_pnl: float | None = None

    @property
    def market_value(self) -> float:
        return self.quantity * self.current_price

    @property
    def total_pnl(self) -> float:
        return self.unrealized_pnl + self.realized_pnl

    def update_price(self, new_price: float) -> None:
        """Update position with new price"""
        self.current_price = new_price
        self.updated_at = time.time()

        if self.side == OrderSide.BUY:
            self.unrealized_pnl = (new_price - self.entry_price) * self.quantity
        else:
            self.unrealized_pnl = (self.entry_price - new_price) * self.quantity

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side.value,
            "quantity": self.quantity,
            "entry_price": self.entry_price,
            "current_price": self.current_price,
            "unrealized_pnl": self.unrealized_pnl,
            "realized_pnl": self.realized_pnl,
            "total_pnl": self.total_pnl,
            "market_value": self.market_value,
            "opened_at": self.opened_at,
        }


class BaseBroker(abc.ABC):
    """
    Abstract base class for all broker integrations.

    Concrete subclasses must implement every ``@abc.abstractmethod``.
    Attempting to instantiate a subclass with unimplemented methods raises
    ``TypeError`` at construction time — not silently at the first call.

    ``close_all_positions`` and ``cancel_all_orders`` have default
    implementations built on ``close_position`` / ``cancel_order`` and do
    not need to be overridden unless the broker offers a native bulk API.
    """

    def __init__(self) -> None:
        self.connected = False
        self._lock = asyncio.Lock()
        self._session: Any = None
        self._connection_lock = asyncio.Lock()

    @abc.abstractmethod
    async def connect(self) -> None:
        """Open the broker connection / authenticate."""

    @abc.abstractmethod
    async def disconnect(self) -> bool:
        """Close the broker connection and report whether cleanup succeeded."""

    @abc.abstractmethod
    async def get_account_info(self) -> dict[str, Any]:
        """Return account balance, margin, and metadata."""

    @abc.abstractmethod
    async def place_market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        **kwargs,
    ) -> Order:
        """Submit a market order and return the filled Order object."""

    @abc.abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order. Returns True on success."""

    @abc.abstractmethod
    async def get_positions(self) -> list[Position]:
        """Return all open positions."""

    @abc.abstractmethod
    async def close_position(self, position_id: str) -> bool:
        """Close a single position by ID. Returns True on success."""

    async def close_all_positions(self) -> list[str]:
        """Close all open positions. Returns list of successfully closed IDs."""
        positions = await self.get_positions()
        closed: list[str] = []
        failed: list[str] = []

        for pos in positions:
            try:
                if await self.close_position(pos.id):
                    closed.append(pos.id)
                else:
                    failed.append(pos.id)
            except Exception as exc:
                logger.error("Failed to close position %s: %s", pos.id, exc)
                failed.append(pos.id)

        if failed:
            logger.warning("Failed to close %d positions: %s", len(failed), failed)

        return closed

    @abc.abstractmethod
    async def get_pending_orders(self) -> list[Order]:
        """Return all pending (unfilled) orders."""

    async def cancel_all_orders(self) -> list[str]:
        """Cancel all pending orders. Returns list of successfully cancelled IDs."""
        orders = await self.get_pending_orders()
        cancelled: list[str] = []
        failed: list[str] = []

        for order in orders:
            try:
                if await self.cancel_order(order.id):
                    cancelled.append(order.id)
                else:
                    failed.append(order.id)
            except Exception as exc:
                logger.error("Failed to cancel order %s: %s", order.id, exc)
                failed.append(order.id)

        return cancelled


class OANDABroker(BaseBroker):
    """
    OANDA v20 API Implementation - PRODUCTION VERSION

    Features:
    - Connection pooling with aiohttp
    - Request timeouts on all operations
    - Rate limiting (max 10 concurrent requests)
    - Automatic retry with exponential backoff
    - Position caching with TTL
    """

    def __init__(
        self,
        api_key: str,
        account_id: str,
        practice: bool = True,
        timeout: float = 10.0,
        max_retries: int = 3,
    ):
        super().__init__()

        if not AIOHTTP_AVAILABLE:
            raise ImportError("aiohttp required for OANDA broker")

        self.api_key = api_key
        self.account_id = account_id
        self.practice = practice
        self.timeout = timeout
        self.max_retries = max_retries

        self.base_url = "https://api-fxpractice.oanda.com" if practice else "https://api-fxtrade.oanda.com"

        # Rate limiting
        self._rate_limiter = asyncio.Semaphore(10)
        self._request_count: int = 0
        self._last_request_time: float = 0.0

        # Caching
        self._positions_cache: dict[str, Position] = {}
        self._cache_ttl: float = 5.0  # 5 seconds
        self._last_cache_update: float = 0.0

        self._session = None

    async def connect(self) -> None:
        """Connect to OANDA API with retry"""
        for attempt in range(self.max_retries):
            try:
                self._session = aiohttp.ClientSession(
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                        "Accept-Datetime-Format": "RFC3339",
                    },
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                )

                # Verify connection
                async with (
                    self._rate_limiter,
                    self._session.get(
                        f"{self.base_url}/v3/accounts/{self.account_id}",
                    ) as resp,
                ):
                    if resp.status == 200:
                        data = await resp.json()
                        account = data.get("account", {})

                        logger.info(
                            "OANDA Connected | Balance: $%s | Currency: %s | Practice: %s",
                            f"{float(account.get('balance', 0)):,.2f}",
                            account.get("currency", "USD"),
                            self.practice,
                        )

                        self.connected = True
                        return
                    error_data = await resp.text()
                    raise ConnectionError(
                        f"OANDA error {resp.status}: {error_data}",
                    )

            except Exception as e:
                logger.error("Connection attempt %s failed: %s", attempt + 1, e)

                if self._session:
                    await self._session.close()
                    self._session = None

                if attempt < self.max_retries - 1:
                    wait_time = 2**attempt  # Exponential backoff
                    logger.info("Retrying in %ss...", wait_time)

                    await asyncio.sleep(wait_time)
                else:
                    raise ConnectionError(
                        f"Failed to connect after {self.max_retries} attempts",
                    ) from None

    async def disconnect(self) -> bool:
        """Disconnect and cleanup"""
        if self._session:
            await self._session.close()
            self._session = None

        async with self._connection_lock:
            self.connected = False

        logger.info("OANDA disconnected")
        return True

    async def _make_request(self, method: str, endpoint: str, **kwargs: Any) -> dict[str, Any]:
        """Make API request with rate limiting and error handling"""
        if self._session is None:
            raise ConnectionError("Not connected — call connect() first")
        url = f"{self.base_url}/v3{endpoint}"

        async with self._rate_limiter:
            for attempt in range(self.max_retries):
                try:
                    async with self._session.request(method, url, **kwargs) as resp:
                        self._request_count += 1
                        self._last_request_time = time.time()

                        if resp.status == 200 or resp.status == 201:
                            return dict(await resp.json())
                        if resp.status == 429:  # Rate limited
                            retry_after = int(resp.headers.get("Retry-After", 1))
                            logger.warning("Rate limited, waiting %ss", retry_after)

                            await asyncio.sleep(retry_after)
                            continue
                        error_text = await resp.text()
                        raise ValueError(
                            f"OANDA API error {resp.status}: {error_text}",
                        )

                except TimeoutError:
                    logger.error("Request timeout (attempt %s)", attempt + 1)

                    if attempt < self.max_retries - 1:
                        await asyncio.sleep(1)
                    else:
                        raise
                except Exception as e:
                    logger.error("Request error: %s", e)

                    if attempt < self.max_retries - 1:
                        await asyncio.sleep(1)
                    else:
                        raise

        raise ConnectionError("Max retries exceeded")

    async def get_account_info(self) -> dict[str, Any]:
        """Get account information"""
        data = await self._make_request("GET", f"/accounts/{self.account_id}")

        account = data.get("account", {})
        return {
            "balance": float(account.get("balance", 0)),
            "equity": float(account.get("NAV", 0)),
            "margin_used": float(account.get("marginUsed", 0)),
            "free_margin": float(account.get("marginAvailable", 0)),
            "unrealized_pnl": float(account.get("unrealizedPL", 0)),
            "realized_pnl": float(account.get("realizedPL", 0)),
            "open_positions": len(account.get("positions", [])),
            "currency": account.get("currency", "USD"),
        }

    async def place_market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        **kwargs: Any,
    ) -> Order:
        """Place an OANDA market order, optionally attaching bracket levels."""
        # Convert symbol to OANDA format
        instrument = symbol.replace("/", "_")

        # OANDA uses units (positive for buy, negative for sell). The side is read
        # through the one side vocabulary: `side == "buy"` sent an OrderSide enum,
        # or "BUY", as a SELL. Units round toward zero and a size that truncates to
        # zero is refused (brokers.oanda._units, ca7769831) -- int() sent "0".
        from brokers.oanda import _units
        from core.side import UnknownSideError, normalise_side

        try:
            canonical = normalise_side(side)
        except UnknownSideError as exc:
            raise ValueError(f"OANDA order refused: {exc}") from exc
        units = _units(canonical, quantity)

        order_payload: dict[str, Any] = {
            "type": "MARKET",
            "instrument": instrument,
            "units": str(units),
        }
        if stop_loss is not None:
            order_payload["stopLossOnFill"] = {"price": str(stop_loss)}
        if take_profit is not None:
            order_payload["takeProfitOnFill"] = {"price": str(take_profit)}
        body = {"order": order_payload}

        data = await self._make_request(
            "POST",
            f"/accounts/{self.account_id}/orders",
            json=body,
        )

        # Parse response
        order_fill = data.get("orderFillTransaction", {})

        if not order_fill:
            raise ValueError("No fill transaction in response")

        return Order(
            id=order_fill.get("id", ""),
            symbol=symbol,
            side=OrderSide.BUY if canonical == "BUY" else OrderSide.SELL,
            type=OrderType.MARKET,
            quantity=quantity,
            price=float(order_fill.get("price", 0)),
            status=OrderStatus.FILLED,
            filled_quantity=quantity,
            average_fill_price=float(order_fill.get("price", 0)),
            filled_at=time.time(),
            commission=float(order_fill.get("commission", 0)),
        )

    async def get_positions(self) -> list[Position]:
        """Get open positions with caching"""
        # Check cache
        if time.time() - self._last_cache_update < self._cache_ttl:
            return list(self._positions_cache.values())

        data = await self._make_request("GET", f"/accounts/{self.account_id}/positions")

        positions = []
        self._positions_cache = {}

        for pos_data in data.get("positions", []):
            instrument = pos_data.get("instrument", "").replace("_", "/")

            # Parse long and short sides
            for side_key, side_enum in [
                ("long", OrderSide.BUY),
                ("short", OrderSide.SELL),
            ]:
                side_data = pos_data.get(side_key, {})
                units = float(side_data.get("units", 0))

                if units != 0:
                    pos = Position(
                        id=f"{instrument}_{side_key}",
                        symbol=instrument,
                        side=side_enum,
                        quantity=abs(units),
                        entry_price=float(side_data.get("averagePrice", 0)),
                        current_price=float(side_data.get("markPrice", 0)),
                        unrealized_pnl=float(side_data.get("unrealizedPL", 0)),
                        realized_pnl=float(side_data.get("realizedPL", 0)),
                    )
                    positions.append(pos)
                    self._positions_cache[pos.id] = pos

        self._last_cache_update = time.time()
        return positions

    async def close_position(self, position_id: str) -> bool:
        """Close position"""
        # Parse position ID
        parts = position_id.rsplit("_", 1)
        if len(parts) != 2:
            logger.error("Invalid position ID format: %s", position_id)

            return False

        instrument, side = parts
        instrument = instrument.replace("/", "_")

        body = {
            "longUnits": "ALL" if side == "long" else "NONE",
            "shortUnits": "ALL" if side == "short" else "NONE",
        }

        try:
            await self._make_request(
                "PUT",
                f"/accounts/{self.account_id}/positions/{instrument}/close",
                json=body,
            )

            # Invalidate cache
            self._last_cache_update = 0

            logger.info("Position closed: %s", position_id)

            return True

        except Exception as e:
            logger.error("Failed to close position %s: %s", position_id, e)

            return False

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel pending order"""
        try:
            await self._make_request(
                "PUT",
                f"/accounts/{self.account_id}/orders/{order_id}/cancel",
            )
            logger.info("Order cancelled: %s", order_id)

            return True
        except Exception as e:
            logger.error("Failed to cancel order %s: %s", order_id, e)

            return False

    async def get_pending_orders(self) -> list[Order]:
        """Get pending orders"""
        data = await self._make_request(
            "GET",
            f"/accounts/{self.account_id}/pendingOrders",
        )

        orders = [
            Order(
                id=order_data.get("id", ""),
                symbol=order_data.get("instrument", "").replace("_", "/"),
                side=OrderSide((order_data.get("units", 0) > 0 and "buy") or "sell"),
                type=OrderType(order_data.get("type", "MARKET").lower()),
                quantity=abs(float(order_data.get("units", 0))),
                price=float(order_data.get("price", 0)) if order_data.get("price") else None,
                status=OrderStatus.PENDING,
            )
            for order_data in data.get("orders", [])
        ]

        return orders


def create_broker(broker_type: str, config: dict[str, Any]) -> BaseBroker | BrokerConnector:
    """Factory function to create appropriate broker"""
    broker_type = broker_type.lower()

    if broker_type == "paper":
        return PaperTradingBroker(
            initial_balance=config.get("initial_balance", 100000.0),
            commission_per_lot=config.get("commission_per_lot", 3.5),
            slippage_model=config.get("slippage_model", "gaussian"),
        )
    if broker_type == "oanda":
        if not AIOHTTP_AVAILABLE:
            raise ImportError(
                "aiohttp required for OANDA broker. Install: pip install aiohttp",
            )
        return OANDABroker(
            api_key=config["api_key"],
            account_id=config["account_id"],
            practice=config.get("practice", True),
            timeout=config.get("timeout", 10.0),
            max_retries=config.get("max_retries", 3),
        )
    if broker_type == "ccxt":
        from brokers.ccxt_connector import CCXTConnector

        connector: BrokerConnector = CCXTConnector(config)
        return connector
    raise ValueError(
        f"Unknown broker type: {broker_type}. Supported: paper, oanda, ccxt",
    )


# The one paper-trading engine. A failed import is a startup error, not a
# silent substitution of a second engine (MASTER_OUTSTANDING §A6, decided
# 2026-10-24: delete the fallback and fail loudly).
from brokers.paper_trading import PaperTradingBroker


from brokers.factory import BrokerFactory  # noqa: F401

try:
    from brokers.base import AccountInfo, BrokerConnector  # noqa: F401
except Exception as _exc:
    logger.debug("BrokerConnector base unavailable: %s", _exc)

# ── YAML-config-based broker implementations ──────────────────────────────────
# These complement the existing connector classes and are used by the new
# yaml-driven BrokerFactory (config/brokers.yaml).
try:
    from brokers.mt5_broker import MT5Broker  # noqa: F401
except Exception as _exc:
    logger.debug("MT5Broker unavailable: %s", _exc)

try:
    from brokers.oanda_broker import OandaBroker as OandaBrokerYaml  # noqa: F401
except Exception as _exc:
    logger.debug("OandaBroker (yaml) unavailable: %s", _exc)

try:
    from brokers.ibkr_broker import IBKRBroker  # noqa: F401
except Exception as _exc:
    logger.debug("IBKRBroker unavailable: %s", _exc)

# ── Additional broker connectors ──────────────────────────────────────────────
try:
    from brokers.oanda_stream import OandaStreamClient, OANDAStream  # noqa: F401
except Exception as _exc:
    logger.debug("OandaStreamClient unavailable: %s", _exc)

try:
    from brokers.alpaca import AlpacaBroker, AlpacaConnector  # noqa: F401
except Exception as _exc:
    logger.debug("AlpacaBroker unavailable: %s", _exc)

try:
    from brokers.binance import BinanceBroker, BinanceConnector  # noqa: F401
except Exception as _exc:
    logger.debug("BinanceBroker unavailable: %s", _exc)

try:
    from brokers.bybit_connector import BybitConnector, ByBitConnector  # noqa: F401
except Exception as _exc:
    logger.debug("BybitConnector unavailable: %s", _exc)

try:
    from brokers.ccxt_connector import CCXTConnector  # noqa: F401
except Exception as _exc:
    logger.debug("CCXTConnector unavailable: %s", _exc)

try:
    from brokers.ibkr_connector import IBKRConnector  # noqa: F401
except Exception as _exc:
    logger.debug("IBKRConnector unavailable: %s", _exc)

try:
    from brokers.ibkr_fix_bridge import IBKRFIXBridge  # noqa: F401
except Exception as _exc:
    logger.debug("IBKRFIXBridge unavailable: %s", _exc)

try:
    from brokers.ohlcv_store import OHLCVStore  # noqa: F401
except Exception as _exc:
    logger.debug("OHLCVStore unavailable: %s", _exc)

try:
    from brokers.smart_router import SmartOrderRouter  # noqa: F401
except Exception as _exc:
    logger.debug("SmartOrderRouter unavailable: %s", _exc)

try:
    from brokers.advanced_orders import AdvancedOrderManager  # noqa: F401
except Exception as _exc:
    logger.debug("AdvancedOrderManager unavailable: %s", _exc)

try:
    from brokers.manager import BrokerManager  # noqa: F401
except Exception as _exc:
    logger.debug("BrokerManager unavailable: %s", _exc)

try:
    from brokers.oanda import OandaBroker  # noqa: F401
except Exception as _exc:
    logger.debug("OandaBroker unavailable: %s", _exc)

try:
    from brokers.ibkr import IBKRBroker as IBKRBrokerLegacy  # noqa: F401
except Exception as _exc:
    logger.debug("IBKRBrokerLegacy unavailable: %s", _exc)

try:
    from brokers.mt5 import MT5Broker as MT5BrokerConnector  # noqa: F401
except Exception as _exc:
    logger.debug("MT5BrokerConnector unavailable: %s", _exc)

__version__ = "1.0.0"
