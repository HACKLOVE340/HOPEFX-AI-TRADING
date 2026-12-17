# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
execution/trade_executor.py
===========================
Smart order router with mandatory pre-trade risk gate.

Risk controls enforced on every order
--------------------------------------
1. Pre-trade gate (8 checks)  — kill switch, halt, daily loss, drawdown,
   CVaR, position size, max open positions, validate_trade.
2. Hard <1% risk-per-trade cap — position notional capped so that a full
   stop-loss hit never exceeds MAX_RISK_PCT_PER_TRADE of account equity.
   Default: 0.01 (1%).  Override via env var MAX_RISK_PCT_PER_TRADE.
3. Drawdown circuit breaker   — if current drawdown >= DRAWDOWN_HALT_PCT
   (default 5%) trading is halted immediately and the risk manager's
   _trading_halted flag is set.
4. Loss-streak detection      — after STREAK_HALT_LOSSES (default 3)
   consecutive losses the executor pauses for STREAK_COOLDOWN_MINUTES
   (default 30) before allowing new entries.

Signal-filter wiring
---------------------
- record_outcome() is called on every position close (both via
  _execute_close and via _notify_inference_engine_fill) so the EV gate
  accumulates real trade data.

Online-learning wiring
-----------------------
- InferenceEngine.update_online() is called on every confirmed fill with
  a label derived from realised P&L.
"""

import asyncio
import inspect
import logging
import math
import os
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from decimal import Decimal
from numbers import Real
from typing import Any, cast
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from enum import Enum

from infrastructure.metrics import Counter as MetricCounter
from infrastructure.metrics import get_metrics_registry
from execution.stoploss_guard import StoplossGuard

logger = logging.getLogger(__name__)

# ── Risk constants (env-configurable) ────────────────────────────────────────
# Hard cap: maximum fraction of equity risked on a single trade.
# A stop-loss hit at this distance from entry must not exceed this loss.
MAX_RISK_PCT_PER_TRADE: float = float(os.getenv("MAX_RISK_PCT_PER_TRADE", "0.01"))

# Drawdown circuit breaker: halt trading when drawdown reaches this level.
DRAWDOWN_HALT_PCT: float = float(os.getenv("DRAWDOWN_HALT_PCT", "0.05"))

# Loss-streak circuit breaker: halt after N consecutive losses.
STREAK_HALT_LOSSES: int = int(os.getenv("STREAK_HALT_LOSSES", "3"))

# Cooldown in minutes after a streak halt before new entries are allowed.
STREAK_COOLDOWN_MINUTES: float = float(os.getenv("STREAK_COOLDOWN_MINUTES", "30"))

# Time-windowed stoploss guard: STOPLOSS_GUARD_MAX_LOSSES losing closes inside
# STOPLOSS_GUARD_WINDOW_MINUTES pause new entries for STOPLOSS_GUARD_PAUSE_MINUTES.
# Counts losses even when wins are interleaved (see execution/stoploss_guard.py).
STOPLOSS_GUARD_MAX_LOSSES: int = int(os.getenv("STOPLOSS_GUARD_MAX_LOSSES", "3"))
STOPLOSS_GUARD_WINDOW_MINUTES: float = float(os.getenv("STOPLOSS_GUARD_WINDOW_MINUTES", "60"))
STOPLOSS_GUARD_PAUSE_MINUTES: float = float(os.getenv("STOPLOSS_GUARD_PAUSE_MINUTES", "60"))


class OrderStatus(Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIAL = "partial"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    ERROR = "error"
    UNCERTAIN = "uncertain"


class AccountingState(str, Enum):
    """Whether a confirmed fill is recorded in the authoritative ledger.

    A fill and its accounting are two different facts, and a result object that
    reports only one of them forces every caller to assume the other. The old
    `success=True` meant "the broker filled it", which was silently taken to mean
    "the books record it" — they are not the same claim, and the gap is exactly
    where money goes missing.
    """

    POSTED = "posted"  # the ledger accepted it; the books and the broker agree
    UNCONFIRMED = "unconfirmed"  # the broker filled it, the ledger did NOT accept it
    NOT_REQUIRED = "not_required"  # nothing to account for (e.g. a rejected order)
    UNKNOWN = "unknown"  # never attempted, or an older caller built this result


class UnknownFillNotFound(ValueError):
    """`reconcile_unknown_fill` was given an id the tracker does not hold."""


class UnknownFillAlreadyReconciled(ValueError):
    """`reconcile_unknown_fill` was given a fill whose price is already known.

    Decided inside the service, with no ``await`` between the read and the
    attach, so of two concurrent reconciles of one fill exactly one attaches a
    price and the other gets this, whatever the caller checked beforehand.
    """


@dataclass
class ExecutionResult:
    """Order execution result.

    `success` means the BROKER confirmed the fill. It deliberately does not mean
    the ledger recorded it — that is `accounting_state`. A caller that needs both
    must check both; the default `UNKNOWN` exists so a result built without an
    attempt cannot be mistaken for one that was posted.
    """

    success: bool
    order_id: str | None
    filled_quantity: float | None
    average_price: float | None
    commission: float | None
    status: OrderStatus
    message: str
    latency_ms: float = 0.0
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    accounting_state: AccountingState = AccountingState.UNKNOWN
    accounting_error: str | None = None
    #: For a partial fill: "terminal" (venue says the remainder is done),
    #: "cancelled" (cancel confirmed) or "unknown" (position state marked unknown).
    remainder_state: str | None = None

    @property
    def fully_recorded(self) -> bool:
        """True only when the broker filled AND the ledger accepted it.

        The single question most callers actually want. Exists as a property so
        nobody has to reconstruct it from two fields in the right order.
        """
        return self.success and self.accounting_state is AccountingState.POSTED


class TradeExecutor:
    """
    Smart trade execution with mandatory pre-trade risk gate.

    Risk controls applied on every order:
    - Pre-trade gate (8 checks)
    - Hard <1% risk-per-trade cap (MAX_RISK_PCT_PER_TRADE)
    - Drawdown circuit breaker (DRAWDOWN_HALT_PCT)
    - Loss-streak detection (STREAK_HALT_LOSSES / STREAK_COOLDOWN_MINUTES)
    """

    def __init__(
        self,
        broker: Any,
        risk_manager: Any,
        position_tracker: Any,
        state_store: Any = None,
        require_durable_intent: bool | None = None,
    ) -> None:
        self.broker = broker
        self.risk_manager = risk_manager
        self.position_tracker = position_tracker
        # Write-ahead journal for order intents (S7-02). Optional: paper and
        # dev runs have no Redis, and trading must not stop for want of a
        # crash-recovery record — but the gap is worth saying out loud, because
        # without it a fill that lands during a crash is invisible forever.
        self.state_store = state_store
        # Resolved lazily on first use when not injected — see _resolve_store().
        self._store_lookup_done = state_store is not None
        if require_durable_intent is None:
            paper_marker = getattr(broker, "is_paper", None)
            if isinstance(paper_marker, bool):
                require_durable_intent = not paper_marker
            else:
                broker_mode = (os.getenv("BROKER_TYPE") or os.getenv("BROKER") or "paper").strip().lower()
                require_durable_intent = broker_mode not in {"paper", "simulation", "backtest"}
        self._require_durable_intent = bool(require_durable_intent)
        if state_store is None:
            logger.info(
                "TradeExecutor: no state_store injected — will resolve the "
                "order-intent journal from the PositionManager on first order."
            )
        self.metrics = get_metrics_registry()

        self._pending_orders: dict[str, dict[str, Any]] = {}
        self._execution_callbacks: list[Callable[..., Any]] = []
        self._lock = asyncio.Lock()
        # Serialise the unresolved-intent check and write-ahead write so two
        # concurrent entries cannot both observe an empty journal and submit.
        self._intent_lock = asyncio.Lock()
        # position_ids whose close is currently in-flight — idempotency guard
        # against concurrent/duplicate close_position() calls (double close).
        self._closing_positions: set[str] = set()

        # ── Streak tracking ───────────────────────────────────────────────────
        self._consecutive_losses: int = 0
        self._streak_halted_until: float | None = None  # monotonic time
        self._loss_guard = StoplossGuard(
            max_losses=STOPLOSS_GUARD_MAX_LOSSES,
            window_seconds=STOPLOSS_GUARD_WINDOW_MINUTES * 60,
            pause_seconds=STOPLOSS_GUARD_PAUSE_MINUTES * 60,
        )

    async def execute_signal(self, signal: dict[str, Any]) -> ExecutionResult:
        """Execute a trading signal with full validation and risk controls."""
        start_time = asyncio.get_running_loop().time()

        required_fields = ["symbol", "action", "size"]
        missing = [f for f in required_fields if f not in signal]
        if missing:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=f"Missing required fields: {missing}",
                latency_ms=0,
            )

        symbol = signal["symbol"]
        action = signal["action"]

        if action not in ("buy", "sell", "close"):
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=f"Invalid action: {action}",
                latency_ms=0,
            )

        # A confirmed fill on this symbol has no known price (owner policy
        # 2026-11-20). Until it is reconciled against the broker's statement the
        # book's exposure and P&L on the symbol are unmeasured, so a NEW order is
        # refused, fail-closed, naming the fill. A close is allowed: it reduces
        # exposure and needs no entry price to execute.
        if action in ("buy", "sell"):
            unreconciled = self._unreconciled_fill_ids(symbol)
            if unreconciled:
                return ExecutionResult(
                    success=False,
                    order_id=None,
                    filled_quantity=0,
                    average_price=0,
                    commission=0,
                    status=OrderStatus.REJECTED,
                    message=(
                        f"[UNRECONCILED_FILL] {symbol} has a broker-confirmed fill with no known price "
                        f"({', '.join(unreconciled)}); new orders on {symbol} are refused until it is "
                        "reconciled with reconcile_unknown_fill"
                    ),
                    latency_ms=0,
                )

        try:
            requested_size = float(signal["size"])
        except (TypeError, ValueError) as exc:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=f"Invalid size: {exc}",
                latency_ms=0,
            )
        if not math.isfinite(requested_size) or requested_size <= 0:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message="Invalid size: must be finite and positive",
                latency_ms=0,
            )

        try:
            if action == "close":
                result = await self._execute_close(signal)
            else:
                result = await self._execute_open(signal)

            latency_ms = (asyncio.get_running_loop().time() - start_time) * 1000
            result.latency_ms = latency_ms
            self.metrics.record_order_latency(latency_ms)

            if result.success:
                _c = self.metrics.get_collector("orders_filled_total")
                if _c is not None:
                    cast(MetricCounter, _c).inc(1, {"symbol": symbol, "type": "market"})
            else:
                _c2 = self.metrics.get_collector("orders_rejected_total")
                if _c2 is not None:
                    cast(MetricCounter, _c2).inc(1, {"symbol": symbol, "reason": result.status.value})

            await self._notify_callbacks(result, signal)
            return result

        except (TimeoutError, RuntimeError, ConnectionError, ValueError) as exc:
            latency_ms = (asyncio.get_running_loop().time() - start_time) * 1000
            logger.exception("Execution error for %s", symbol)
            self.metrics.record_error("trade_executor", type(exc).__name__)
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=str(exc),
                latency_ms=latency_ms,
            )

    def _admit_with_safety_kernel(self, signal: dict[str, Any], symbol: str, side: str, size: float):
        """Evaluate the canonical admission contract before the broker call."""
        from core.safety_kernel import SafetyAdmissionKernel, SafetyAdmissionRequest, TradingMode

        paper_marker = getattr(self.broker, "is_paper", None)
        is_paper = paper_marker is True or (
            not isinstance(paper_marker, bool)
            and (os.getenv("BROKER_TYPE") or "paper").strip().lower() in {"paper", "simulation", "backtest"}
        )
        mode = TradingMode.PAPER if is_paper else TradingMode.LIVE
        now = time.time()
        raw_signal_at = signal.get("signal_at", signal.get("signal_timestamp", signal.get("generated_at")))
        if isinstance(raw_signal_at, datetime):
            signal_at = raw_signal_at.timestamp()
        elif isinstance(raw_signal_at, str):
            try:
                signal_at = datetime.fromisoformat(raw_signal_at.replace("Z", "+00:00")).timestamp()
            except (TypeError, ValueError, OverflowError):
                signal_at = None
        else:
            signal_at = float(raw_signal_at) if isinstance(raw_signal_at, (int, float)) else (now if is_paper else None)
        price = signal.get("price", signal.get("entry_price", signal.get("current_price")))
        try:
            measured_price = float(price)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            measured_price = 0.0
        notional = abs(size * measured_price)
        limit = signal.get("max_notional")
        exposure_limit = signal.get("max_exposure")
        if is_paper:
            limit = notional * 1_000_000.0 if notional > 0 else None
            exposure_limit = limit
        try:
            kill_active = (
                bool(signal["kill_switch_active"]) if "kill_switch_active" in signal else (False if is_paper else None)
            )
        except (TypeError, ValueError):
            kill_active = None
        quality = signal.get("quality_score", signal.get("confidence"))
        if quality is None and is_paper:
            quality = 1.0
        quality_verified = bool(signal.get("quality_verified", is_paper))
        decision = SafetyAdmissionKernel().admit(
            SafetyAdmissionRequest(
                symbol=str(symbol),
                side=str(side),
                quantity=float(size),
                mode=mode,
                evaluated_at=now,
                signal_at=signal_at,
                freshness_ttl_seconds=float(signal.get("freshness_ttl_seconds", 5.0)),
                quality_score=quality,
                quality_verified=quality_verified,
                notional=notional if measured_price > 0 else None,
                exposure_before=signal.get("exposure_before", 0.0 if is_paper else None),
                exposure_after=signal.get("exposure_after", notional if is_paper and notional > 0 else None),
                max_exposure=exposure_limit,
                max_notional=limit,
                approval_present=bool(signal.get("approval_present", False)),
                approval_scope=signal.get("approval_scope"),
                approval_bound=bool(signal.get("approval_bound", False)),
                idempotency_key=signal.get("idempotency_key") or signal.get("client_order_id"),
                idempotency_seen=bool(signal.get("idempotency_seen", False)),
                kill_switch_active=kill_active,
                protective_orders_required=mode is TradingMode.LIVE,
                protective_orders_verified=bool(signal.get("protective_orders_verified", is_paper))
                or (signal.get("stop_loss") is not None and signal.get("take_profit") is not None),
                reconciliation_verified=bool(signal.get("reconciliation_verified", is_paper)),
            )
        )
        return decision

    async def _execute_open(self, signal: dict[str, Any]) -> ExecutionResult:
        """
        Execute an opening order.

        Checks applied in order:
        1. Drawdown circuit breaker
        2. Loss-streak circuit breaker
        3. <1% risk-per-trade cap (size clamping)
        4. Mandatory pre-trade gate (8 checks)
        5. Broker order placement
        """
        symbol = signal["symbol"]
        side = signal["action"]
        size = float(signal["size"])

        # ── 1. Drawdown circuit breaker ───────────────────────────────────────
        blocked, dd_msg = self._check_drawdown_circuit_breaker()
        if blocked:
            logger.warning(
                "ORDER BLOCKED [DRAWDOWN_CIRCUIT_BREAKER] symbol=%s %s",
                symbol,
                dd_msg,
            )
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message=f"[DRAWDOWN_CIRCUIT_BREAKER] {dd_msg}",
                latency_ms=0,
            )

        # ── 2. Loss-streak circuit breaker ────────────────────────────────────
        blocked, streak_msg = self._check_streak_circuit_breaker()
        if blocked:
            logger.warning(
                "ORDER BLOCKED [STREAK_CIRCUIT_BREAKER] symbol=%s %s",
                symbol,
                streak_msg,
            )
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message=f"[STREAK_CIRCUIT_BREAKER] {streak_msg}",
                latency_ms=0,
            )

        # ── 3. Hard <1% risk-per-trade cap ────────────────────────────────────
        size = self._clamp_size_to_risk_cap(signal, size)
        if size <= 0:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message="[RISK_CAP] Computed position size is zero after risk capping",
                latency_ms=0,
            )
        signal = {**signal, "size": size}  # propagate clamped size

        # ── 4. Mandatory pre-trade gate ───────────────────────────────────────
        from risk.pre_trade_gate import (
            GateOrder,
            PreTradeGate,
            RiskManagerError,
            TradeBlockedError,
        )

        gate = PreTradeGate(self.risk_manager, position_source=self.position_tracker)
        # A market order carries no price. The tracker's last mark is the reference the
        # currency-exposure check uses. It is never written back as a fill price.
        reference_price = self._last_mark(symbol)
        gate_order = GateOrder(
            symbol=symbol,
            side=side.upper(),
            quantity=size,
            price=signal.get("price"),
            stop_loss=signal.get("stop_loss"),
            take_profit=signal.get("take_profit"),
            strategy_id=signal.get("strategy_id", "unknown"),
            metadata={"reference_price": reference_price} if reference_price is not None else {},
        )
        try:
            gate.check(gate_order)
        except TradeBlockedError as exc:
            logger.warning(
                "ORDER BLOCKED by pre-trade gate | symbol=%s side=%s qty=%.4f reason_code=%s detail=%s",
                symbol,
                side,
                size,
                exc.reason_code,
                exc.detail,
            )
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message=f"[{exc.reason_code}] {exc.detail}",
                latency_ms=0,
            )
        except RiskManagerError as exc:
            logger.critical(
                "RISK MANAGER ERROR — order blocked as safety measure | symbol=%s side=%s qty=%.4f error=%s",
                symbol,
                side,
                size,
                exc,
            )
            try:
                import sentry_sdk

                sentry_sdk.capture_exception(exc)
            except (ImportError, RuntimeError, AttributeError) as _exc:
                logger.debug("Suppressed exception: %s", _exc)
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message="[RISK_MANAGER_ERROR] Order blocked — check server logs",
                latency_ms=0,
            )

        # ── 4b. Order authorization (feature-flagged, fail-safe) ──────────────
        # The order has passed the mandatory pre-trade gate above — stamp the
        # risk-approval token + decision id, then verify before the broker call so
        # this path carries the same No Unauthorized Trade / No Hidden Decision
        # guarantee as the OMS and smart-router paths. MONITOR logs; ENFORCE refuses.
        # Do NOT manufacture a token. It is issued by RiskManager.size_order()
        # as proof the order passed the risk gate; minting one here made the
        # No Unauthorized Trade invariant — a truthiness check — pass on a
        # constant, so it could never detect the thing it exists to detect,
        # not even with HOPEFX_INVARIANT_MODE=enforce.
        # See docs/HARDENING_BACKLOG.md S1-05.
        _token = signal.get("risk_approval_token")
        if not _token:
            logger.critical(
                "TradeExecutor BLOCKED order | symbol=%s reason=missing risk_approval_token "
                "(order did not come from RiskManager.size_order)",
                symbol,
            )
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message="[UNAUTHORIZED] missing risk_approval_token — order did not pass the risk gate",
                latency_ms=0,
            )
        signal["decision_id"] = signal.get("decision_id") or signal.get("signal_id") or _token
        try:
            from invariants.enforcement import enforce_order_authorization

            _auth = enforce_order_authorization(signal)
            if not _auth.allowed:
                logger.critical("TradeExecutor BLOCKED order | symbol=%s reason=%s", symbol, _auth.reason)
                return ExecutionResult(
                    success=False,
                    order_id=None,
                    filled_quantity=0,
                    average_price=0,
                    commission=0,
                    status=OrderStatus.REJECTED,
                    message=f"[UNAUTHORIZED] {_auth.reason}",
                    latency_ms=0,
                )
        except Exception as _auth_exc:
            # Authorization is a safety boundary, not an observability aid. If
            # the invariant cannot produce a decision, the order is not proven
            # safe and must not reach the broker.
            logger.critical("TradeExecutor: authorization check unavailable; blocking order: %s", _auth_exc)
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message="[AUTHORIZATION_ERROR] Order blocked — authorization control unavailable",
                latency_ms=0,
            )

        # ── 5. Canonical admission, then journal and place the order ──────────
        client_order_id = f"hopefx-{uuid.uuid4().hex[:16]}"
        signal["client_order_id"] = client_order_id
        admission = self._admit_with_safety_kernel(signal, symbol, side, size)
        if not admission.allowed:
            logger.critical(
                "TradeExecutor BLOCKED by canonical safety kernel | symbol=%s codes=%s details=%s",
                symbol,
                [code.value for code in admission.reason_codes],
                admission.details,
            )
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message=f"[SAFETY_KERNEL] {admission.reason}",
                latency_ms=0,
            )

        # ── 5b. Standing limits on a live engine order (owner decision 2026-12-13) ──
        # With live-order approvals on, the order must fit the limits in force for this
        # strategy, or nothing is sent. Paper and the switch off are unchanged.
        from core.live_order_gate import engine_order_refusal

        limit_refusal = await engine_order_refusal(
            source="trade_executor",
            brokers=self.broker,
            symbol=symbol,
            side=side,
            quantity=size,
            risk_manager=self.risk_manager,
        )
        if limit_refusal is not None:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.REJECTED,
                message=f"[ENGINE_LIMITS] {limit_refusal}",
                latency_ms=0,
            )

        # The window between the broker acking a fill and add_position() below
        # is a crash window. If the process dies inside it, the broker holds a
        # position nothing local ever recorded: it was never written before
        # submission, and no id linked the fill back to a local order. On
        # restart Redis has no trace, so the position is invisible to SL/TP, to
        # risk exposure and to the dashboard, and stays open until someone reads
        # a broker statement.
        #
        # Write the intent first and clear it only once the position is
        # tracked. Anything still journalled at boot is an order that may have
        # filled while we were down — the reconciliation candidate S7-03's
        # broker diff consumes. See docs/HARDENING_BACKLOG.md S7-02 / S7-05.
        async with self._intent_lock:
            await self._refuse_if_unresolved_intent()
            await self._journal_intent(client_order_id, symbol, side, size, signal)

        order = await self.broker.place_market_order(
            symbol=symbol,
            side=side,
            quantity=size,
            client_order_id=client_order_id,
        )

        # Broker result shapes differ across connectors: brokers/base.py's
        # MarketOrderResult carries `status: str` and `order_id`, while some
        # adapters return an enum status and an `id`. Normalise both once here
        # rather than assuming either — `order.status.value` raised
        # AttributeError on every MarketOrderResult, AFTER the broker had
        # already filled the order, and `order.id` did the same below.
        _raw_status = getattr(order, "status", "")
        order_status = str(getattr(_raw_status, "value", _raw_status)).lower()
        _remainder_state: str | None = None
        # Native connectors can bypass the base adapter. These known aliases
        # describe actual partial exposure and must enter the same tracking path.
        if order_status in ("partially_filled", "partial_fill"):
            order_status = "partial"
        order_ref = getattr(order, "order_id", None) or getattr(order, "id", None) or ""

        measured_quantity: float | None = None
        reported_fill_price: float | None = None
        _commission: float | None = 0.0
        _commission_unconfirmed = False
        if order_status in ("filled", "partial"):
            quantity = getattr(order, "filled_quantity", None)
            try:
                parsed_quantity = float(quantity) if not isinstance(quantity, bool) else math.nan  # type: ignore[arg-type]
            except (TypeError, ValueError, OverflowError):
                parsed_quantity = math.nan
            if math.isfinite(parsed_quantity) and parsed_quantity > 0:
                measured_quantity = parsed_quantity
            if not order_ref or measured_quantity is None:
                # A fill status alone cannot establish identifiable exposure.
                # Leave the write-ahead intent for reconciliation; do not clear
                # it by creating an empty or fictional position.
                order_status = "uncertain"
                logger.critical("Uncertain broker fill %s: no measured quantity or identifier", order_ref)

        # Declared BEFORE the filled/partial branch, not inside it. A rejected or
        # uncertain order leaves through this same return statement, and binding
        # these only in the fill branch made that path raise UnboundLocalError —
        # converting a routine rejection into a crash. Default is UNKNOWN, never
        # POSTED: nothing has been posted until something posts it.
        _acct_state: AccountingState = AccountingState.UNKNOWN
        _acct_error: str | None = "no ledger post was attempted"

        if order_status in ("filled", "partial"):
            # The broker has ALREADY EXECUTED this order. A missing or zero
            # fill price is a reporting gap, not a reason to disown the
            # position — brokers that acknowledge a fill and deliver the price
            # in a later message (async and FIX fill reports) hit this on every
            # order. Skipping add_position() here left a live, unprotected
            # position with no stop armed, invisible to risk and the dashboard
            # and unrecoverable on restart, while the caller was told the trade
            # FAILED and sized its next signal as if flat.
            #
            # Record the position at a provisional price, flag it so nothing
            # downstream treats that price as confirmed, and alert.
            # See docs/HARDENING_BACKLOG.md S7-01.

            raw_fill_price = getattr(order, "average_fill_price", None)
            try:
                measured_fill_price = float(raw_fill_price) if not isinstance(raw_fill_price, bool) else math.nan  # type: ignore[arg-type]
            except (TypeError, ValueError, OverflowError):
                measured_fill_price = math.nan
            _price_unconfirmed = not math.isfinite(measured_fill_price) or measured_fill_price <= 0
            reported_fill_price = None if _price_unconfirmed else measured_fill_price
            # Owner policy 2026-11-20: no price is ever invented for a fill —
            # not the order's reference price, not a mark. The position is
            # tracked with an UNKNOWN price, an alert goes out, and the symbol
            # is blocked for new orders until `reconcile_unknown_fill`.
            if _price_unconfirmed:
                alert_text = (
                    f"UNRECONCILED FILL: broker confirmed order {order_ref} on {symbol} "
                    f"(status={order_status}) with no usable fill price ({raw_fill_price!r}). "
                    f"The position is tracked with an unknown price and new orders on {symbol} "
                    "are refused until it is reconciled against the broker statement."
                )
                logger.critical("TradeExecutor: %s", alert_text)
                try:
                    from notifications import send_alert

                    await send_alert(
                        "critical",
                        alert_text,
                        immediate=True,
                        data={"order_ref": str(order_ref), "symbol": symbol, "signal": "unreconciled_fill"},
                    )
                except Exception as _alert_exc:  # the alert must not cost the position
                    logger.error("TradeExecutor: reconciliation alert for %s failed: %s", order_ref, _alert_exc)

            try:
                raw_commission = getattr(order, "commission", None)
            except Exception as exc:
                raw_commission = None
                logger.warning(
                    "TradeExecutor: commission metadata is unavailable for confirmed fill %s (%s)",
                    order_ref,
                    type(exc).__name__,
                )
            measured_commission = math.nan
            if isinstance(raw_commission, (str, Real, Decimal)) and not isinstance(raw_commission, bool):
                with suppress(TypeError, ValueError, OverflowError):
                    measured_commission = float(raw_commission)
            _commission_unconfirmed = not math.isfinite(measured_commission)
            _commission = None if _commission_unconfirmed else measured_commission
            if _commission_unconfirmed:
                logger.critical(
                    "TradeExecutor: broker confirmed fill %s but commission is unknown; "
                    "position remains tracked and commission_unconfirmed is set",
                    order_ref,
                )

            from execution.position_tracker import Position

            if _price_unconfirmed:
                position = Position.with_unknown_price(
                    id=order_ref,
                    symbol=symbol,
                    side="long" if side == "buy" else "short",
                    quantity=measured_quantity,  # type: ignore[arg-type]
                    commission=_commission,
                    commission_unconfirmed=_commission_unconfirmed,
                    stop_loss=signal.get("stop_loss"),
                    take_profit=signal.get("take_profit"),
                )
            else:
                position = Position(
                    id=order_ref,
                    symbol=symbol,
                    side="long" if side == "buy" else "short",
                    quantity=measured_quantity,  # type: ignore[arg-type]
                    entry_price=measured_fill_price,
                    current_price=measured_fill_price,
                    commission=_commission,
                    commission_unconfirmed=_commission_unconfirmed,
                    stop_loss=signal.get("stop_loss"),
                    take_profit=signal.get("take_profit"),
                )
            _account_id = str(getattr(self.broker, "account_id", None) or "default")
            if _price_unconfirmed:
                # Persist the recovery payload before handing control back to the
                # caller. The in-memory tracker remains the immediate local guard.
                try:
                    from execution.unreconciled_fills import record_unreconciled_fill

                    record_unreconciled_fill(
                        account_id=_account_id,
                        order_ref=order_ref,
                        symbol=symbol,
                        side=side,
                        quantity=measured_quantity,
                        commission=_commission,
                    )
                except Exception as _store_exc:
                    logger.critical(
                        "Durable unreconciled-fill record failed for %s; new shared-broker entries must remain blocked: %s",
                        order_ref,
                        _store_exc,
                    )
                    mark_unknown = getattr(self.risk_manager, "mark_position_state_unknown", None)
                    if callable(mark_unknown):
                        mark_unknown(f"UNRECONCILED_FILL {order_ref}: durable barrier write failed")
            await self.position_tracker.add_position(position)

            # The position is now tracked, so the crash window is closed and the
            # intent is no longer a reconciliation candidate. Clearing it is
            # best-effort: a journal error must never make us disown a position
            # the broker has actually filled.
            await self._clear_intent(client_order_id, broker_order_id=order_ref)

            # Tell the RiskManager a position opened. Without this the
            # _MAX_OPEN_POSITIONS gate in size_order() reads a counter that is
            # never incremented on this path (it was written only by the
            # standalone hopefx_engine.py), so it compares 0 >= 3 forever and
            # the decision engine can open unbounded concurrent positions.
            # See docs/HARDENING_BACKLOG.md S1-04.
            try:
                self.risk_manager.notify_position_opened(symbol)
            except Exception as _notify_exc:  # never fail an executed order on bookkeeping
                logger.error(
                    "TradeExecutor: notify_position_opened failed for %s: %s — open-position count is now understated",
                    symbol,
                    _notify_exc,
                )
                mark_unknown = getattr(self.risk_manager, "mark_position_state_unknown", None)
                if callable(mark_unknown):
                    mark_unknown(f"risk bookkeeping failed after confirmed fill {order_ref}: {_notify_exc}")

            # ── Post the confirmed fill to the authoritative ledger ──────
            # The ledger is the authoritative accounting record. Every
            # confirmed fill is posted as a balanced double-entry
            # transaction with a deterministic idempotency key, so a
            # replayed fill cannot produce a duplicate entry.
            _acct_state, _acct_error = self._post_trade_to_ledger(
                order_ref=order_ref,
                account_id=str(_account_id),
                symbol=symbol,
                side=side,
                quantity=measured_quantity,
                price=reported_fill_price,
                commission=_commission,
                entry_type="trade_open",
            )

            # ── Record the position event for explainability (Invariant D) ──
            self._record_position_event(
                order_ref=order_ref,
                account_id=str(_account_id),
                symbol=symbol,
                event_type="open",
                quantity_change=measured_quantity,
                entry_price=reported_fill_price,
            )

            # EXEC-011: a partial market fill leaves a remainder that may still be
            # working at the venue. It is never resubmitted here; it is
            # terminated (or proven terminal), else the book is marked unknown.
            if order_status == "partial":
                _remainder_state = await self._terminate_partial_remainder(
                    order_ref, symbol, requested=size, filled=measured_quantity
                )

        _broker_filled = order_status in ("filled", "partial")
        return ExecutionResult(
            remainder_state=_remainder_state,
            success=_broker_filled,
            order_id=order_ref,
            filled_quantity=measured_quantity,
            average_price=reported_fill_price,
            commission=_commission,
            status=OrderStatus(order_status),
            # The message says which of the two facts held. A caller reading only
            # `message` must not be able to conclude the books are right when they
            # are not.
            message=(
                f"Order {order_status}"
                if _acct_state is AccountingState.POSTED
                else f"Order {order_status}; NOT recorded in the authoritative ledger"
            ),
            accounting_state=_acct_state,
            accounting_error=_acct_error,
        )

    def _post_trade_to_ledger(
        self,
        *,
        order_ref: str,
        account_id: str,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        commission: float | None,
        realized_pnl: float | None = None,
        entry_type: str = "trade_open",
        entry_price: float | None = None,
        entry_commission: float | None = None,
    ) -> tuple["AccountingState", str | None]:
        """Post a trade fill to the authoritative double-entry ledger.

        This is the financial-integrity bridge between execution and
        accounting. Every confirmed fill (open or close) is recorded as a
        balanced double-entry transaction with a deterministic idempotency
        key derived from the order reference, so a replayed fill cannot
        produce a duplicate ledger entry.

        Returns the accounting outcome instead of swallowing it. The broker has
        already filled, so the trade cannot be un-done and this method does not
        pretend otherwise — but "the trade happened" and "the books record it" are
        different claims, and the caller needs both. Previously every exception was
        logged and discarded, so a fill whose ledger write failed returned
        `success=True` identically to one that succeeded.

        The return value is `(AccountingState, error_or_None)`. Failure is now
        visible to the caller rather than only to the log.
        """
        # THE ATOMIC BOUNDARY, not the bare posting spec.
        #
        # `post_fill` posts the ledger but writes no local fill record, so a
        # post could succeed while the trade row it describes was never written —
        # the split state in the other direction. `record_fill_in_one_transaction`
        # writes both or neither.
        #
        # An earlier version of this method called `post_fill` directly and the
        # register still reported the atomic boundary as FIXED, because the probe
        # checked that the helper existed and was correct, never that anything
        # used it. External review caught that; the probe now checks for callers.
        from finance.fill_posting import record_fill_in_one_transaction

        # The broker has ALREADY filled. Nothing raised from the accounting write
        # may escape into execute_signal: that would skip add_position and drop
        # a live position (owner policy 2026-11-20: a confirmed fill is never
        # abandoned). A raise is reported exactly like a failed post.
        try:
            state, error = record_fill_in_one_transaction(
                order_ref=order_ref,
                account_id=account_id,
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=price,
                commission=commission,
                realized_pnl=realized_pnl,
                entry_type=entry_type,
                entry_price=entry_price,
                entry_commission=entry_commission,
            )
        except Exception as exc:  # the fill stands; its accounting is unconfirmed
            state, error = "unconfirmed", f"accounting write raised {type(exc).__name__}: {exc}"
        # "already_posted" is a replay of a fill the books DO hold (same order
        # reference, rows already written). Reporting it UNCONFIRMED logged
        # "the books did not record it" for a fill they had recorded, and sent a
        # reconciliation chase after a non-problem.
        if state == "already_posted":
            return AccountingState.POSTED, None
        if state != "posted":
            logger.error(
                "Ledger post FAILED for %s %s (order=%s): %s — the broker filled, the books did not record it",
                entry_type,
                symbol,
                order_ref,
                error,
            )
            return AccountingState.UNCONFIRMED, error
        return AccountingState.POSTED, None

    def _record_position_event(
        self,
        *,
        order_ref: str,
        account_id: str,
        symbol: str,
        event_type: str,
        quantity_change: float,
        entry_price: float | None = None,
    ) -> None:
        """Record a position change event for explainability (Invariant D).

        Every position open and close is recorded as an immutable event
        with the signed quantity change. This is the audit trail that
        makes any position's history explainable from recorded events.

        Best-effort: a recording failure is logged at ERROR but does
        not fail the trade. The event record is an audit trail, not a
        control — the broker fill and the ledger entry are authoritative.
        """
        try:
            from finance.position_events import PositionEventService

            service = PositionEventService()
            service.record_event(
                account_id=account_id,
                instrument=symbol,
                event_type=event_type,
                quantity_change=quantity_change,
                entry_price=entry_price,
                reference=order_ref,
            )
            logger.info(
                "TradeExecutor: recorded %s position event for %s (order=%s, qty_change=%s)",
                event_type,
                symbol,
                order_ref,
                quantity_change,
            )
        except Exception as exc:
            logger.error(
                "TradeExecutor: position event record failed for %s %s (order=%s): %s — "
                "position history will be incomplete for audit.",
                event_type,
                symbol,
                order_ref,
                exc,
            )

    def _resolve_store(self) -> Any:
        """Return the intent journal, resolving it lazily the first time.

        `init_trade_executor` passes the PositionManager's Redis store, but
        `trade_executor` cannot declare `position_manager` as a registry
        dependency: `core/component_registry.py` runs a topological sort in
        which a **failed** dependency causes the dependent to be *skipped*. A
        Redis outage would therefore stop trading altogether rather than merely
        stop journalling — much worse than the problem being solved.

        Startup order is consequently not guaranteed, so an executor built
        before the position manager must still find the store afterwards rather
        than journalling nothing for the life of the process.
        """
        if self.state_store is not None:
            return self.state_store
        if self._store_lookup_done:
            return None

        self._store_lookup_done = True
        try:
            from execution.position_manager import position_manager as _pm

            self.state_store = getattr(_pm, "_redis_store", None)
        except Exception as exc:
            logger.warning("TradeExecutor: could not resolve the order-intent store: %s", exc)
            self.state_store = None

        if self.state_store is None:
            logger.warning(
                "TradeExecutor: no state_store — order intents will NOT be "
                "journalled. A crash between broker ack and add_position leaves "
                "an untracked live position with no way to reconcile it "
                "(docs/HARDENING_BACKLOG.md S7-02)."
            )
        return self.state_store

    async def _journal_intent(
        self,
        client_order_id: str,
        symbol: str,
        side: str,
        size: float,
        signal: dict[str, Any],
    ) -> None:
        """Write-ahead record of an order we are about to submit (S7-02).

        Live submission requires a readable, writable durable journal. Paper
        and development callers may continue without one, but any unresolved
        intent in an available journal still blocks replacement entries.
        """
        store = self._resolve_store()
        if store is None:
            if self._require_durable_intent:
                raise RuntimeError("Durable order-intent journal unavailable; live order refused")
            return
        intent = {
            "id": client_order_id,
            "client_order_id": client_order_id,
            "symbol": symbol,
            "side": side,
            "quantity": float(size),
            "status": "intent",
            "stop_loss": signal.get("stop_loss"),
            "take_profit": signal.get("take_profit"),
            "decision_id": signal.get("decision_id"),
            "risk_approval_token": signal.get("risk_approval_token"),
        }
        try:
            await store.save_order(intent)
            if self._require_durable_intent:
                persisted = await store.load_orders()
                if not any(
                    (item.get("client_order_id") or item.get("id")) == client_order_id
                    and str(item.get("status", "")).lower() == "intent"
                    for item in persisted
                    if isinstance(item, dict)
                ):
                    raise RuntimeError("Order-intent journal did not confirm the durable write")
        except Exception as exc:
            logger.error(
                "TradeExecutor: could not journal order intent %s for %s: %s — "
                "a crash before add_position would leave this position untracked",
                client_order_id,
                symbol,
                exc,
            )
            if self._require_durable_intent:
                raise RuntimeError("Durable order-intent write failed; live order refused") from exc

    async def _refuse_if_unresolved_intent(self) -> None:
        """Fail closed rather than replacing an order with an unknown outcome."""
        store = self._resolve_store()
        if store is None:
            if self._require_durable_intent:
                raise RuntimeError("Durable order-intent journal unavailable; live order refused")
            return

        load_orders = getattr(store, "load_orders", None)
        if not callable(load_orders):
            if self._require_durable_intent:
                raise RuntimeError("Order-intent journal cannot be reconciled; live order refused")
            return
        try:
            orders = await load_orders()
        except Exception as exc:
            raise RuntimeError("Cannot verify prior order outcomes; replacement order refused") from exc
        if not isinstance(orders, list):
            raise RuntimeError("Order-intent journal returned invalid state; replacement order refused")

        unresolved = {"intent", "unknown", "uncertain", "submitted", "pending", "open"}
        for order in orders:
            if not isinstance(order, dict):
                raise RuntimeError("Order-intent journal contains invalid state; replacement order refused")
            status = str(order.get("status", "")).strip().lower()
            if status in unresolved:
                client_order_id = order.get("client_order_id") or order.get("id") or "unknown"
                raise RuntimeError(
                    f"Unresolved order {client_order_id}; reconcile with the broker before a replacement entry"
                )

    async def _clear_intent(self, client_order_id: str, broker_order_id: str | None = None) -> None:
        """Drop the write-ahead record once the position is tracked (S7-02)."""
        store = self._resolve_store()
        if store is None:
            return
        try:
            await store.remove_order(client_order_id)
        except Exception as exc:
            logger.error(
                "TradeExecutor: could not clear order intent %s (broker order %s): %s — "
                "it will be re-examined as an orphan at the next boot",
                client_order_id,
                broker_order_id,
                exc,
            )

    def _last_mark(self, symbol: str) -> float | None:
        """The tracker's current mark for an open position in `symbol`, or None.

        Used only as a reference price for the currency-exposure check. It is not a
        market feed. With no open position in the symbol there is no measured mark,
        so the caller stays fail-closed.
        """
        try:
            positions = self.position_tracker.get_all_positions()
        except Exception as exc:
            logger.debug("reference price lookup failed for %s: %s", symbol, exc)
            return None
        for position in positions:
            if getattr(position, "symbol", None) != symbol:
                continue
            mark = getattr(position, "current_price", None)
            if isinstance(mark, (int, float)) and not isinstance(mark, bool) and math.isfinite(mark) and mark > 0:
                return float(mark)
        return None

    def _trace_unbookable_close(
        self,
        *,
        position_id: str,
        account_id: str,
        symbol: str,
        side: str,
        quantity: float,
        exit_price: float | None,
    ) -> tuple[AccountingState, str]:
        """Record, for reconciliation, a close of a position whose entry price is unknown.

        Nothing is posted: the open was never booked (it had no price), so there is
        no margin to release and no P&L to book. The close is traced where the open
        was, so reconciliation sees both legs, and reported UNCONFIRMED.
        """
        reason = (
            f"close of {position_id} on {symbol} executed but not booked: the entry price is unknown "
            "(unreconciled fill), so no P&L or margin release can be computed; reconcile both legs "
            "against the broker statement"
        )
        logger.critical("TradeExecutor: %s", reason)
        try:
            from finance.fill_posting import _trace_unconfirmed

            _trace_unconfirmed(
                reason,
                order_ref=position_id,
                account_id=account_id,
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=exit_price,
            )
        except Exception as exc:  # the trace must not cost the close result
            logger.error("TradeExecutor: trace of unbookable close %s failed: %s", position_id, exc)
        return AccountingState.UNCONFIRMED, reason

    def _unreconciled_fill_ids(self, symbol: str) -> list[str]:
        """Ids of tracked fills on `symbol` whose price is unknown (owner policy 2026-11-20)."""
        reader = getattr(self.position_tracker, "unreconciled_fills", None)
        if not callable(reader):
            return []
        try:
            found = reader()
        except Exception as exc:  # cannot tell -> refuse rather than assume reconciled
            logger.error("TradeExecutor: unreconciled-fill read failed (%s); refusing new orders on %s", exc, symbol)
            return [f"unreadable: {type(exc).__name__}"]
        if not isinstance(found, dict):
            logger.error(
                "TradeExecutor: unreconciled-fill read returned %s; refusing new orders on %s",
                type(found).__name__,
                symbol,
            )
            return ["unreadable: invalid tracker response"]
        from risk.pre_trade_gate import _canonical_symbol

        target = _canonical_symbol(symbol)
        local_ids = {
            str(fill_id)
            for tracked_symbol, fill_ids in found.items()
            if _canonical_symbol(tracked_symbol) == target
            for fill_id in fill_ids
        }
        try:
            from execution.unreconciled_fills import unreconciled_fill_ids

            durable_ids = unreconciled_fill_ids(symbol)
        except Exception as exc:
            logger.error(
                "TradeExecutor: durable unreconciled-fill read failed (%s); refusing new order on %s", exc, symbol
            )
            return [*sorted(local_ids), f"unreadable: {type(exc).__name__}"]
        return sorted(local_ids | set(durable_ids))

    async def restore_unreconciled_fills(self) -> None:
        """Rehydrate unresolved fills from the shared store after process restart."""
        from execution.position_tracker import Position
        from execution.unreconciled_fills import unreconciled_fills

        for row in unreconciled_fills():
            if self.position_tracker.get_position(row["order_ref"]) is not None:
                continue
            try:
                quantity = float(row["quantity"])
                commission = None if row["commission"] is None else float(row["commission"])
                if not math.isfinite(quantity) or quantity <= 0:
                    raise ValueError("quantity must be finite and positive")
                if commission is not None and not math.isfinite(commission):
                    raise ValueError("commission must be finite")
                if row["side"] not in {"buy", "sell"}:
                    raise ValueError("side is invalid")
                position = Position.with_unknown_price(
                    id=row["order_ref"],
                    symbol=row["symbol"],
                    side="long" if row["side"] == "buy" else "short",
                    quantity=quantity,
                    commission=commission,
                    commission_unconfirmed=commission is None,
                )
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise RuntimeError(f"durable unreconciled fill {row.get('order_ref')} is invalid") from exc
            await self.position_tracker.add_position(position)

    async def reconcile_unknown_fill(
        self,
        position_id: str,
        *,
        confirmed_price: float,
        actor: str,
        source: str,
    ) -> dict[str, Any]:
        """Attach the broker-confirmed price to an unknown-price fill and post it.

        The manual reconcile operation for owner policy 2026-11-20. `actor` is who
        confirmed the price and `source` the broker document it came from (a
        statement or fill id); both are required and both go into the audit log
        line. Posting goes through the same single-transaction writer as a live
        fill, so a reconciled fill is booked exactly once. Clearing the price
        lifts the symbol's new-order block.
        """
        if not str(actor or "").strip():
            raise ValueError("reconcile requires the actor who confirmed the price")
        if not str(source or "").strip():
            raise ValueError("reconcile requires the broker source of the price")
        await self.restore_unreconciled_fills()
        position = self.position_tracker.get_position(position_id)
        if position is None:
            raise UnknownFillNotFound(f"{position_id} is not a tracked fill with an unknown price")
        if not getattr(position, "price_unknown", False):
            raise UnknownFillAlreadyReconciled(
                f"{position_id} is not a tracked fill with an unknown price: its price is already known"
            )
        position.attach_confirmed_price(confirmed_price)  # validates finite and positive
        price = float(position.entry_price)
        side = "buy" if position.side == "long" else "sell"
        account_id = getattr(self.broker, "account_id", None) or "default"
        state, error = self._post_trade_to_ledger(
            order_ref=position_id,
            account_id=str(account_id),
            symbol=position.symbol,
            side=side,
            quantity=float(position.quantity),
            price=price,
            commission=position.commission,
            entry_type="trade_open",
        )
        if state is AccountingState.POSTED:
            try:
                from execution.unreconciled_fills import resolve_unreconciled_fill

                resolve_unreconciled_fill(
                    account_id=str(account_id),
                    order_ref=position_id,
                    actor=str(actor),
                    source=str(source),
                    confirmed_price=price,
                )
            except Exception as exc:
                logger.error(
                    "TradeExecutor: posted reconciled fill %s but durable block release failed: %s", position_id, exc
                )
                error = f"ledger posted but durable unreconciled-fill block remains: {type(exc).__name__}"
            # The priceless open left an unconfirmed-fill trace (finance.fill_posting
            # price guard). It is now booked, so the trace is resolved; otherwise
            # reconciliation keeps chasing a fill the books hold.
            try:
                from finance.fill_posting import resolve_unconfirmed_fill

                resolve_unconfirmed_fill(
                    order_ref=position_id,
                    account_id=str(account_id),
                    resolved_by=str(actor),
                    source=str(source),
                )
            except Exception as exc:
                logger.error("TradeExecutor: reconciled %s but its trace was not resolved: %s", position_id, exc)
        logger.warning(
            "AUDIT RECONCILED unknown-price fill %s on %s at %.5f by %s from %s (accounting=%s%s)",
            position_id,
            position.symbol,
            price,
            actor,
            source,
            getattr(state, "value", state),
            f": {error}" if error else "",
        )
        return {
            "position_id": position_id,
            "symbol": position.symbol,
            "confirmed_price": price,
            "actor": actor,
            "source": source,
            "accounting_state": str(getattr(state, "value", state)),
            "accounting_error": error,
        }

    async def _execute_close(self, signal: dict[str, Any]) -> ExecutionResult:
        """
        Execute a closing order.

        On success:
        - Updates risk manager equity
        - Records outcome in SignalFilter (EV gate)
        - Updates streak counter (win resets, loss increments)
        - Checks drawdown circuit breaker post-close
        """
        position_id = signal.get("position_id")
        if not position_id:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message="No position_id specified for close",
                latency_ms=0,
            )

        position = self.position_tracker.get_position(position_id)
        if not position:
            return ExecutionResult(
                success=False,
                order_id=None,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=f"Position not found: {position_id}",
                latency_ms=0,
            )

        # Idempotency guard: prevent a concurrent/duplicate close of the same
        # position. The check-and-add is synchronous (no await between the
        # get_position check above and here), so in asyncio it is atomic — a
        # second caller cannot slip past before this id is marked in-flight.
        # Previously two broker.close_position() calls could race across the
        # await below and double-close the position.
        if position_id in self._closing_positions:
            return ExecutionResult(
                success=False,
                order_id=position_id,
                filled_quantity=0,
                average_price=0,
                commission=0,
                status=OrderStatus.ERROR,
                message=f"Close already in progress: {position_id}",
                latency_ms=0,
            )
        self._closing_positions.add(position_id)
        closed_position = None
        close_commission: float | None = None
        # The position's entry fee as it stands BEFORE the close adds the exit fee
        # to it. The open posted it; a position opened before entry fees were
        # posted at open has none in the book, and the close posts this once.
        _entry_fee_before: float | None = (
            None if getattr(position, "commission_unconfirmed", False) else getattr(position, "commission", None)
        )
        # Default to the last cached mark; replaced with the broker's actual
        # executed close fill below when the broker reports one.
        close_fill_price = position.current_price
        try:
            # Read the answer, never its truthiness: OANDA refuses with a truthy
            # {"status": "rejected"} and MT5 with {"success": False}; booking
            # either removed a still-open position and its P&L.
            from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED, CancelOutcome, interpret_broker_ack

            _close_raw = await self.broker.close_position(position_id)
            _close_outcome = interpret_broker_ack(_close_raw, CLOSE_CONFIRMED, CLOSE_REFUSED)
            success = _close_outcome is CancelOutcome.CONFIRMED
            if not success:
                logger.error(
                    "TradeExecutor: close of %s NOT confirmed (%s: %r) — position kept; reconcile with the broker",
                    position_id,
                    _close_outcome.name,
                    _close_raw,
                )
            if success:
                # Prefer the broker's real executed fill price over the cached
                # mark so realised P&L is booked at what actually filled.
                _getter = getattr(self.broker, "get_last_close_fill_price", None)
                if callable(_getter):
                    try:
                        _actual = _getter(position_id)
                        if _actual is not None and math.isfinite(_actual) and _actual > 0:
                            close_fill_price = _actual
                    except Exception as _fp_exc:
                        logger.debug("get_last_close_fill_price failed (non-fatal): %s", _fp_exc)
                _commission_getter = getattr(self.broker, "get_last_close_commission", None)
                if callable(_commission_getter):
                    try:
                        _raw_close_commission = _commission_getter(position_id)
                        if inspect.isawaitable(_raw_close_commission):
                            _raw_close_commission = await _raw_close_commission
                        if isinstance(_raw_close_commission, (str, Real, Decimal)) and not isinstance(
                            _raw_close_commission, bool
                        ):
                            _parsed_close_commission = float(_raw_close_commission)
                            if math.isfinite(_parsed_close_commission):
                                close_commission = _parsed_close_commission
                    except Exception as _fee_exc:
                        logger.warning(
                            "TradeExecutor: close commission metadata is unavailable for %s (%s)",
                            position_id,
                            type(_fee_exc).__name__,
                        )
                if close_commission is None:
                    logger.warning(
                        "TradeExecutor: close fill for %s has no measured commission; total position fees are unconfirmed",
                        position_id,
                    )
                closed_position = await self.position_tracker.close_position(
                    position_id,
                    close_fill_price,
                    commission=close_commission,
                )
        finally:
            self._closing_positions.discard(position_id)

        if success and closed_position:
            realized_pnl = closed_position.realized_pnl
            # A position whose fill price was never known (owner policy
            # 2026-11-20) has no measured P&L: realized_pnl is None. Nothing below
            # may add it to equity, count it as a win or loss, or post a close
            # against an entry price of 0.0 (the posting spec would then release
            # margin at the EXIT notional for an open that was never booked).
            _entry_unknown = (
                getattr(closed_position, "price_unknown", False) is True
                or getattr(closed_position, "entry_price", None) is None
                or realized_pnl is None
            )

            # Mirror of the open notification (S1-04). Without this the
            # open-position counter only ever grows, and the position cap
            # eventually blocks all trading with no positions actually open.
            try:
                self.risk_manager.notify_position_closed(getattr(closed_position, "symbol", position_id))
            except Exception as _notify_exc:
                logger.error(
                    "TradeExecutor: notify_position_closed failed for %s: %s — open-position count is now overstated",
                    position_id,
                    _notify_exc,
                )

            # Update risk manager equity. Increment from CURRENT equity, not the
            # day's starting equity — otherwise each close clobbers the realised
            # P&L of every earlier close on the same day.
            if not _entry_unknown:
                self.risk_manager.update_equity(self.risk_manager.current_balance + realized_pnl)

                # ── Streak tracking (executor + risk manager) ────────────────
                self._update_streak(realized_pnl)
            # Keep risk manager streak state in sync so PreTradeGate
            # can enforce the halt even via alternative order paths.
            try:
                if not _entry_unknown and hasattr(self.risk_manager, "record_trade_outcome"):
                    self.risk_manager.record_trade_outcome(
                        realized_pnl=realized_pnl,
                        symbol=getattr(closed_position, "symbol", position_id),
                    )
            except (RuntimeError, AttributeError, TypeError) as _rm_exc:
                logger.debug(
                    "RiskManager.record_trade_outcome failed (non-fatal): %s",
                    _rm_exc,
                )

            # The SAME derivation the open path uses. If these two ever disagree
            # the close credits an account the open never debited, the margin
            # stays reserved in the book for ever, and every balance is wrong
            # while the pair still balances. One expression, used by both.
            _close_account_id = getattr(self.broker, "account_id", None) or "default"

            # ── Release the margin in the authoritative ledger ────────────
            # The open path posts; this path did not. Every closed trade
            # therefore left its margin reserved in the book forever, so
            # position_margin grew with the number of trades ever placed rather
            # than the number currently open, and free balance (equity minus
            # margin) decayed toward nothing over a long run. Nothing caught it
            # because the in-memory risk manager was updated here and the two
            # figures were never compared — which is the reconciliation defect
            # fixed in the same pass.
            if _entry_unknown:
                _close_acct_state, _close_acct_error = self._trace_unbookable_close(
                    position_id=str(position_id),
                    account_id=str(_close_account_id),
                    symbol=str(getattr(closed_position, "symbol", position_id) or position_id),
                    side=str(getattr(closed_position, "side", "buy") or "buy"),
                    quantity=float(position.quantity),
                    exit_price=close_fill_price,
                )
            else:
                _close_acct_state, _close_acct_error = self._post_trade_to_ledger(
                    order_ref=str(position_id),
                    account_id=str(_close_account_id),
                    symbol=str(getattr(closed_position, "symbol", position_id) or position_id),
                    side=str(getattr(closed_position, "side", "buy") or "buy"),
                    quantity=float(position.quantity),
                    price=float(close_fill_price or 0.0),
                    # The EXIT fee only. `closed_position.commission` is entry + exit,
                    # and the entry fee is posted at open: passing the total booked it
                    # twice. None (not measured) posts no fee line.
                    commission=close_commission,
                    entry_commission=_entry_fee_before,
                    realized_pnl=realized_pnl,
                    entry_type="trade_close",
                    entry_price=float(getattr(closed_position, "entry_price", 0.0) or 0.0),
                )
            self._record_position_event(
                order_ref=str(position_id),
                account_id=str(_close_account_id),
                symbol=str(getattr(closed_position, "symbol", position_id) or position_id),
                event_type="close",
                quantity_change=-float(position.quantity),
                entry_price=float(close_fill_price or 0.0),
            )
            if _close_acct_state is not AccountingState.POSTED:
                logger.error(
                    "TradeExecutor: close of %s was executed but NOT recorded in the ledger: %s",
                    position_id,
                    _close_acct_error,
                )

            # ── Post-close drawdown check ─────────────────────────────────
            self._trigger_drawdown_halt_if_needed()

            # ── SignalFilter EV update ────────────────────────────────────
            try:
                if _entry_unknown:
                    raise RuntimeError("no measured P&L to record: the entry price is unknown")
                from ml.signal_filter import get_signal_filter

                _entry_px = getattr(closed_position, "entry_price", None) or position.current_price
                _pnl_pct = realized_pnl / _entry_px if _entry_px > 0 else 0.0
                _side = getattr(closed_position, "side", "buy")
                _direction = 1 if str(_side).lower() in ("buy", "long") else -1
                _conf = float(getattr(closed_position, "signal_confidence", 0.6))
                _sym = getattr(closed_position, "symbol", position_id)

                get_signal_filter().record_outcome(
                    symbol=_sym,
                    pnl_pct=_pnl_pct,
                    direction=_direction,
                    confidence=_conf,
                )
                logger.debug(
                    "SignalFilter close outcome: symbol=%s pnl_pct=%.5f dir=%d conf=%.3f",
                    _sym,
                    _pnl_pct,
                    _direction,
                    _conf,
                )
            except (ImportError, RuntimeError, AttributeError) as _sf_exc:
                logger.debug("SignalFilter close record failed (non-fatal): %s", _sf_exc)

        return ExecutionResult(
            success=success,
            order_id=position_id,
            filled_quantity=position.quantity if success else 0,
            average_price=close_fill_price if success else 0,
            commission=(
                closed_position.commission
                if success and closed_position is not None
                else (position.commission if not success else None)
            ),
            status=OrderStatus.FILLED if success else OrderStatus.ERROR,
            message="Position closed" if success else "Close failed",
            accounting_state=(_close_acct_state if success else AccountingState.NOT_REQUIRED),
            accounting_error=(
                None if (not success or _close_acct_state is AccountingState.POSTED) else _close_acct_error
            ),
        )

    # ── Risk circuit breakers ─────────────────────────────────────────────────

    def _check_drawdown_circuit_breaker(self) -> tuple[bool, str]:
        """
        Return (blocked: bool, reason: str) based on current drawdown.

        Also respects the risk manager's _trading_halted flag so a previously
        triggered halt is enforced even after a restart.
        """
        if getattr(self.risk_manager, "_trading_halted", False):
            halt_reason = getattr(self.risk_manager, "_halt_reason", "trading halted")
            return True, f"Risk manager halt active: {halt_reason}"

        current_dd = getattr(self.risk_manager, "current_drawdown", 0.0)
        if current_dd >= DRAWDOWN_HALT_PCT:
            msg = f"Drawdown {current_dd:.2%} >= circuit breaker threshold {DRAWDOWN_HALT_PCT:.2%}. Trading halted."
            self._trigger_drawdown_halt_if_needed()
            return True, msg

        return False, ""

    def _trigger_drawdown_halt_if_needed(self) -> None:
        """
        Set _trading_halted on the risk manager when drawdown breaches
        DRAWDOWN_HALT_PCT.  Idempotent — safe to call after every close.
        """
        current_dd = getattr(self.risk_manager, "current_drawdown", 0.0)
        if current_dd >= DRAWDOWN_HALT_PCT and not getattr(self.risk_manager, "_trading_halted", False):
            reason = f"Drawdown circuit breaker: {current_dd:.2%} >= {DRAWDOWN_HALT_PCT:.2%}"
            logger.warning(
                "DRAWDOWN CIRCUIT BREAKER TRIGGERED: %s — halting trading",
                reason,
            )
            try:
                self.risk_manager._trading_halted = True
                self.risk_manager._halt_reason = reason
            except (TimeoutError, RuntimeError, ConnectionError, ValueError) as _exc:
                logger.debug("Suppressed exception: %s", _exc)

    def _check_streak_circuit_breaker(self) -> tuple[bool, str]:
        """
        Return (blocked: bool, reason: str) if a loss-streak cooldown is active.

        The cooldown expires automatically after STREAK_COOLDOWN_MINUTES.
        """
        guard_paused, guard_remaining = self._loss_guard.blocked()
        if guard_paused:
            return True, (
                f"Stoploss guard: {STOPLOSS_GUARD_MAX_LOSSES} losses inside "
                f"{STOPLOSS_GUARD_WINDOW_MINUTES:.0f} min. Pause — {guard_remaining / 60:.1f} min remaining."
            )

        if self._streak_halted_until is None:
            return False, ""

        now = time.monotonic()
        if now < self._streak_halted_until:
            remaining = self._streak_halted_until - now
            msg = (
                f"Loss streak of {STREAK_HALT_LOSSES} consecutive losses. "
                f"Cooldown active — {remaining / 60:.1f} min remaining."
            )
            return True, msg

        # Cooldown expired — reset
        logger.info(
            "Streak cooldown expired after %.0f min — resuming trading",
            STREAK_COOLDOWN_MINUTES,
        )
        self._streak_halted_until = None
        self._consecutive_losses = 0
        return False, ""

    def _update_streak(self, realized_pnl: float) -> None:
        """
        Update consecutive-loss counter and trigger cooldown when threshold hit.

        A winning trade resets the counter.  A losing trade increments it.
        When STREAK_HALT_LOSSES is reached, a cooldown timer is set.
        The rolling-window stoploss guard is fed here too; it does not reset on wins.
        """
        if self._loss_guard.record_close(realized_pnl):
            logger.warning(
                "STOPLOSS GUARD: %d losses inside %.0f min — pausing new entries for %.0f min",
                STOPLOSS_GUARD_MAX_LOSSES,
                STOPLOSS_GUARD_WINDOW_MINUTES,
                STOPLOSS_GUARD_PAUSE_MINUTES,
            )

        if realized_pnl > 0:
            if self._consecutive_losses > 0:
                logger.debug(
                    "Streak reset: winning trade after %d consecutive losses",
                    self._consecutive_losses,
                )
            self._consecutive_losses = 0
        else:
            self._consecutive_losses += 1
            logger.debug(
                "Consecutive losses: %d / %d",
                self._consecutive_losses,
                STREAK_HALT_LOSSES,
            )
            if self._consecutive_losses >= STREAK_HALT_LOSSES:
                cooldown_secs = STREAK_COOLDOWN_MINUTES * 60
                self._streak_halted_until = time.monotonic() + cooldown_secs
                logger.warning(
                    "STREAK CIRCUIT BREAKER: %d consecutive losses — halting new entries for %.0f min",
                    self._consecutive_losses,
                    STREAK_COOLDOWN_MINUTES,
                )

    def _clamp_size_to_risk_cap(self, signal: dict[str, Any], size: float) -> float:
        """
        Clamp position size so that a full stop-loss hit never exceeds
        MAX_RISK_PCT_PER_TRADE of current account equity.

        Formula (when SL is provided):
            max_loss_dollars = equity × MAX_RISK_PCT_PER_TRADE
            max_size = max_loss_dollars / (entry_price × sl_distance_pct)

        Falls back to notional cap when stop_loss is absent.
        """
        try:
            equity = (
                getattr(self.risk_manager, "current_equity", None)
                or getattr(self.risk_manager, "current_balance", None)
                or getattr(self.risk_manager, "initial_balance", 0.0)
            )
            if not equity or equity <= 0:
                return size

            entry_price = signal.get("price") or signal.get("entry_price")
            stop_loss = signal.get("stop_loss")

            if entry_price and stop_loss and entry_price > 0:
                sl_distance = abs(entry_price - stop_loss)
                sl_pct = sl_distance / entry_price
                if sl_pct > 0:
                    max_loss = equity * MAX_RISK_PCT_PER_TRADE
                    max_size = max_loss / (entry_price * sl_pct)
                    if max_size < size:
                        logger.info(
                            "Risk cap applied: size %.4f → %.4f (equity=%.2f, sl_pct=%.3f%%, max_risk=%.1f%%)",
                            size,
                            max_size,
                            equity,
                            sl_pct * 100,
                            MAX_RISK_PCT_PER_TRADE * 100,
                        )
                        return float(round(float(max_size), 8))
            # No SL — cap by notional: size × price <= equity × cap
            elif entry_price and entry_price > 0:
                max_notional = equity * MAX_RISK_PCT_PER_TRADE
                max_size_notional = max_notional / entry_price
                if max_size_notional < size:
                    logger.info(
                        "Risk cap (notional fallback): size %.4f → %.4f",
                        size,
                        max_size_notional,
                    )
                    return float(round(float(max_size_notional), 8))
        except (RuntimeError, ValueError, TypeError, AttributeError) as exc:
            logger.debug("Risk cap calculation failed (non-fatal): %s", exc)

        return size

    # ── Callbacks ─────────────────────────────────────────────────────────────

    def register_callback(self, callback: Callable[[ExecutionResult, dict[str, Any]], None]) -> None:
        """Register an execution callback."""
        self._execution_callbacks.append(callback)

    async def _notify_callbacks(self, result: ExecutionResult, signal: dict[str, Any]) -> None:
        """Notify all registered callbacks and the InferenceEngine fill hook."""
        for callback in self._execution_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(result, signal)
                else:
                    callback(result, signal)
            except (RuntimeError, TypeError) as exc:
                logger.error("Callback error: %s", exc)

        if result.success and result.status in (
            OrderStatus.FILLED,
            OrderStatus.PARTIAL,
        ):
            await self._notify_inference_engine_fill(result, signal)

    async def _notify_inference_engine_fill(self, result: ExecutionResult, signal: dict[str, Any]) -> None:
        """
        Notify InferenceEngine of a confirmed fill for online learning.

        Only closed positions with a known P&L are used to avoid label
        leakage on open trades.
        """
        try:
            from ml.inference_engine import get_inference_engine

            engine = get_inference_engine()

            pnl: float | None = signal.get("realized_pnl")
            if pnl is None:
                position_id = signal.get("position_id") or result.order_id
                if position_id and hasattr(self.position_tracker, "get_position"):
                    pos = self.position_tracker.get_position(position_id)
                    if pos is not None:
                        pnl = getattr(pos, "realized_pnl", None)

            if pnl is None:
                return

            label = 1 if pnl > 0 else 0
            _confidence = float(signal.get("confidence", 0.0))
            _action = signal.get("action", "buy")
            predicted_direction = 1 if _action == "buy" else 0

            import pandas as _pd

            # The online learner derives its features from OHLCV bars; pass the
            # real signal window when available so partial_fit actually learns.
            ohlcv = signal.get("ohlcv")
            if not isinstance(ohlcv, _pd.DataFrame) or ohlcv.empty:
                ohlcv = _pd.DataFrame(
                    [
                        {
                            "entry_price": result.average_price,
                            "filled_qty": result.filled_quantity,
                            "commission": result.commission,
                            "latency_ms": result.latency_ms,
                            "confidence": _confidence,
                            "direction_long": predicted_direction,
                        }
                    ]
                )
            # Pass predicted_direction so the live-accuracy degradation monitor
            # (_check_live_accuracy_degradation) actually accumulates and fires —
            # previously it was never given a prediction and silently never ran.
            engine.update_online(ohlcv, label, predicted_direction=predicted_direction)
            logger.debug(
                "InferenceEngine fill notify: symbol=%s pnl=%.4f label=%d",
                signal.get("symbol", "?"),
                pnl,
                label,
            )

            # ── SignalFilter EV update (fill path) ────────────────────────────
            try:
                from ml.signal_filter import get_signal_filter

                _sym = signal.get("symbol", "UNKNOWN")
                _entry = result.average_price or 1.0
                _pnl_pct = pnl / _entry if _entry > 0 else 0.0
                _direction = 1 if _action == "buy" else -1
                get_signal_filter().record_outcome(
                    symbol=_sym,
                    pnl_pct=_pnl_pct,
                    direction=_direction,
                    confidence=_confidence,
                )
                logger.debug(
                    "SignalFilter outcome (fill): symbol=%s pnl_pct=%.5f dir=%d conf=%.3f",
                    _sym,
                    _pnl_pct,
                    _direction,
                    _confidence,
                )
            except (ImportError, RuntimeError, AttributeError) as _sf_exc:
                logger.debug("SignalFilter record_outcome failed (non-fatal): %s", _sf_exc)

        except (ImportError, RuntimeError, AttributeError, TypeError) as exc:
            logger.debug("InferenceEngine fill notify failed (non-fatal): %s", exc)

    # ── Utilities ─────────────────────────────────────────────────────────────

    _TERMINAL_ORDER_STATES = frozenset({"cancelled", "canceled", "expired", "filled", "rejected"})

    async def _terminate_partial_remainder(
        self, order_ref: str | None, symbol: str, *, requested: float, filled: float
    ) -> str:
        """Make sure a partial fill's unfilled remainder cannot fill later.

        Returns "terminal", "cancelled" or "unknown". "unknown" also calls the
        risk manager's ``mark_position_state_unknown``, which blocks new entries
        until the venue is reconciled.
        """
        from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

        remainder = requested - filled
        get_order = getattr(self.broker, "get_order", None)
        if order_ref and callable(get_order):
            try:
                order = get_order(order_ref)
                if inspect.isawaitable(order):
                    order = await order
                raw = getattr(order, "status", None) if order is not None else None
                status = str(getattr(raw, "value", raw) or "").strip().lower()
                if status in self._TERMINAL_ORDER_STATES:
                    logger.warning(
                        "TradeExecutor: PARTIAL fill on %s filled=%s of %s; remainder %s is %s at the venue",
                        symbol,
                        filled,
                        requested,
                        remainder,
                        status,
                    )
                    return "terminal"
            except Exception as exc:  # a failed lookup is not a terminal answer
                logger.error("TradeExecutor: get_order(%s) raised %s", order_ref, type(exc).__name__)
        cancel = getattr(self.broker, "cancel_order", None)
        if order_ref and callable(cancel):
            try:
                answer = cancel(order_ref)
                if inspect.isawaitable(answer):
                    answer = await answer
                if interpret_cancel_result(answer) is CancelOutcome.CONFIRMED:
                    logger.warning(
                        "TradeExecutor: PARTIAL fill on %s; remainder %s cancelled (order_id=%s)",
                        symbol,
                        remainder,
                        order_ref,
                    )
                    return "cancelled"
            except Exception as exc:
                logger.error("TradeExecutor: cancel_order(%s) raised %s", order_ref, type(exc).__name__)
        reason = (
            f"partial fill {order_ref} on {symbol}: remainder {remainder} of {requested} "
            "could not be proven terminal or cancelled"
        )
        logger.critical("TradeExecutor: %s -- position state marked UNKNOWN", reason)
        mark_unknown = getattr(self.risk_manager, "mark_position_state_unknown", None)
        if callable(mark_unknown):
            mark_unknown(reason)
        return "unknown"

    async def cancel_all_pending(self) -> list[str]:
        """Cancel all pending orders."""
        cancelled = []
        async with self._lock:
            for order_id in list(self._pending_orders):
                try:
                    from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

                    _cancel_raw = await self.broker.cancel_order(order_id)
                    if interpret_cancel_result(_cancel_raw) is CancelOutcome.CONFIRMED:
                        cancelled.append(order_id)
                        del self._pending_orders[order_id]
                    else:
                        logger.error(
                            "Cancel of %s NOT confirmed (%r) — order kept as pending; reconcile with the broker",
                            order_id,
                            _cancel_raw,
                        )
                except (TimeoutError, RuntimeError, ConnectionError) as exc:
                    logger.error("Error cancelling order %s: %s", order_id, exc)
        return cancelled

    def get_risk_status(self) -> dict[str, Any]:
        """
        Return current risk circuit-breaker state for monitoring.

        Exposed via health endpoints and dashboard widgets.
        """
        streak_cooldown_remaining: float | None = None
        if self._streak_halted_until is not None:
            remaining = self._streak_halted_until - time.monotonic()
            streak_cooldown_remaining = max(0.0, round(remaining / 60, 1))

        return {
            "consecutive_losses": self._consecutive_losses,
            "streak_halt_threshold": STREAK_HALT_LOSSES,
            "streak_halted": (self._streak_halted_until is not None and time.monotonic() < self._streak_halted_until),
            "streak_cooldown_remaining_min": streak_cooldown_remaining,
            "stoploss_guard_paused": self._loss_guard.blocked()[0],
            "stoploss_guard_recent_losses": self._loss_guard.recent_losses(),
            "stoploss_guard_max_losses": STOPLOSS_GUARD_MAX_LOSSES,
            "drawdown_halt_pct": DRAWDOWN_HALT_PCT,
            "max_risk_pct_per_trade": MAX_RISK_PCT_PER_TRADE,
            "trading_halted": getattr(self.risk_manager, "_trading_halted", False),
            "halt_reason": getattr(self.risk_manager, "_halt_reason", None),
        }
