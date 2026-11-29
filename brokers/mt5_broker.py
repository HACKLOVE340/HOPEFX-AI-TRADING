# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
MT5Broker — yaml-config-driven MetaTrader 5 broker implementation.

Accepts the same ``login / password / server`` credential shape used in
``config/brokers.yaml`` and wraps the synchronous MetaTrader5 SDK in an
async-friendly interface by running blocking calls in the default executor.

This class is intentionally separate from the existing ``brokers/mt5.py``
(MT5Connector) so that the new yaml-based factory can use it without
touching the legacy connector registry.

Usage
-----
    broker = MT5Broker(config)          # config dict from brokers.yaml
    await broker.connect()
    info = await broker.get_account_info()
    result = await broker.place_order({...})
    await broker.disconnect()
"""

import asyncio
import logging
import os
from typing import Any

from brokers.base import (
    BrokerConnector,
    BrokerUnavailableError,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    AccountInfo,
)

logger = logging.getLogger(__name__)

try:
    import MetaTrader5 as _mt5  # type: ignore[import-not-found,import-untyped,unused-ignore]

    _MT5_AVAILABLE = True
except ImportError:
    _mt5 = None
    _MT5_AVAILABLE = False
    # Optional, Windows-only broker — expected to be absent on Linux/macOS.
    # Debug, not warning, so it doesn't drown real signal; connect() errors loud.
    logger.debug("MetaTrader5 SDK not installed — MT5Broker unavailable (optional, Windows-only).")


def _resolve_env(value: object) -> str:
    """Expand ``${ENV_VAR:default}`` placeholders."""
    if not isinstance(value, str):
        return str(value) if value is not None else ""
    if value.startswith("${") and value.endswith("}"):
        inner = value[2:-1]
        var, _, default = inner.partition(":")
        return os.environ.get(var, default)
    return value


# MT5 order type constants (mirrored here so callers don't need to import MT5).
ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
ORDER_TYPE_BUY_LIMIT = 2
ORDER_TYPE_SELL_LIMIT = 3
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5

# MT5 trade action constants.
TRADE_ACTION_DEAL = 1  # Market order
TRADE_ACTION_PENDING = 5  # Pending order
TRADE_ACTION_SLTP = 6  # Modify SL/TP
TRADE_ACTION_MODIFY = 7  # Modify pending order
TRADE_ACTION_REMOVE = 8  # Delete pending order
TRADE_ACTION_CLOSE_BY = 10  # Close by opposite position


_TRADE_RETCODE_PLACED = 10008
_TRADE_RETCODE_DONE = 10009
_TRADE_RETCODE_DONE_PARTIAL = 10010
#: Retcodes after which the venue certainly holds nothing for this request.
_DEFINITE_REJECTIONS = frozenset(
    {10004, 10006, 10007, 10013, 10014, 10015, 10016, 10017, 10018, 10019, 10022, 10026, 10027, 10030}
)


def _refused(reason: str) -> dict[str, Any]:
    """A refusal before anything was sent: definitive, safe to report as rejected."""
    logger.error("MT5 order refused before send: %s", reason)
    return {"success": False, "status": "rejected", "order": 0, "reason": reason, "comment": reason}


def _resolve_side(params: dict[str, Any]) -> str:
    """Return "buy"/"sell", or a refusal reason. Every side field present must agree."""
    from core.side import UnknownSideError, normalise_side

    seen: set[str] = set()
    for key in ("direction", "side", "action"):
        if key not in params or params[key] is None:
            continue
        try:
            seen.add(normalise_side(params[key]))
        except UnknownSideError:
            return f"unrecognised {key}={params[key]!r}"
    if not seen:
        return "no side (direction/side/action) given"
    if len(seen) > 1:
        return f"conflicting side fields: {sorted(seen)}"
    return "buy" if seen.pop() == "BUY" else "sell"


def _resolve_volume(params: dict[str, Any]) -> float | str:
    """Return a positive finite volume, or a refusal reason. Never a default."""
    import math

    values: list[float] = []
    for key in ("quantity", "volume", "lots"):
        if key not in params or params[key] is None:
            continue
        raw = params[key]
        if isinstance(raw, bool):
            return f"{key} must be a number, got {raw!r}"
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return f"{key} must be a number, got {raw!r}"
        if not math.isfinite(value) or value <= 0:
            return f"{key} must be positive and finite, got {raw!r}"
        values.append(value)
    if not values:
        return "no size (quantity/volume/lots) given"
    if any(abs(v - values[0]) > 1e-12 for v in values):
        return f"conflicting size fields: {values}"
    return values[0]


def _volume_violation(volume: float, sym_info: Any) -> str | None:
    """None if *volume* is within the symbol's min/max and on its step; else why not."""
    from decimal import Decimal

    vmin = getattr(sym_info, "volume_min", None)
    vmax = getattr(sym_info, "volume_max", None)
    step = getattr(sym_info, "volume_step", None)
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (vmin, vmax, step)):
        return "symbol volume limits unavailable; refusing rather than guessing"
    if volume < vmin - 1e-12 or volume > vmax + 1e-12:
        return f"volume {volume} outside symbol limits [{vmin}, {vmax}]"
    # Decimal on the repr, so 0.3 / 0.1 is exactly 3 and not 2.9999999999999996.
    ratio = (Decimal(repr(float(volume))) - Decimal(repr(float(vmin)))) / Decimal(repr(float(step)))
    if ratio != ratio.to_integral_value():
        return f"volume {volume} is not a multiple of step {step} from {vmin}"
    return None


def _interpret_send_result(
    result: Any, symbol: str, action_str: str, volume: float, *, pending: bool = False
) -> dict[str, Any]:
    """Map an order_send answer to filled / partial / pending / rejected / unknown.

    A fill is reported only with the venue's own positive volume and price.
    """
    import math

    retcode = getattr(result, "retcode", None)
    ticket = getattr(result, "order", 0) or 0
    comment = getattr(result, "comment", "")
    filled = getattr(result, "volume", None)
    price = getattr(result, "price", None)
    base = {"order": ticket, "retcode": retcode, "comment": comment}

    def _good(x: Any) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0

    if pending and retcode in (_TRADE_RETCODE_DONE, _TRADE_RETCODE_PLACED):
        # A limit/stop accepted by the venue is a working order, not a fill.
        if not ticket:
            return {**base, "success": False, "status": "unknown", "reason": "placed_without_ticket"}
        return {**base, "success": True, "status": "pending", "order_id": str(ticket), "quantity": 0.0}
    if retcode in (_TRADE_RETCODE_DONE, _TRADE_RETCODE_DONE_PARTIAL):
        if not (_good(filled) and _good(price) and ticket):
            logger.error("MT5 retcode=%s without fill evidence for %s -- outcome UNKNOWN", retcode, symbol)
            return {**base, "success": False, "status": "unknown", "reason": "incomplete_fill_evidence"}
        partial = retcode == _TRADE_RETCODE_DONE_PARTIAL or float(filled) < volume - 1e-12
        logger.info(
            "MT5 order %s | ticket=%s | %s %s %.2f of %.2f @ %.5f",
            "PARTIAL" if partial else "filled",
            ticket,
            symbol,
            action_str,
            float(filled),
            volume,
            float(price),
        )
        return {
            **base,
            "success": True,
            "status": "partial" if partial else "filled",
            "order_id": str(ticket),
            "quantity": float(filled),
            "requested_quantity": volume,
            "fill_price": float(price),
        }
    if retcode == _TRADE_RETCODE_PLACED:
        return {**base, "success": True, "status": "pending", "order_id": str(ticket)}
    if retcode in _DEFINITE_REJECTIONS:
        logger.warning("MT5 order_send rejected | retcode=%s | comment=%s", retcode, comment)
        return {**base, "success": False, "status": "rejected", "reason": f"retcode={retcode}"}
    logger.error("MT5 order_send retcode=%s (%s) for %s -- outcome UNKNOWN", retcode, comment, symbol)
    return {**base, "success": False, "status": "unknown", "reason": f"ambiguous_retcode={retcode}"}


class MT5Broker(BrokerConnector):
    """
    Async MT5 broker backed by ``config/brokers.yaml`` credentials.

    Parameters
    ----------
    config:
        Dict with keys ``login``, ``password``, ``server``.
        Optional keys: ``terminal_path`` (str), ``timeout_ms`` (int).
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._config = config
        self._login: int | None = None
        self._server: str | None = None

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        """
        Initialise the MT5 terminal and authenticate.

        Returns True on success, False on any failure.
        """
        if not _MT5_AVAILABLE:
            logger.error("MT5Broker.connect: MetaTrader5 SDK not installed")
            return False
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_connect)

    async def disconnect(self) -> bool:
        """Shut down the MT5 terminal connection."""
        if self.connected and _MT5_AVAILABLE:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _mt5.shutdown)
            self.connected = False
            logger.info("MT5Broker disconnected (login=%s)", self._login)
        return True

    # ── Account ───────────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo:
        """Return account details as AccountInfo (conforms to BrokerConnector interface)."""
        if not self._assert_connected("get_account_info"):
            return AccountInfo(balance=0.0, equity=0.0, margin_used=0.0, margin_available=0.0, positions_count=0)
        loop = asyncio.get_running_loop()
        raw = await loop.run_in_executor(None, self._sync_account_info)
        if raw is None:
            return AccountInfo(balance=0.0, equity=0.0, margin_used=0.0, margin_available=0.0, positions_count=0)
        return AccountInfo(
            balance=float(raw.get("balance", 0.0)),
            equity=float(raw.get("equity", 0.0)),
            margin_used=float(raw.get("margin", 0.0)),
            margin_available=float(raw.get("free_margin", 0.0)),
            positions_count=0,
        )

    async def get_account_info_raw(self) -> dict[str, Any] | None:
        """Return raw MT5 account details as a plain dict, or None if not connected."""
        if not self._assert_connected("get_account_info_raw"):
            return None
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_account_info)

    async def get_positions(self) -> list[Position]:
        """Return all open positions as Position objects (conforms to BrokerConnector interface)."""
        if not self._assert_connected("get_positions"):
            raise BrokerUnavailableError("MT5Broker.get_positions: broker is not connected")
        loop = asyncio.get_running_loop()
        raw_positions = await loop.run_in_executor(None, self._sync_positions)
        positions: list[Position] = []
        for p in raw_positions:
            side = "LONG" if p.get("type") == "buy" else "SHORT"
            qty = float(p.get("volume", 0.0))
            entry = float(p.get("open_price", 0.0))
            current = float(p.get("current_price", entry))
            pnl = float(p.get("profit", 0.0))
            positions.append(
                Position(
                    symbol=str(p.get("symbol", "")),
                    side=side,
                    quantity=qty,
                    entry_price=entry,
                    current_price=current,
                    unrealized_pnl=pnl,
                    id=str(p.get("ticket", "")),
                )
            )
        return positions

    async def get_positions_raw(self) -> list[dict[str, Any]]:
        """Return all open positions as raw MT5 dicts."""
        if not self._assert_connected("get_positions_raw"):
            raise BrokerUnavailableError("MT5Broker.get_positions_raw: broker is not connected")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_positions)

    async def get_orders(self) -> list[dict[str, Any]]:
        """Return all pending orders as a list of dicts."""
        if not self._assert_connected("get_orders"):
            return []
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_orders)

    # ── Order execution ───────────────────────────────────────────────────────

    async def place_order(  # type: ignore[override]
        self,
        symbol_or_params: "str | dict[str, Any]",
        side: "OrderSide | None" = None,
        order_type: "OrderType | None" = None,
        quantity: float = 0.0,
        price: float | None = None,
        stop_price: float | None = None,
        **kwargs: Any,
    ) -> "Order | dict[str, Any]":
        """
        Place an order via MT5.

        Accepts two calling conventions:
        1. Standard BrokerConnector interface:
               place_order(symbol, side, order_type, quantity, price, stop_price)
           Returns a ``brokers.base.Order``.
        2. Raw dict interface (legacy / MT5-specific):
               place_order({"symbol": ..., "action": ..., "volume": ...})
           Returns the raw MT5 result dict (same as place_order_raw).
        """
        # ── Dict / raw interface ──────────────────────────────────────────────
        if isinstance(symbol_or_params, dict):
            return await self.place_order_raw(symbol_or_params)

        # ── Standard BrokerConnector interface ────────────────────────────────
        symbol: str = symbol_or_params
        if not self._assert_connected("place_order"):
            raise RuntimeError("MT5Broker.place_order: not connected")

        action = "buy" if side == OrderSide.BUY else "sell"
        order_type_str = {
            OrderType.MARKET: "market",
            OrderType.LIMIT: "limit",
            OrderType.STOP: "stop",
            OrderType.STOP_LIMIT: "stop",
        }.get(order_type, "market")  # type: ignore[arg-type]

        order_params: dict[str, Any] = {
            "symbol": symbol,
            "action": action,
            "volume": quantity,
            "order_type": order_type_str,
            "price": price or 0.0,
            "sl": kwargs.get("sl", 0.0),
            "tp": kwargs.get("tp", 0.0),
            "comment": kwargs.get("comment", "HOPEFX"),
            "magic": kwargs.get("magic", 0),
        }
        if stop_price is not None:
            order_params["price"] = stop_price

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, self._sync_place_order, order_params)

        # MT5-001: report what the venue says filled, at the venue's price.
        outcome = result.get("status")
        filled = float(result.get("quantity") or 0.0) if outcome in ("filled", "partial") else 0.0
        avg = result.get("fill_price") if outcome in ("filled", "partial") else None
        if outcome == "filled":
            status = OrderStatus.FILLED
        elif outcome == "partial":
            status = OrderStatus.PARTIAL
        elif outcome == "rejected":
            status = OrderStatus.REJECTED
        elif outcome == "pending":
            status = OrderStatus.PENDING
        else:
            # Unknown outcome: never FILLED, never REJECTED (a rejection
            # permits a resend). PENDING is the "not yet known" state.
            status = OrderStatus.PENDING
        import uuid as _uuid

        order = Order(
            id=str(result.get("order") or _uuid.uuid4()),
            symbol=symbol,
            side=side,  # type: ignore[arg-type]
            type=order_type,  # type: ignore[arg-type]
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            status=status,
            filled_quantity=filled,
            average_price=avg,
        )
        if outcome not in ("filled", "partial", "rejected", "pending"):
            logger.error("MT5Broker.place_order: outcome UNKNOWN for %s (%s)", symbol, result.get("comment"))
        return order

    async def place_order_raw(self, order_params: dict[str, Any]) -> dict[str, Any]:
        """
        Send a raw MT5 trade request dict and return the MT5 result dict.

        Use this for MT5-specific parameters (sl, tp, magic, comment) that
        are not part of the standard BrokerConnector interface.

        Parameters
        ----------
        order_params:
            Dict with at minimum:
                symbol   (str)   — e.g. "XAUUSD"
                action   (str)   — "buy" | "sell"
                volume   (float) — lot size
            Optional:
                order_type (str) — "market" (default) | "limit" | "stop"
                price      (float) — required for limit/stop orders
                sl         (float) — stop-loss price
                tp         (float) — take-profit price
                comment    (str)  — order comment (max 31 chars)
                magic      (int)  — EA magic number

        Returns
        -------
        Dict with keys: ``success`` (bool), ``order`` (int ticket), ``comment`` (str).
        """
        if not self._assert_connected("place_order_raw"):
            return {"success": False, "status": "rejected", "order": 0, "comment": "Not connected"}
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_place_order, order_params)

    async def modify_position(self, ticket: int, sl: float = 0.0, tp: float = 0.0) -> dict[str, Any]:
        """Modify the SL/TP of an open position."""
        if not self._assert_connected("modify_position"):
            return {"success": False, "comment": "Not connected"}
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_modify_position, ticket, sl, tp)

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order by ticket ID (conforms to BrokerConnector interface)."""
        if not self._assert_connected("cancel_order"):
            return False
        try:
            ticket = int(order_id)
        except (ValueError, TypeError):
            logger.error("MT5Broker.cancel_order: invalid order_id '%s'", order_id)
            return False
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, self._sync_cancel_order, ticket)
        return bool(result.get("success", False))

    async def cancel_order_raw(self, ticket: int) -> dict[str, Any]:
        """Delete a pending order by MT5 ticket number, returning the raw MT5 result."""
        if not self._assert_connected("cancel_order_raw"):
            return {"success": False, "comment": "Not connected"}
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_cancel_order, ticket)

    async def cancel_all_orders(self) -> list[str]:
        """
        Close all open positions and cancel all pending orders.

        Called by the kill switch on activation. Iterates all open
        positions and pending orders, closing/cancelling each one.
        Returns list of successfully closed/cancelled ticket IDs.
        """
        cancelled: list[str] = []
        if not self._assert_connected("cancel_all_orders"):
            return cancelled

        # 1. Close all open positions (use raw dicts to access MT5 ticket IDs)
        try:
            positions = await self.get_positions_raw()
            for pos in positions:
                ticket = pos.get("ticket")
                if ticket is None:
                    continue
                try:
                    result = await self.close_position_by_ticket(ticket)
                    if result.get("success"):
                        cancelled.append(str(ticket))
                        logger.warning("MT5Broker.cancel_all_orders: closed position ticket=%s", ticket)
                    else:
                        logger.error(
                            "MT5Broker.cancel_all_orders: close ticket=%s failed: %s",
                            ticket,
                            result.get("comment"),
                        )
                except Exception as exc:
                    logger.error("MT5Broker.cancel_all_orders: close ticket=%s raised: %s", ticket, exc)
        except Exception as exc:
            logger.error("MT5Broker.cancel_all_orders: get_positions_raw failed: %s", exc)

        # 2. Cancel all pending orders (use raw dicts to access MT5 ticket IDs)
        try:
            orders = await self.get_orders()
            for order in orders:
                ticket = order.get("ticket")
                if ticket is None:
                    continue
                try:
                    result = await self.cancel_order_raw(ticket)
                    if result.get("success"):
                        cancelled.append(str(ticket))
                        logger.warning("MT5Broker.cancel_all_orders: cancelled order ticket=%s", ticket)
                    else:
                        logger.error(
                            "MT5Broker.cancel_all_orders: cancel ticket=%s failed: %s",
                            ticket,
                            result.get("comment"),
                        )
                except Exception as exc:
                    logger.error("MT5Broker.cancel_all_orders: cancel ticket=%s raised: %s", ticket, exc)
        except Exception as exc:
            logger.error("MT5Broker.cancel_all_orders: get_orders failed: %s", exc)

        logger.warning("MT5Broker.cancel_all_orders: complete (cancelled=%d)", len(cancelled))
        return cancelled

    # ── Market data ───────────────────────────────────────────────────────────

    async def get_tick(self, symbol: str) -> dict[str, Any] | None:
        """Return the latest bid/ask tick for *symbol*."""
        if not self._assert_connected("get_tick"):
            return None
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_get_tick, symbol)

    # ── Synchronous helpers (run in executor) ─────────────────────────────────

    def _sync_connect(self) -> bool:
        login_raw = _resolve_env(self._config.get("login", ""))
        password = _resolve_env(self._config.get("password", ""))
        server = _resolve_env(self._config.get("server", ""))
        terminal_path = _resolve_env(self._config.get("terminal_path", ""))
        timeout_ms = int(self._config.get("timeout_ms", 60000))

        if not login_raw or login_raw in ("your_prop_password", "12345678"):
            logger.warning(
                "MT5Broker: login appears to be a placeholder ('%s'). "
                "Set PROP_MT5_LOGIN env var or update config/brokers.yaml.",
                login_raw,
            )

        try:
            login_int = int(login_raw)
        except ValueError:
            logger.error("MT5Broker: login must be numeric, got: '%s'", login_raw)
            return False

        init_kwargs: dict[str, Any] = {"timeout": timeout_ms}
        if terminal_path:
            init_kwargs["path"] = terminal_path

        if not _mt5.initialize(**init_kwargs):
            logger.error("MT5 initialize() failed: %s", _mt5.last_error())
            return False

        success = _mt5.login(login=login_int, password=password, server=server)
        if not success:
            logger.error(
                "MT5 login failed (login=%s, server=%s): %s",
                login_int,
                server,
                _mt5.last_error(),
            )
            _mt5.shutdown()
            return False

        self.connected = True
        self._login = login_int
        self._server = server
        info = _mt5.account_info()
        logger.info(
            "MT5Broker connected | login=%s | server=%s | balance=%.2f %s",
            login_int,
            server,
            info.balance if info else 0.0,
            info.currency if info else "?",
        )
        return True

    def _sync_account_info(self) -> dict[str, Any] | None:
        info = _mt5.account_info()
        if info is None:
            return None
        return {
            "login": info.login,
            "server": info.server,
            "balance": info.balance,
            "equity": info.equity,
            "margin": info.margin,
            "free_margin": info.margin_free,
            "margin_level": info.margin_level,
            "currency": info.currency,
            "leverage": info.leverage,
            "profit": info.profit,
        }

    def _sync_positions(self) -> list[dict[str, Any]]:
        positions = _mt5.positions_get()
        if positions is None:
            return []
        return [
            {
                "ticket": p.ticket,
                "symbol": p.symbol,
                "type": "buy" if p.type == 0 else "sell",
                "volume": p.volume,
                "open_price": p.price_open,
                "current_price": p.price_current,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "comment": p.comment,
                "magic": p.magic,
                "time": p.time,
            }
            for p in positions
        ]

    def _sync_orders(self) -> list[dict[str, Any]]:
        orders = _mt5.orders_get()
        if orders is None:
            return []
        return [
            {
                "ticket": o.ticket,
                "symbol": o.symbol,
                "type": o.type,
                "volume": o.volume_current,
                "price": o.price_open,
                "sl": o.sl,
                "tp": o.tp,
                "comment": o.comment,
                "magic": o.magic,
                "time_setup": o.time_setup,
            }
            for o in orders
        ]

    def _sync_place_order(self, params: dict[str, Any]) -> dict[str, Any]:
        symbol: str = params.get("symbol", "XAUUSD")
        # UNIT-002: side and size are never defaulted. SmartRouter sends
        # `direction`/`quantity`; legacy callers send `action`/`volume`. A
        # missing, unrecognised or conflicting value refuses before order_send.
        side_or_reason = _resolve_side(params)
        if side_or_reason not in ("buy", "sell"):
            return _refused(side_or_reason)
        action_str: str = side_or_reason
        volume_or_reason = _resolve_volume(params)
        if isinstance(volume_or_reason, str):
            return _refused(volume_or_reason)
        volume: float = volume_or_reason
        order_type_str: str = params.get("order_type", "market").lower()
        price: float = float(params.get("price", 0.0))
        sl: float = float(params.get("sl", 0.0))
        tp: float = float(params.get("tp", 0.0))
        comment: str = str(params.get("comment", "HOPEFX"))[:31]
        magic: int = int(params.get("magic", 0))

        # Resolve order type
        if order_type_str == "market":
            trade_action = TRADE_ACTION_DEAL
            tick = _mt5.symbol_info_tick(symbol)
            if tick is None:
                return {
                    "success": False,
                    "order": 0,
                    "comment": f"No tick for {symbol}",
                }
            price = tick.ask if action_str == "buy" else tick.bid
            mt5_order_type = ORDER_TYPE_BUY if action_str == "buy" else ORDER_TYPE_SELL
        elif order_type_str == "limit":
            trade_action = TRADE_ACTION_PENDING
            mt5_order_type = ORDER_TYPE_BUY_LIMIT if action_str == "buy" else ORDER_TYPE_SELL_LIMIT
        elif order_type_str == "stop":
            trade_action = TRADE_ACTION_PENDING
            mt5_order_type = ORDER_TYPE_BUY_STOP if action_str == "buy" else ORDER_TYPE_SELL_STOP
        else:
            return {
                "success": False,
                "order": 0,
                "comment": f"Unknown order_type: {order_type_str}",
            }

        sym_info = _mt5.symbol_info(symbol)
        if sym_info is None:
            return _refused(f"Symbol {symbol} not found")
        # UNIT-004: the venue's own limits; never rounded up to fit.
        volume_error = _volume_violation(volume, sym_info)
        if volume_error is not None:
            return _refused(volume_error)

        request = {
            "action": trade_action,
            "symbol": symbol,
            "volume": volume,
            "type": mt5_order_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": magic,
            "comment": comment,
            "type_time": _mt5.ORDER_TIME_GTC if _MT5_AVAILABLE else 0,
            "type_filling": _mt5.ORDER_FILLING_IOC if _MT5_AVAILABLE else 0,
        }

        result = _mt5.order_send(request)
        if result is None:
            # MT5-001: no answer after the request left is not a rejection --
            # the venue may hold the order. Outcome unknown; do not resend.
            logger.error("MT5 order_send returned None for %s %s %.2f -- outcome UNKNOWN", symbol, action_str, volume)
            return {
                "success": False,
                "status": "unknown",
                "order": 0,
                "comment": f"order_send returned None: {_mt5.last_error()}",
            }
        return _interpret_send_result(result, symbol, action_str, volume, pending=trade_action == TRADE_ACTION_PENDING)

    def _sync_close_position(self, ticket: int, volume: float | None) -> dict[str, Any]:
        positions = _mt5.positions_get(ticket=ticket)
        if not positions:
            return {"success": False, "comment": f"Position {ticket} not found"}
        pos = positions[0]
        close_volume = volume if volume is not None else pos.volume
        close_type = ORDER_TYPE_SELL if pos.type == 0 else ORDER_TYPE_BUY
        tick = _mt5.symbol_info_tick(pos.symbol)
        if tick is None:
            return {"success": False, "comment": f"No tick for {pos.symbol}"}
        close_price = tick.bid if pos.type == 0 else tick.ask

        request = {
            "action": TRADE_ACTION_DEAL,
            "symbol": pos.symbol,
            "volume": close_volume,
            "type": close_type,
            "position": ticket,
            "price": close_price,
            "deviation": 20,
            "magic": pos.magic,
            "comment": "HOPEFX close",
            "type_time": _mt5.ORDER_TIME_GTC if _MT5_AVAILABLE else 0,
            "type_filling": _mt5.ORDER_FILLING_IOC if _MT5_AVAILABLE else 0,
        }
        result = _mt5.order_send(request)
        if result is None:
            return {"success": False, "comment": str(_mt5.last_error())}
        success = result.retcode == _mt5.TRADE_RETCODE_DONE
        logger.info("MT5 close position | ticket=%s | success=%s", ticket, success)
        return {
            "success": success,
            "retcode": result.retcode,
            "comment": result.comment,
        }

    def _sync_modify_position(self, ticket: int, sl: float, tp: float) -> dict[str, Any]:
        request = {
            "action": TRADE_ACTION_SLTP,
            "position": ticket,
            "sl": sl,
            "tp": tp,
        }
        result = _mt5.order_send(request)
        if result is None:
            return {"success": False, "comment": str(_mt5.last_error())}
        success = result.retcode == _mt5.TRADE_RETCODE_DONE
        return {
            "success": success,
            "retcode": result.retcode,
            "comment": result.comment,
        }

    def _sync_cancel_order(self, ticket: int) -> dict[str, Any]:
        request = {"action": TRADE_ACTION_REMOVE, "order": ticket}
        result = _mt5.order_send(request)
        if result is None:
            return {"success": False, "comment": str(_mt5.last_error())}
        success = result.retcode == _mt5.TRADE_RETCODE_DONE
        return {
            "success": success,
            "retcode": result.retcode,
            "comment": result.comment,
        }

    def _sync_get_tick(self, symbol: str) -> dict[str, Any] | None:
        tick = _mt5.symbol_info_tick(symbol)
        if tick is None:
            return None
        return {
            "symbol": symbol,
            "bid": tick.bid,
            "ask": tick.ask,
            "mid": (tick.bid + tick.ask) / 2.0,
            "time": tick.time,
        }

    # ── BrokerConnector ABC implementations ───────────────────────────────────

    async def get_order(self, order_id: str) -> Order | None:
        """Fetch a single pending order by ticket ID."""
        if not self._assert_connected("get_order"):
            return None
        loop = asyncio.get_running_loop()
        orders = await loop.run_in_executor(None, self._sync_orders)
        ticket = int(order_id) if order_id.isdigit() else None
        for o in orders:
            if o.get("ticket") == ticket:
                return Order(
                    id=str(o["ticket"]),
                    symbol=o.get("symbol", ""),
                    side=OrderSide.BUY if o.get("type", 0) in (0, 2, 4) else OrderSide.SELL,
                    type=OrderType.MARKET,
                    quantity=float(o.get("volume", 0)),
                    status=OrderStatus.PENDING,
                )
        return None

    async def close_position(self, symbol: str) -> bool:
        """Close all open positions for *symbol* by ticket."""
        if not self._assert_connected("close_position"):
            return False
        loop = asyncio.get_running_loop()
        positions = await loop.run_in_executor(None, self._sync_positions)
        success = True
        for pos in positions:
            if pos.get("symbol", "").upper() == symbol.upper():
                result = await self.close_position_by_ticket(pos["ticket"])
                if not result.get("success"):
                    success = False
        return success

    async def close_position_by_ticket(self, ticket: int, volume: float | None = None) -> dict[str, Any]:
        """Close a position by MT5 ticket number (internal helper)."""
        if not self._assert_connected("close_position_by_ticket"):
            return {"success": False, "comment": "Not connected"}
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_close_position, ticket, volume)

    async def get_market_data(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return OHLCV bars from MT5 copy_rates_from_pos."""
        if not self._assert_connected("get_market_data") or not _MT5_AVAILABLE:
            return []
        _tf_map = {
            "1m": 1,
            "5m": 5,
            "15m": 15,
            "30m": 30,
            "1h": 16385,
            "4h": 16388,
            "1d": 16408,
        }
        tf_const = _tf_map.get(timeframe, 16385)  # default H1
        loop = asyncio.get_running_loop()

        def _fetch() -> list[dict[str, Any]]:
            rates = _mt5.copy_rates_from_pos(symbol, tf_const, 0, limit)
            if rates is None:
                return []
            return [
                {
                    "timestamp": int(r["time"]),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": int(r["tick_volume"]),
                }
                for r in rates
            ]

        return await loop.run_in_executor(None, _fetch)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _assert_connected(self, method: str) -> bool:
        if not self.connected:
            logger.error("MT5Broker.%s called before connect()", method)
            return False
        return True

    def status(self) -> dict[str, Any]:
        """Return a health snapshot for monitoring."""
        return {
            "broker": "mt5",
            "connected": self.connected,
            "login": self._login,
            "server": self._server,
            "sdk_available": _MT5_AVAILABLE,
        }
