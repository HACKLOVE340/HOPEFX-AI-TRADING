# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Binance Broker Connector

Implements real crypto trading with Binance REST API and WebSocket.
"""

import contextlib
import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

import requests

from .base import (
    AccountInfo,
    BrokerUnavailableError,
    BrokerConnector,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
)

logger = logging.getLogger(__name__)

# (connect, read) timeout in seconds applied to EVERY Binance HTTP call. Without
# this a hung socket on an order POST could block indefinitely — unacceptable on
# a trading path. Override via BINANCE_HTTP_TIMEOUT="connect,read".
import os as _os


def _load_timeout() -> tuple[float, float]:
    raw = _os.getenv("BINANCE_HTTP_TIMEOUT", "5,20")
    try:
        c, r = raw.split(",")
        return (float(c), float(r))
    except Exception:
        return (5.0, 20.0)


_REQUEST_TIMEOUT = _load_timeout()
# recvWindow bounds how long a signed request is valid server-side; protects
# against clock skew causing -1021 timestamp rejections on order placement.
_RECV_WINDOW_MS = int(_os.getenv("BINANCE_RECV_WINDOW_MS", "5000"))


def _session_with_timeout(timeout: tuple[float, float]) -> Any:
    """Create a requests.Session whose every request carries a default timeout.

    Wraps the instance ``request`` method so all get/post/delete calls inherit
    the timeout in one place (Session.get/post/delete all route through
    ``request``), instead of relying on each call site to pass it. Uses
    ``requests.Session()`` directly so it stays patchable in tests.
    """
    sess = requests.Session()
    _orig_request = sess.request

    def _timed(*args: Any, **kwargs: Any) -> Any:
        kwargs.setdefault("timeout", timeout)
        return _orig_request(*args, **kwargs)

    with contextlib.suppress(Exception):  # mock objects may forbid attr assignment
        sess.request = _timed  # type: ignore[method-assign]
    return sess


class BinanceConnector(BrokerConnector):
    """
    Binance broker connector for cryptocurrency trading.

    Requires:
        - API key
        - API secret
        - Testnet/Live environment selection

    Features:
        - Spot trading (BTC, ETH, altcoins)
        - Market/Limit/Stop orders
        - Real-time price feeds
        - WebSocket streaming
        - Account balances
    """

    # Binance API endpoints
    LIVE_URL = "https://api.binance.com"
    TESTNET_URL = "https://testnet.binance.vision"

    def __init__(self, config: dict[str, Any]):
        """
        Initialize Binance connector.

        Args:
            config: Configuration dictionary with:
                - api_key: Binance API key
                - api_secret: Binance API secret
                - testnet: True for testnet, False for live (default: True)
        """
        super().__init__(config)

        self.api_key = config.get("api_key")
        self.api_secret = config.get("api_secret")
        self.testnet = config.get("testnet", True)

        # Set API URL based on environment
        self.base_url = self.TESTNET_URL if self.testnet else self.LIVE_URL

        self.connected = False
        self.session: requests.Session | None = None

        if not self.api_key or not self.api_secret:
            raise ValueError("Binance requires 'api_key' and 'api_secret' in config")

    def connect(self) -> bool:  # type: ignore[override]
        """
        Connect to Binance API.

        Returns:
            bool: True if connection successful
        """
        try:
            self.session = _session_with_timeout(_REQUEST_TIMEOUT)
            self.session.headers.update({"X-MBX-APIKEY": self.api_key})  # type: ignore[dict-item]

            # Test connection
            response = self.session.get(f"{self.base_url}/api/v3/ping")
            response.raise_for_status()

            # Test API key permissions (signed request)
            params = self._sign({})
            response = self.session.get(
                f"{self.base_url}/api/v3/account",
                params=params,
            )
            response.raise_for_status()

            self.connected = True
            env = "testnet" if self.testnet else "live"
            logger.info("Connected to Binance (%s)", env)

            return True

        except Exception as e:
            logger.error("Failed to connect to Binance: %s", e)

            self.connected = False
            return False

    def disconnect(self) -> bool:  # type: ignore[override]
        """
        Disconnect from Binance API.

        Returns:
            bool: True if disconnection successful
        """
        try:
            if self.session:
                self.session.close()
            self.connected = False
            logger.info("Disconnected from Binance")
            return True
        except Exception as e:
            logger.error("Error disconnecting from Binance: %s", e)

            return False

    def place_order(  # type: ignore[override]  # pylint: disable=arguments-differ
        self,
        symbol: str,
        side: OrderSide,
        quantity: float = 0.0,
        order_type: OrderType = OrderType.MARKET,
        price: float | None = None,
        stop_price: float | None = None,
        client_order_id: str | None = None,
    ) -> Order | None:
        """
        Place an order with Binance.

        Args:
            symbol: Trading pair (e.g., "BTCUSDT")
            side: BUY or SELL
            quantity: Quantity to trade
            order_type: MARKET, LIMIT, STOP, STOP_LIMIT
            price: Limit price (for LIMIT orders)
            stop_price: Stop price (for STOP orders)

        Returns:
            Order object if successful, None otherwise
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return None

        try:
            # Format symbol (remove /)
            binance_symbol = symbol.replace("/", "").upper()

            # Build order parameters (timestamp + recvWindow + signature added by _sign)
            params = {
                "symbol": binance_symbol,
                "side": side.value,
                "type": self._convert_order_type(order_type),
                "quantity": self._format_quantity(binance_symbol, quantity),
            }

            # Idempotency: a caller-supplied client_order_id is sent as
            # newClientOrderId so a retried submission is deduplicated by Binance
            # (the same id maps to the existing order, never a second fill)
            # instead of creating a brand-new order on every retry.
            if client_order_id:
                params["newClientOrderId"] = str(client_order_id)[:36]

            # Add price for limit orders
            if order_type == OrderType.LIMIT and price:
                params["timeInForce"] = "GTC"  # Good Till Cancel
                params["price"] = str(price)

            # Add stop price for stop orders
            if order_type in [OrderType.STOP, OrderType.STOP_LIMIT] and stop_price:
                params["stopPrice"] = str(stop_price)
                if order_type == OrderType.STOP_LIMIT and price:
                    params["price"] = str(price)
                    params["timeInForce"] = "GTC"

            # Sign request (adds timestamp + recvWindow + signature)
            params = self._sign(params)
        except Exception as e:
            # Nothing was sent: a definitive refusal.
            logger.error("Binance order not sent (%s): %s", type(e).__name__, e)
            return None

        from brokers.base import OrderOutcomeUnknownError

        # WP-D: from the POST on, a failure we cannot classify is an UNKNOWN
        # outcome (the order may exist), never None (a refusal).
        try:
            response = self.session.post(f"{self.base_url}/api/v3/order", params=params)  # type: ignore[union-attr]
        except Exception as e:
            logger.error("Binance order POST failed after send (%s) -- outcome UNKNOWN", type(e).__name__)
            raise OrderOutcomeUnknownError(
                f"binance POST failed: {type(e).__name__}; client id {client_order_id}"
            ) from e

        status_code = getattr(response, "status_code", 200)
        try:
            result = response.json()
        except Exception:  # nosec B110 - an unreadable body is judged by its status below
            result = {}

        if status_code >= 500:
            # Binance: 5xx means the execution status is unknown.
            raise OrderOutcomeUnknownError(f"binance HTTP {status_code}; client id {client_order_id}")
        if status_code >= 400:
            code = result.get("code") if isinstance(result, dict) else None
            if code == -2010 and client_order_id:
                # -2010 is NEW_ORDER_REJECTED; one cause is a duplicate
                # newClientOrderId (the order already exists). Ask Binance.
                return self._order_by_client_id(binance_symbol, symbol, side, order_type, str(client_order_id)[:36])
            logger.warning("Binance refused order: HTTP %s %s", status_code, result)
            return None

        try:
            order = self._order_from_result(result, symbol, side, order_type)
        except Exception as e:
            raise OrderOutcomeUnknownError(
                f"binance accepted the request but the answer is unreadable ({type(e).__name__}); "
                f"client id {client_order_id}"
            ) from e
        logger.info("Order placed: %s - %s %s %s", order.id, side.value, quantity, symbol)
        return order

    def _order_from_result(self, result: dict, symbol: str, side: OrderSide, order_type: OrderType) -> Order:
        return Order(
            id=str(result["orderId"]),
            symbol=symbol,
            side=side,
            type=order_type,
            quantity=float(result["origQty"]),
            price=float(result.get("price", 0)) if result.get("price") else None,
            status=self._parse_order_status(result["status"]),
            filled_quantity=float(result.get("executedQty", 0)),
            average_price=(
                float(result["cummulativeQuoteQty"]) / float(result["executedQty"])
                if float(result.get("executedQty") or 0) > 0
                else (float(result.get("price", 0)) if result.get("price") else None)
            ),
            timestamp=datetime.fromtimestamp(result["transactTime"] / 1000, tz=UTC)
            if result.get("transactTime")
            else datetime.now(UTC),
            metadata=result,
        )

    def _order_by_client_id(
        self, binance_symbol: str, symbol: str, side: OrderSide, order_type: OrderType, client_order_id: str
    ) -> Order | None:
        """Look an order up by origClientOrderId after a -2010 (WP-D).

        Found -> that order (never a second submission). -2013 "does not exist"
        -> None (the -2010 was a real refusal). Anything else -> unknown.
        """
        from brokers.base import OrderOutcomeUnknownError

        try:
            params = self._sign({"symbol": binance_symbol, "origClientOrderId": client_order_id})
            response = self.session.get(f"{self.base_url}/api/v3/order", params=params)  # type: ignore[union-attr]
            body = response.json()
        except Exception as e:
            raise OrderOutcomeUnknownError(f"binance lookup of {client_order_id} failed: {type(e).__name__}") from e
        status_code = getattr(response, "status_code", 200)
        if status_code >= 400:
            if isinstance(body, dict) and body.get("code") == -2013:
                logger.warning("Binance -2010 for %s and no such order: refused", client_order_id)
                return None
            raise OrderOutcomeUnknownError(f"binance lookup of {client_order_id}: HTTP {status_code}")
        try:
            order = self._order_from_result(body, symbol, side, order_type)
        except Exception as e:
            raise OrderOutcomeUnknownError(f"binance lookup of {client_order_id} unreadable") from e
        logger.warning(
            "Binance duplicate clientOrderId=%s -- returning the existing order %s", client_order_id, order.id
        )
        return order

    def cancel_order(self, order_id: str, symbol: str | None = None) -> bool:  # type: ignore[override]
        """
        Cancel an open order.

        Args:
            order_id: Order ID to cancel
            symbol: Trading pair (required for Binance)

        Returns:
            bool: True if cancellation successful
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return False

        if not symbol:
            logger.error("Symbol is required to cancel order on Binance")
            return False

        try:
            binance_symbol = symbol.replace("/", "").upper()
            params = self._sign(
                {
                    "symbol": binance_symbol,
                    "orderId": order_id,
                }
            )

            response = self.session.delete(  # type: ignore[union-attr]
                f"{self.base_url}/api/v3/order",
                params=params,
            )
            response.raise_for_status()

            logger.info("Order cancelled: %s", order_id)

            return True

        except Exception as e:
            logger.error("Failed to cancel order %s: %s", order_id, e)

            return False

    def get_order(self, order_id: str, symbol: str | None = None) -> Order | None:  # type: ignore[override]
        """
        Get order details.

        Args:
            order_id: Order ID
            symbol: Trading pair (required for Binance)

        Returns:
            Order object if found, None otherwise
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return None

        if not symbol:
            logger.error("Symbol is required to get order on Binance")
            return None

        try:
            binance_symbol = symbol.replace("/", "").upper()
            params = self._sign(
                {
                    "symbol": binance_symbol,
                    "orderId": order_id,
                }
            )

            response = self.session.get(f"{self.base_url}/api/v3/order", params=params)  # type: ignore[union-attr]
            response.raise_for_status()

            result = response.json()

            # Parse order data
            side = OrderSide.BUY if result["side"] == "BUY" else OrderSide.SELL

            order = Order(
                id=str(result["orderId"]),
                symbol=symbol,
                side=side,
                type=self._parse_order_type(result["type"]),
                quantity=float(result["origQty"]),
                price=float(result.get("price", 0)) if result.get("price") else None,
                status=self._parse_order_status(result["status"]),
                filled_quantity=float(result.get("executedQty", 0)),
                average_price=(
                    float(result["cummulativeQuoteQty"]) / float(result["executedQty"])
                    if float(result.get("executedQty") or 0) > 0
                    else (float(result.get("price", 0)) if result.get("price") else None)
                ),
                timestamp=datetime.fromtimestamp(result["time"] / 1000, tz=UTC),
                metadata=result,
            )

            return order

        except Exception as e:
            logger.error("Failed to get order %s: %s", order_id, e)

            return None

    def get_positions(self) -> list[Position]:  # type: ignore[override]
        """
        Get all open positions (non-zero balances).

        Note: Binance Spot doesn't have traditional positions,
        this returns non-zero balances as "positions"

        Returns:
            List of Position objects
        """
        # "Could not read" is not "flat" (Lane 1 item 8): raise, never [].
        if not self.connected:
            raise BrokerUnavailableError("Binance get_positions: broker is not connected")

        try:
            params = self._sign({})

            response = self.session.get(  # type: ignore[union-attr]
                f"{self.base_url}/api/v3/account",
                params=params,
            )
            response.raise_for_status()

            account_data = response.json()
            positions = []

            # Fetch current prices in bulk for all held assets
            try:
                price_resp = self.session.get(f"{self.base_url}/api/v3/ticker/price")  # type: ignore[union-attr]
                price_map: dict[str, float] = {}
                if price_resp.ok:
                    for item in price_resp.json():
                        price_map[item["symbol"]] = float(item["price"])
            except Exception:  # pylint: disable=broad-exception-caught
                price_map = {}

            # Convert non-zero balances to positions
            for balance in account_data["balances"]:
                free = float(balance["free"])
                locked = float(balance["locked"])
                total = free + locked

                if total > 0:
                    asset = balance["asset"]
                    # Look up price in USDT pair (e.g. BTC → BTCUSDT)
                    current_price = price_map.get(f"{asset}USDT", 0.0)
                    # Treat as a LONG position
                    position = Position(
                        symbol=asset,
                        side="LONG",
                        quantity=total,
                        entry_price=current_price,  # Spot has no tracked entry; use current as proxy
                        current_price=current_price,
                        unrealized_pnl=0.0,  # No entry price → P&L unknown for spot
                        realized_pnl=0.0,
                        timestamp=datetime.now(UTC),
                    )
                    positions.append(position)

            return positions

        except Exception as e:
            logger.error("Failed to get positions: %s", e)
            raise BrokerUnavailableError(f"Binance get_positions failed: {type(e).__name__}") from e

    def close_position(self, symbol: str, quantity: float | None = None) -> bool:  # type: ignore[override]
        """
        Close a position by selling the asset.

        Args:
            symbol: Asset symbol (e.g., "BTC")
            quantity: Quantity to sell (None = sell all)

        Returns:
            bool: True if position closed successfully
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return False

        try:
            # Get current balance
            params = self._sign({})

            response = self.session.get(  # type: ignore[union-attr]
                f"{self.base_url}/api/v3/account",
                params=params,
            )
            response.raise_for_status()

            account_data = response.json()

            # Find balance for symbol
            balance = 0.0
            for bal in account_data["balances"]:
                if bal["asset"] == symbol.replace("/", "").upper():
                    balance = float(bal["free"])
                    break

            if balance <= 0:
                logger.warning("No balance to close for %s", symbol)

                return False

            # Sell quantity (or all)
            sell_qty = quantity or balance

            # Create trading pair (assume USDT for now)
            trading_pair = f"{symbol}USDT"

            # Place market sell order
            order = self.place_order(
                symbol=trading_pair,
                side=OrderSide.SELL,
                quantity=sell_qty,
                order_type=OrderType.MARKET,
            )

            if order:
                logger.info("Position closed: %s", symbol)

                return True

            return False

        except Exception as e:
            logger.error("Failed to close position %s: %s", symbol, e)

            return False

    def get_account_info(self) -> AccountInfo | None:  # type: ignore[override]
        """
        Get account information.

        Returns:
            AccountInfo object if successful, None otherwise
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return None

        try:
            params = self._sign({})

            response = self.session.get(  # type: ignore[union-attr]
                f"{self.base_url}/api/v3/account",
                params=params,
            )
            response.raise_for_status()

            account_data = response.json()

            # Fetch current prices to convert non-USDT holdings to USDT value
            try:
                price_resp = self.session.get(f"{self.base_url}/api/v3/ticker/price")  # type: ignore[union-attr]
                price_map: dict[str, float] = {}
                if price_resp.ok:
                    for item in price_resp.json():
                        price_map[item["symbol"]] = float(item["price"])
            except Exception:  # pylint: disable=broad-exception-caught
                price_map = {}

            # Calculate total balance as USDT-equivalent across all assets
            total_balance = 0.0
            positions_count = 0

            for balance in account_data["balances"]:
                free = float(balance["free"])
                locked = float(balance["locked"])
                total = free + locked

                if total > 0:
                    positions_count += 1
                    asset = balance["asset"]
                    if asset == "USDT":
                        total_balance += total
                    else:
                        # Convert to USDT via USDT pair price
                        usdt_price = price_map.get(f"{asset}USDT", 0.0)
                        total_balance += total * usdt_price

            info = AccountInfo(
                balance=total_balance,
                equity=total_balance,  # Same as balance for spot
                margin_used=0.0,  # Not applicable for spot
                margin_available=total_balance,
                positions_count=positions_count,
                timestamp=datetime.now(UTC),
            )

            return info

        except Exception as e:
            logger.error("Failed to get account info: %s", e)

            return None

    def get_market_data(  # type: ignore[override]
        self,
        symbol: str,
        timeframe: str = "1m",
        limit: int = 100,
    ) -> list[dict[str, Any]] | None:
        """
        Get historical market data (klines/candlesticks).

        Args:
            symbol: Trading pair (e.g., "BTCUSDT")
            timeframe: Kline interval (1m, 5m, 1h, 1d, etc.)
            limit: Number of klines (max 1000)

        Returns:
            List of candle dictionaries
        """
        if not self.connected:
            logger.error("Not connected to Binance")
            return None

        try:
            binance_symbol = symbol.replace("/", "").upper()

            params = {
                "symbol": binance_symbol,
                "interval": timeframe,
                "limit": min(limit, 1000),
            }

            response = self.session.get(f"{self.base_url}/api/v3/klines", params=params)  # type: ignore[union-attr, arg-type]
            response.raise_for_status()

            candles = []
            for kline in response.json():
                candles.append(
                    {
                        "timestamp": datetime.fromtimestamp(kline[0] / 1000, tz=UTC),
                        "open": float(kline[1]),
                        "high": float(kline[2]),
                        "low": float(kline[3]),
                        "close": float(kline[4]),
                        "volume": float(kline[5]),
                    },
                )

            return candles

        except Exception as e:
            logger.error("Failed to get market data for %s: %s", symbol, e)

            return None

    def _sign(self, params: dict) -> dict:
        """Add timestamp + recvWindow + HMAC signature to a signed request.

        Centralises signed-request preparation so every authenticated call gets
        a fresh timestamp and a recvWindow (clock-skew protection). The
        signature must be computed last, over all other params.
        """
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = _RECV_WINDOW_MS
        params["signature"] = self._generate_signature(params)
        return params

    def _generate_signature(self, params: dict) -> str:
        """Generate HMAC SHA256 signature for Binance API"""
        query_string = "&".join([f"{k}={v}" for k, v in params.items()])
        signature = hmac.new(
            self.api_secret.encode("utf-8"),  # type: ignore[union-attr]
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return signature

    def _convert_order_type(self, order_type: OrderType) -> str:
        """Convert OrderType to Binance format"""
        mapping = {
            OrderType.MARKET: "MARKET",
            OrderType.LIMIT: "LIMIT",
            OrderType.STOP: "STOP_LOSS",
            OrderType.STOP_LIMIT: "STOP_LOSS_LIMIT",
        }
        return mapping.get(order_type, "MARKET")

    def _parse_order_type(self, binance_type: str) -> OrderType:
        """Parse Binance order type to OrderType"""
        mapping = {
            "MARKET": OrderType.MARKET,
            "LIMIT": OrderType.LIMIT,
            "STOP_LOSS": OrderType.STOP,
            "STOP_LOSS_LIMIT": OrderType.STOP_LIMIT,
            "TAKE_PROFIT": OrderType.LIMIT,
            "TAKE_PROFIT_LIMIT": OrderType.LIMIT,
        }
        return mapping.get(binance_type, OrderType.MARKET)

    def _parse_order_status(self, binance_status: str) -> OrderStatus:
        """Parse Binance order status to OrderStatus"""
        mapping = {
            "NEW": OrderStatus.OPEN,
            "PARTIALLY_FILLED": OrderStatus.OPEN,
            "FILLED": OrderStatus.FILLED,
            "CANCELED": OrderStatus.CANCELLED,
            "PENDING_CANCEL": OrderStatus.PENDING,
            "REJECTED": OrderStatus.REJECTED,
            "EXPIRED": OrderStatus.CANCELLED,
        }
        return mapping.get(binance_status, OrderStatus.PENDING)

    def _format_quantity(self, symbol: str, quantity: float) -> str:
        """Format quantity to eight decimal places, rounded TOWARD ZERO.

        Not the symbol's LOT_SIZE ``stepSize`` — that needs exchange info this
        adapter does not fetch, so a size off the step is still rejected by the
        venue. What this guarantees is that formatting never sends MORE than
        asked: ``f"{q:.8f}"`` rounded half-even, so 0.999999999 went out as 1.
        A quantity that is zero at this precision, or not finite, is refused.
        """
        from decimal import ROUND_DOWN, Decimal, InvalidOperation

        try:
            requested = Decimal(str(quantity))
        except InvalidOperation as exc:
            raise ValueError(f"Quantity {quantity!r} is not a number") from exc
        if not requested.is_finite() or requested <= 0:
            raise ValueError(f"Quantity {quantity!r} must be a finite positive number")
        truncated = requested.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        if truncated <= 0:
            raise ValueError(f"Quantity {quantity!r} is zero at eight decimal places; refusing to send it")
        return f"{truncated:f}".rstrip("0").rstrip(".")


# Alias for consistent naming across the codebase
BinanceBroker = BinanceConnector
