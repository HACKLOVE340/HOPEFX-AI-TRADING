# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# execution/oms.py
"""
HOPEFX Order Management System
Institutional-grade OMS with order lifecycle management
"""

import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from decimal import Decimal
from enum import Enum, auto
from typing import Any

logger = logging.getLogger(__name__)


class OrderStatus(Enum):
    CREATED = auto()
    VALIDATING = auto()
    RISK_APPROVED = auto()
    READY = auto()
    PENDING_NEW = auto()
    NEW = auto()
    SUBMITTING = auto()
    SUBMITTED = auto()
    SUBMISSION_UNKNOWN = auto()
    PARTIALLY_FILLED = auto()
    FILLED = auto()
    PENDING_CANCEL = auto()
    CANCEL_PENDING = auto()
    CANCELLED = auto()
    RECONCILIATION_REQUIRED = auto()
    REJECTED = auto()
    EXPIRED = auto()


class TimeInForce(Enum):
    GTC = "GTC"  # Good Till Cancelled
    IOC = "IOC"  # Immediate Or Cancel
    FOK = "FOK"  # Fill Or Kill
    GTD = "GTD"  # Good Till Date
    DAY = "DAY"  # Day Order


@dataclass
class Order:
    """Complete order representation"""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    client_order_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    symbol: str = "XAUUSD"
    side: str = "BUY"  # BUY or SELL
    order_type: str = "LIMIT"  # MARKET, LIMIT, STOP, STOP_LIMIT
    quantity: Decimal = Decimal(0)
    price: Decimal | None = None
    stop_price: Decimal | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    status: OrderStatus = OrderStatus.CREATED
    filled_quantity: Decimal = Decimal(0)
    avg_fill_price: Decimal | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    parent_order_id: str | None = None  # For OCO, bracket orders
    child_orders: list[str] = field(default_factory=list)
    strategy_id: str = "unknown"
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Provenance / authorization (constitutional: No Unauthorized Trade,
    # No Hidden Decision). An order must carry proof it passed the risk gate
    # (risk_approval_token) and a link to the decision that produced it.
    risk_approval_token: str = ""
    decision_id: str = ""
    lineage_id: str = ""

    @property
    def remaining_quantity(self) -> Decimal:
        return self.quantity - self.filled_quantity

    @property
    def is_active(self) -> bool:
        return self.status in [
            OrderStatus.PENDING_NEW,
            OrderStatus.NEW,
            OrderStatus.PARTIALLY_FILLED,
            OrderStatus.PENDING_CANCEL,
        ]

    def can_fill(self, fill_qty: Decimal, fill_price: Decimal) -> bool:
        """Validate fill against order constraints"""
        if self.status not in [OrderStatus.NEW, OrderStatus.PARTIALLY_FILLED]:
            return False

        if fill_qty > self.remaining_quantity:
            return False

        # Price checks for limit orders
        if self.order_type == "LIMIT" and self.price is not None:
            if self.side == "BUY" and fill_price > self.price:
                return False
            if self.side == "SELL" and fill_price < self.price:
                return False

        return True


class OrderLifecycleManager:
    """
    Manages complete order lifecycle with state machine.
    Ensures valid state transitions and audit logging.
    """

    VALID_TRANSITIONS = {
        OrderStatus.CREATED: {
            OrderStatus.VALIDATING,
            OrderStatus.RISK_APPROVED,
            OrderStatus.READY,
            OrderStatus.PENDING_NEW,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
        },
        OrderStatus.VALIDATING: {
            OrderStatus.RISK_APPROVED,
            OrderStatus.REJECTED,
        },
        OrderStatus.RISK_APPROVED: {
            OrderStatus.READY,
            OrderStatus.REJECTED,
        },
        OrderStatus.READY: {
            OrderStatus.SUBMITTING,
            OrderStatus.PENDING_NEW,
            OrderStatus.CANCELLED,
        },
        OrderStatus.PENDING_NEW: {
            OrderStatus.NEW,
            OrderStatus.SUBMITTED,
            OrderStatus.SUBMISSION_UNKNOWN,
            OrderStatus.REJECTED,
            OrderStatus.CANCELLED,
        },
        OrderStatus.SUBMITTING: {
            OrderStatus.SUBMITTED,
            OrderStatus.SUBMISSION_UNKNOWN,
            OrderStatus.PENDING_NEW,
            OrderStatus.CANCELLED,
        },
        OrderStatus.SUBMITTED: {
            OrderStatus.NEW,
            OrderStatus.PARTIALLY_FILLED,
            OrderStatus.FILLED,
            OrderStatus.PENDING_CANCEL,
            OrderStatus.CANCEL_PENDING,
            OrderStatus.RECONCILIATION_REQUIRED,
            OrderStatus.EXPIRED,
        },
        OrderStatus.SUBMISSION_UNKNOWN: {
            OrderStatus.SUBMITTED,
            OrderStatus.RECONCILIATION_REQUIRED,
            OrderStatus.CANCELLED,
        },
        OrderStatus.RECONCILIATION_REQUIRED: {
            OrderStatus.SUBMITTED,
            OrderStatus.NEW,
            OrderStatus.PARTIALLY_FILLED,
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
        },
        OrderStatus.NEW: {
            OrderStatus.PARTIALLY_FILLED,
            OrderStatus.FILLED,
            OrderStatus.PENDING_CANCEL,
            OrderStatus.CANCEL_PENDING,
            OrderStatus.RECONCILIATION_REQUIRED,
            OrderStatus.EXPIRED,
        },
        OrderStatus.PARTIALLY_FILLED: {
            OrderStatus.FILLED,
            OrderStatus.PENDING_CANCEL,
            OrderStatus.CANCEL_PENDING,
            OrderStatus.RECONCILIATION_REQUIRED,
        },
        OrderStatus.PENDING_CANCEL: {OrderStatus.CANCELLED, OrderStatus.FILLED, OrderStatus.CANCEL_PENDING},
        OrderStatus.CANCEL_PENDING: {OrderStatus.CANCELLED, OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED},
        OrderStatus.CANCELLED: set(),
        OrderStatus.FILLED: set(),
        OrderStatus.REJECTED: set(),
        OrderStatus.EXPIRED: set(),
    }

    def __init__(self, event_bus: Any = None, broker: Any = None) -> None:
        self.orders: dict[str, Order] = {}
        self.active_orders: set[str] = set()
        self.order_history: list[dict[str, Any]] = []
        self.event_bus = event_bus
        self._broker = broker  # BrokerConnector instance; None = paper/backtest mode
        self._callbacks: dict[OrderStatus, list[Callable[..., Any]]] = {status: [] for status in OrderStatus}
        # Orders on a frozen symbol that asked for the exit exemption. Each must
        # be proven a reduction against the broker's positions before it is sent.
        self._exit_proof_required: dict[str, str] = {}

    def register_callback(self, status: OrderStatus, callback: Callable[..., Any]) -> None:
        """Register callback for status changes"""
        self._callbacks[status].append(callback)

    def create_order(self, **kwargs: Any) -> Order:
        """Create new order"""
        order = Order(**kwargs)
        self.orders[order.id] = order
        self._transition(order, OrderStatus.CREATED)
        return order

    def record_execution_fill(
        self,
        *,
        order_id: str,
        symbol: str,
        side: str,
        quantity: Decimal,
        filled_quantity: Decimal,
        fill_price: Decimal,
        status: str,
        order_type: str = "MARKET",
        price: Decimal | None = None,
        strategy_id: str = "unknown",
        request_id: str = "",
    ) -> Order:
        """Observe a cumulative confirmed fill; never submit or run order callbacks.

        Submission gates belong to the execution that already happened. This
        records its measured result, including overfills, even if trading is now
        halted. Caller supplies cumulative quantity and average price, not a
        delta. Broker/order namespace must be scoped to this OMS instance.
        """
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError("Confirmed execution requires a broker order id")
        if not isinstance(symbol, str) or not symbol.strip() or side not in ("BUY", "SELL"):
            raise ValueError("Confirmed execution requires symbol and canonical side")
        if status not in ("FILLED", "PARTIAL"):
            raise ValueError("Execution observation requires a confirmed fill status")
        if order_type not in ("MARKET", "LIMIT", "STOP"):
            raise ValueError("Unknown executed order type")
        for value in (quantity, filled_quantity, fill_price):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError("Execution measurements must be finite positive Decimals")
        if price is not None and (not isinstance(price, Decimal) or not price.is_finite() or price <= 0):
            raise ValueError("Requested price must be finite and positive")

        order = self.orders.get(order_id)
        if order is not None:
            if (
                not order.metadata.get("recorded_execution")
                or (order.symbol, order.side, order.quantity, order.order_type, order.price)
                != (symbol, side, quantity, order_type, price)
                or order.metadata.get("execution_request_id") != request_id
                or order.strategy_id != strategy_id
            ):
                raise ValueError("Conflicting execution identity requires reconciliation")
            if order.metadata.get("observed_status") == "FILLED" and status != "FILLED":
                raise ValueError("Terminal execution status regressed; reconciliation required")
            if filled_quantity < order.filled_quantity:
                raise ValueError("Execution quantity regressed; reconcile before recording")
            if filled_quantity == order.filled_quantity:
                if fill_price != order.avg_fill_price:
                    raise ValueError("Conflicting fill price requires reconciliation")
                if status == order.metadata.get("observed_status"):
                    return order  # Duplicate cumulative observation has no side effects.
            previous_status = order.status.name
        else:
            order = Order(
                id=order_id,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
                price=price,
                strategy_id=strategy_id,
                metadata={"recorded_execution": True, "execution_request_id": request_id},
            )
            previous_status = None

        order.filled_quantity = filled_quantity
        order.avg_fill_price = fill_price
        order.status = (
            OrderStatus.FILLED if status == "FILLED" or filled_quantity >= quantity else OrderStatus.PARTIALLY_FILLED
        )
        order.updated_at = datetime.now(UTC)
        order.metadata["observed_status"] = status
        if (status == "FILLED" and filled_quantity != quantity) or (
            status == "PARTIAL" and filled_quantity >= quantity
        ):
            order.metadata["reconciliation_required"] = True
            logger.error("Execution status/quantity mismatch for order %s; reconcile", order_id)
        if filled_quantity > quantity:
            order.metadata["overfill_quantity"] = str(filled_quantity - quantity)
            logger.error("Recorded measured overfill for order %s; reconciliation required", order_id)
        self.orders[order_id] = order
        if order.status == OrderStatus.FILLED:
            self.active_orders.discard(order_id)
        else:
            self.active_orders.add(order_id)
        self.order_history.append(
            {
                "timestamp": order.updated_at.isoformat(),
                "order_id": order_id,
                "from_status": previous_status,
                "to_status": order.status.name,
                "context": {
                    "source": "confirmed_execution",
                    "filled_quantity": str(filled_quantity),
                    "average_price": str(fill_price),
                    "request_id": request_id,
                    "observed_status": status,
                },
            }
        )
        return order

    def submit_order(self, order_id: str) -> bool:
        """Submit order to market.

        Kill switch is checked first — before any state mutation — so that
        orders submitted directly to the OMS (bypassing the API route layer)
        are also blocked when trading is halted.  This provides defense-in-depth
        beyond the API-level kill switch check.
        """
        # ── Kill switch: defense-in-depth gate ───────────────────────────────
        # Check unconditionally so direct OMS callers cannot bypass the halt.
        try:
            from kill_switch import KillSwitch as _KillSwitch

            # A fresh instance restores persisted state in __init__ (state file +
            # HOPEFX_KILL_SWITCH env), so it detects activations that were
            # persisted by activate(). Fails closed below if the check raises.
            _ks = _KillSwitch()
            if _ks.is_active():
                logger.critical(
                    "OMS.submit_order BLOCKED by kill switch (order=%s reason=%r)",
                    order_id,
                    _ks.reason,
                )
                return False
        except (ImportError, RuntimeError, AttributeError) as _ks_exc:
            # Kill switch check itself failed — fail closed: block the order.
            logger.critical(
                "OMS.submit_order: kill switch check raised %s — blocking order %s",
                _ks_exc,
                order_id,
            )
            return False
        # ─────────────────────────────────────────────────────────────────────

        order = self.orders.get(order_id)
        if not order:
            return False

        # Durable unknown-price fills freeze new exposure across direct OMS
        # callers too. Paper/backtest OMS instances without a broker do not
        # consult the shared live-account store. A ``reduce_only`` or
        # ``protective_exit`` flag is a request, not proof: on a frozen symbol
        # the order is sent only after _async_submit proves, from the broker's
        # actual positions, that it reduces exposure (PR #442 review).
        exit_barrier: str | None = None
        if self._broker is not None:
            try:
                from execution.unreconciled_fills import ensure_symbol_unblocked

                ensure_symbol_unblocked(order.symbol)
            except Exception as _fill_exc:
                from execution.unreconciled_fills import exit_requested

                if exit_requested(order.metadata) and callable(getattr(self._broker, "get_positions", None)):
                    exit_barrier = str(_fill_exc)
                    logger.warning(
                        "OMS.submit_order: order=%s on a frozen symbol asks for the exit exemption; "
                        "it is sent only if the broker position proves a reduction (%s)",
                        order_id,
                        _fill_exc,
                    )
                else:
                    logger.critical(
                        "OMS.submit_order BLOCKED by unreconciled-fill barrier (order=%s): %s",
                        order_id,
                        _fill_exc,
                    )
                    return False

        # ── Order-authorization gate (feature-flagged, fail-safe) ────────────
        # No order may reach a broker without proof it passed the risk gate
        # (risk_approval_token) and a linked decision id.  MONITOR logs; ENFORCE
        # refuses the order. A check that raises blocks submission in any mode.
        try:
            from invariants.enforcement import enforce_order_authorization

            _auth = enforce_order_authorization(order)
            if not _auth.allowed:
                logger.critical(
                    "OMS.submit_order BLOCKED: order=%s failed authorization (%s)",
                    order_id,
                    _auth.reason,
                )
                return False
        except Exception as _auth_exc:
            logger.error(
                "OMS.submit_order: authorization check raised %s — blocking order %s",
                type(_auth_exc).__name__,
                order_id,
            )
            return False

        # ── Human-approval gate (four-eyes for large notionals; fail-safe) ────
        # Orders at/above RISK_HUMAN_APPROVAL_NOTIONAL_USD must carry a named
        # approver. Disabled by default (threshold 0); MONITOR logs, ENFORCE
        # (kind "human_approval") refuses. A check that raises also refuses.
        try:
            from invariants.enforcement import enforce_human_approval

            _appr = enforce_human_approval(order)
            if not _appr.allowed:
                logger.critical(
                    "OMS.submit_order BLOCKED: order=%s needs human approval (%s)",
                    order_id,
                    _appr.reason,
                )
                return False
        except Exception as _appr_exc:
            logger.error(
                "OMS.submit_order: human-approval check raised %s — blocking order %s",
                type(_appr_exc).__name__,
                order_id,
            )
            return False

        if exit_barrier is not None:
            self._exit_proof_required[order.id] = exit_barrier
        success = self._transition(order, OrderStatus.PENDING_NEW)
        if success:
            # Simulate async submission
            _t = asyncio.create_task(self._async_submit(order))
            _t.add_done_callback(self._log_submit_task_failure)
        else:
            self._exit_proof_required.pop(order.id, None)
        return success

    @staticmethod
    def _log_submit_task_failure(task: "asyncio.Task[None]") -> None:
        """Surface a submission task that failed outside the handled broker path."""
        if task.cancelled():
            logger.warning("OMS submission task cancelled before an outcome was recorded")
            return
        exc = task.exception()
        if exc is not None:
            logger.error("OMS submission task failed: %s", exc, exc_info=exc)

    async def _async_submit(self, order: Order) -> None:
        """Async order submission to broker.

        Delegates to the registered broker connector if available.
        Transitions to NEW on acceptance; REJECTED on broker refusal.
        """
        broker = getattr(self, "_broker", None)
        if broker is None:
            # No broker wired — accept immediately (paper/backtest mode)
            self._transition(order, OrderStatus.NEW)
            self.active_orders.add(order.id)
            return

        barrier = self._exit_proof_required.pop(order.id, None)
        if barrier is not None and not await self._exit_is_proven(broker, order):
            logger.critical(
                "OMS: order %s refused by unreconciled-fill barrier; the broker position does not prove "
                "it reduces exposure (%s)",
                order.id,
                barrier,
            )
            self._transition(
                order,
                OrderStatus.REJECTED,
                reason=f"UNRECONCILED_FILL_BARRIER:exit_exemption_unproven:{barrier}",
            )
            return

        try:
            result = await broker.place_order(
                {
                    "symbol": order.symbol,
                    "side": order.side.value if hasattr(order.side, "value") else str(order.side),
                    # WP-J: also the names OANDABroker/SmartRouter read (None for a
                    # side core.side cannot read -- the broker then refuses).
                    "direction": _direction_of(order.side),
                    "order_id": order.client_order_id,
                    "quantity": float(order.quantity),
                    "order_type": order.order_type.value
                    if hasattr(order.order_type, "value")
                    else str(order.order_type),
                    "price": float(order.price) if order.price else None,
                    "client_order_id": order.client_order_id,
                }
            )
            result = result or {}
            status = str(result.get("status", "")).lower()
            # Statuses that positively confirm the broker accepted the order.
            _accepted = {
                "filled",
                "pending",
                "new",
                "open",
                "accepted",
                "submitted",
                "created",
                "ok",
                "done",
            }
            if status in ("rejected", "error", "failed", "cancelled", "canceled"):
                reason = result.get("reason", "BROKER_REJECTED")
                self._transition(order, OrderStatus.REJECTED, reason=reason)
            elif status in _accepted or result.get("order_id") or result.get("id"):
                self._transition(order, OrderStatus.NEW)
                self.active_orders.add(order.id)
            else:
                # Fail closed: an empty/None result or an unrecognized status with
                # no broker order id is NOT proof of acceptance. Treating it as NEW
                # would create a phantom position the broker never opened.
                self._transition(
                    order,
                    OrderStatus.REJECTED,
                    reason=f"BROKER_UNCONFIRMED:status={status!r}",
                )
        except Exception as exc:
            # Any broker failure, not only the expected transport errors, must
            # reach a terminal state. An order left in PENDING_NEW has no
            # recorded outcome and cannot be reconciled.
            # The exception may have come after the venue accepted the order
            # (OMS-AUD-04): that is not a rejection. SUBMISSION_UNKNOWN keeps it
            # active and reconcilable instead of terminal.
            logger.error("OMS broker submit outcome UNKNOWN for %s: %s", order.id, exc, exc_info=True)
            if self._transition(
                order,
                OrderStatus.SUBMISSION_UNKNOWN,
                reason=f"BROKER_EXCEPTION:{type(exc).__name__}:{exc}",
            ):
                self.active_orders.add(order.id)

    @staticmethod
    async def _exit_is_proven(broker: Any, order: Order) -> bool:
        """True only when the broker's actual positions prove *order* reduces exposure."""
        from execution.broker_call import call_broker
        from execution.unreconciled_fills import reduction_is_proven

        try:
            positions = await call_broker(broker.get_positions)
        except Exception as exc:
            logger.error("OMS: broker positions unreadable for exit proof of %s: %s", order.id, exc)
            return False
        return reduction_is_proven(symbol=order.symbol, side=order.side, quantity=order.quantity, positions=positions)

    def fill_order(self, order_id: str, fill_qty: Decimal, fill_price: Decimal) -> bool:
        """Process order fill"""
        if fill_qty <= 0:
            logger.warning("OMS fill_order: fill_qty=%s <= 0 for order %s — ignoring", fill_qty, order_id)
            return False
        if fill_price <= 0:
            logger.warning("OMS fill_order: fill_price=%s <= 0 for order %s — ignoring", fill_price, order_id)
            return False
        order = self.orders.get(order_id)
        if order is not None and order.metadata.get("recorded_execution"):
            logger.warning("Observed execution %s requires cumulative broker evidence", order_id)
            return False
        if not order or not order.can_fill(fill_qty, fill_price):
            return False

        # Update fill
        prev_filled = order.filled_quantity
        order.filled_quantity += fill_qty

        # Update average price
        if order.avg_fill_price is None:
            order.avg_fill_price = fill_price
        else:
            total_value = (prev_filled * order.avg_fill_price) + (fill_qty * fill_price)
            order.avg_fill_price = total_value / order.filled_quantity

        order.updated_at = datetime.now(UTC)

        # Determine new status
        if order.filled_quantity >= order.quantity:
            new_status = OrderStatus.FILLED
            self.active_orders.discard(order.id)
        else:
            new_status = OrderStatus.PARTIALLY_FILLED

        return self._transition(
            order,
            new_status,
            fill_qty=fill_qty,
            fill_price=fill_price,
        )

    def cancel_order(self, order_id: str) -> bool:
        """Request order cancellation"""
        order = self.orders.get(order_id)
        if not order or not order.is_active or order.metadata.get("recorded_execution"):
            return False  # Observed orders require confirmed canonical cancellation.

        return self._transition(order, OrderStatus.PENDING_CANCEL)

    def expire_orders(self) -> None:
        """Expire GTD and DAY orders"""
        now = datetime.now(UTC)
        for order_id in list(self.active_orders):
            order = self.orders[order_id]
            if order.metadata.get("recorded_execution"):
                continue  # Local time is not evidence of broker expiry.
            if order.expires_at and now > order.expires_at:
                self._transition(order, OrderStatus.EXPIRED)
                self.active_orders.discard(order_id)

    def _transition(self, order: Order, new_status: OrderStatus, **context: Any) -> bool:
        """Execute valid state transition"""
        current = order.status

        if new_status not in self.VALID_TRANSITIONS.get(current, set()):
            logger.warning("Invalid transition: %s -> %s", current.name, new_status.name)
            return False

        # Execute transition
        order.status = new_status
        order.updated_at = datetime.now(UTC)

        # Log
        event = {
            "timestamp": datetime.now(UTC).isoformat(),
            "order_id": order.id,
            "from_status": current.name,
            "to_status": new_status.name,
            "context": context,
        }
        self.order_history.append(event)

        # Emit event
        if self.event_bus:
            from core.task_handles import spawn
            from core.event_bus import DomainEvent

            # `spawn`, not `asyncio.create_task`: `_transition` is a *sync* method and
            # several of its callers are too (the expiry sweep above, `cancel_order`).
            # A bare create_task there raised `RuntimeError: no running event loop` out
            # of the middle of a state transition — measured before this change, the
            # call died with an unawaited coroutine and the order's status was never
            # committed. An event bus is a notification channel; it must not be able to
            # abort the transition it is reporting.
            spawn(
                self.event_bus.publish(
                    DomainEvent.create("ORDER_STATUS_CHANGE", "oms", event),
                ),
                name=f"oms_order_status_{order.id}",
            )

        # Callbacks
        for callback in self._callbacks.get(new_status, []):
            try:
                callback(order, context)
            except (RuntimeError, TypeError) as e:
                logger.error(
                    "OMS callback error for order %s status %s: %s",
                    order.id[:8],
                    new_status.name,
                    e,
                    exc_info=True,
                )

        logger.info("Order %s: %s -> %s", order.id[:8], current.name, new_status.name)
        return True

    def get_order_book(self, symbol: str) -> dict[str, Any]:
        """Get current order book for symbol"""
        buys = []
        sells = []

        for order_id in self.active_orders:
            order = self.orders[order_id]
            if order.symbol != symbol:
                continue

            entry = {
                "id": order.id[:8],
                "price": float(order.price) if order.price else None,
                "quantity": float(order.remaining_quantity),
                "time_in_force": order.time_in_force.value,
            }

            if order.side == "BUY":
                buys.append(entry)
            else:
                sells.append(entry)

        return {
            "symbol": symbol,
            "bids": sorted(buys, key=lambda x: x["price"] or 0, reverse=True),
            "asks": sorted(sells, key=lambda x: x["price"] or float("inf")),
            "timestamp": datetime.now(UTC).isoformat(),
        }


class ComplexOrderManager:
    """
    Handles complex order types: OCO, Bracket, Iceberg, TWAP
    """

    def __init__(self, oms: OrderLifecycleManager):
        self.oms = oms

    def create_oco(self, orders: list[Order]) -> str:
        """
        One-Cancels-Other order.
        When one fills, others are automatically cancelled.
        """
        parent_id = str(uuid.uuid4())

        for order in orders:
            order.parent_order_id = parent_id
            order.tags.append("OCO")
            self.oms.create_order(**order.__dict__)

        # Register callback
        self.oms.register_callback(
            OrderStatus.FILLED,
            lambda o, ctx: self._cancel_siblings(o),
        )

        return parent_id

    def _cancel_siblings(self, filled_order: Order) -> None:
        """Cancel other orders in OCO group"""
        if not filled_order.parent_order_id:
            return

        for order in self.oms.orders.values():
            if (
                order.parent_order_id == filled_order.parent_order_id
                and order.id != filled_order.id
                and order.is_active
            ):
                self.oms.cancel_order(order.id)

    def create_bracket(
        self,
        entry: Order,
        take_profit: Decimal,
        stop_loss: Decimal,
    ) -> str:
        """
        Bracket order: Entry + Take Profit + Stop Loss.
        When entry fills, TP and SL are placed as OCO.
        """
        bracket_id = str(uuid.uuid4())
        entry.parent_order_id = bracket_id
        entry.tags.append("BRACKET_ENTRY")

        # Create entry
        self.oms.create_order(**entry.__dict__)

        # Register callback to place TP/SL on fill
        self.oms.register_callback(
            OrderStatus.FILLED,
            lambda o, ctx: (
                self._place_bracket_exits(o, take_profit, stop_loss, bracket_id) if "BRACKET_ENTRY" in o.tags else None
            ),
        )

        return bracket_id

    def _place_bracket_exits(
        self,
        entry: Order,
        tp: Decimal,
        sl: Decimal,
        bracket_id: str,
    ) -> None:
        """Place take profit and stop loss as OCO"""
        # Create TP order
        tp_side = "SELL" if entry.side == "BUY" else "BUY"
        tp_order = Order(
            symbol=entry.symbol,
            side=tp_side,
            order_type="LIMIT",
            quantity=entry.filled_quantity,
            price=tp,
            parent_order_id=bracket_id,
            tags=["BRACKET_TP"],
        )

        # Create SL order
        sl_order = Order(
            symbol=entry.symbol,
            side=tp_side,
            order_type="STOP",
            quantity=entry.filled_quantity,
            stop_price=sl,
            parent_order_id=bracket_id,
            tags=["BRACKET_SL"],
        )

        # Submit as OCO
        self.create_oco([tp_order, sl_order])

    def create_iceberg(
        self,
        total_quantity: Decimal,
        display_size: Decimal,
        symbol: str,
        side: str,
        price: Decimal,
    ) -> str:
        """
        Iceberg order: Only shows display_size at a time.
        When slice fills, next slice is revealed.
        """
        str(uuid.uuid4())

        # Create parent order (invisible)
        parent = Order(
            symbol=symbol,
            side=side,
            order_type="LIMIT",
            quantity=total_quantity,
            price=price,
            tags=["ICEBERG_PARENT"],
            metadata={"display_size": float(display_size), "revealed": 0},
        )
        parent_id = self.oms.create_order(**parent.__dict__).id

        # Reveal first slice
        self._reveal_slice(parent_id, display_size)

        # Register callback to reveal next slice on fill
        self.oms.register_callback(
            OrderStatus.PARTIALLY_FILLED,
            lambda o, ctx: (
                self._check_reveal_next(o, parent_id, display_size) if o.parent_order_id == parent_id else None
            ),
        )

        return parent_id

    def _reveal_slice(self, parent_id: str, display_size: Decimal) -> None:
        """Reveal next slice of iceberg"""
        parent = self.oms.orders.get(parent_id)
        if not parent:
            return

        revealed = parent.metadata.get("revealed", 0)
        remaining = parent.quantity - Decimal(str(revealed))

        if remaining <= 0:
            return

        slice_size = min(display_size, remaining)

        slice_order = Order(
            symbol=parent.symbol,
            side=parent.side,
            order_type="LIMIT",
            quantity=slice_size,
            price=parent.price,
            parent_order_id=parent_id,
            time_in_force=TimeInForce.GTC,
            tags=["ICEBERG_SLICE"],
        )

        child_id = self.oms.create_order(**slice_order.__dict__).id
        parent.child_orders.append(child_id)
        parent.metadata["revealed"] = revealed + float(slice_size)

        self.oms.submit_order(child_id)

    def _check_reveal_next(
        self,
        filled_slice: Order,
        parent_id: str,
        display_size: Decimal,
    ) -> None:
        """Check if we should reveal next iceberg slice"""
        # If slice is fully filled, reveal next
        if filled_slice.filled_quantity >= filled_slice.quantity:
            self._reveal_slice(parent_id, display_size)


# Public alias — the Order Management System entry point is the order lifecycle
# manager. Code such as hopefx_engine imports `OMS` from this module.
OMS = OrderLifecycleManager


def _direction_of(side: Any) -> str | None:
    """ "long"/"short" for a side core.side.normalise_side can read, else None."""
    from core.side import UnknownSideError, normalise_side

    try:
        return "long" if normalise_side(side) == "BUY" else "short"
    except UnknownSideError:
        return None
