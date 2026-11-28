# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# risk/circuit_breaker.py
"""
Production-grade circuit breaker system with kill switches,
drawdown monitoring, and automated trading halts.
"""

import asyncio

from core.task_handles import spawn
import json
import itertools
import logging
import math
import os
import threading
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any, Protocol

from execution.broker_call import call_broker

logger = logging.getLogger(__name__)


class RedisHashClient(Protocol):
    """Redis hash/expiry operations used by the circuit-breaker state store."""

    def hset(self, name: str, mapping: Mapping[str, Any]) -> Any: ...

    def expire(self, name: str, seconds: int) -> Any: ...

    def hgetall(self, name: str) -> Mapping[Any, Any]: ...


# Number of consecutive monitoring-loop failures (e.g. a broker disconnect that
# makes get_balance() raise every cycle) after which the breaker trips. Fail
# CLOSED: trading must never be left silently unguarded when risk limits cannot
# be evaluated.
_MONITOR_MAX_CONSECUTIVE_FAILURES = int(os.getenv("CB_MONITOR_MAX_FAILURES", "5"))


_HELD_TASKS: set = set()  # strong refs to fire-and-forget tasks; discarded on completion


def _send_circuit_breaker_telegram(reason: str, message: str) -> None:
    """Fire-and-forget Telegram notification for circuit-breaker events.

    Failures are swallowed so circuit-breaker logic is never blocked by a
    notification outage.  Works both inside and outside a running event loop.
    """
    try:
        from notifications import get_alert_engine

        engine = get_alert_engine()
        if engine is None:
            return
        alert_text = f"🚨 CIRCUIT BREAKER [{reason}]: {message}"

        async def _send() -> None:
            await engine.send_alert("critical", alert_text)

        # `spawn`, not a bare create_task: an unreferenced task can be collected
        # before the alert is sent, and a `logger.debug` on failure means a tripped
        # circuit breaker announced itself to nobody. spawn() holds the task, logs at
        # ERROR, and keeps the no-loop fallback this path needs (a breaker can trip
        # from a sync risk check during startup, before the server loop exists).
        spawn(_send(), name=f"cb_alert_{reason}")
    except Exception as exc:  # nosec B110 — notification must never crash risk
        logger.debug("Circuit-breaker Telegram alert suppressed: %s", exc)


class CircuitState(Enum):
    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Trading halted
    HALF_OPEN = "half_open"  # Testing if safe to resume


@dataclass
class RiskLimits:
    """Configurable risk limits with automatic enforcement"""

    # Drawdown limits
    max_daily_drawdown_pct: float = 0.03  # 3% daily max
    max_total_drawdown_pct: float = 0.10  # 10% total max
    max_session_drawdown_pct: float = 0.05  # 5% per session

    # Position limits
    max_position_size_pct: float = 0.02  # 2% per position
    max_correlated_positions: int = 3  # Max positions in correlated assets
    max_total_exposure_pct: float = 0.20  # 20% total exposure

    # Rate limits
    max_orders_per_minute: int = 10
    max_orders_per_hour: int = 100
    max_order_size: float = 100000.0  # Notional value

    # Loss limits
    max_consecutive_losses: int = 5
    max_loss_streak_pct: float = 0.05  # 5% loss over streak

    # Volatility limits
    max_volatility_threshold: float = 0.50  # VIX-like threshold
    halt_on_volatility_spike: bool = True

    # Leverage hard cap — enforced in ExecutionEngine._check_leverage()
    # and in CircuitBreaker.pre_trade_check().  10:1 is the safe default
    # (retail FX brokers allow up to 500:1 which can cause instant account blow-up).
    max_leverage_ratio: float = 10.0

    # Cooldown periods
    circuit_breaker_cooldown_minutes: int = 15
    daily_loss_cooldown_hours: int = 2


class CircuitBreaker:
    """
    Multi-layer circuit breaker with automatic trading halts.

    Features:
    - Real-time P&L monitoring
    - Automatic position flattening on breach
    - Tiered cooldown periods
    - Manual override with audit trail
    - Redis-backed state persistence
    """

    def __init__(self, broker, redis_client: RedisHashClient | None = None, name: str | None = None):
        self.broker = broker
        self.redis = redis_client
        self.limits = RiskLimits()
        # Configured baseline — used to set/restore the half-open position cap
        # idempotently, so repeated open/recover cycles never drift the limit.
        self._original_max_position_size_pct = self.limits.max_position_size_pct

        # State management
        self.state = CircuitState.CLOSED
        self.state_lock = threading.RLock()
        self._manual_override = False
        self._override_reason: str | None = None

        # P&L tracking
        self.daily_pnl = 0.0
        self.total_pnl = 0.0
        self.peak_balance = 0.0
        self.current_drawdown = 0.0  # total drawdown from all-time peak
        self.daily_drawdown = 0.0  # drawdown from today's open balance
        self.session_start_balance = 0.0
        self.day_open_balance = 0.0  # balance at start of current trading day
        self._current_day: int = datetime.now(UTC).day

        # Order tracking
        self.orders_last_minute: deque = deque(maxlen=100)
        self.orders_last_hour: deque = deque(maxlen=1000)
        self.consecutive_losses = 0
        self.loss_streak_amount = 0.0

        # History
        self.breach_history: list[dict] = []
        self.state_changes: list[dict] = []

        # Callbacks
        self.on_breach: Callable | None = None
        self.on_state_change: Callable | None = None

        # Async task
        self._monitoring_task: asyncio.Task | None = None
        self._shutdown = False

        # Initialize
        self._load_state()
        self._initialize_monitoring()

        # Register so the superadmin risk page has a live object to show and
        # act on. get_circuit_breakers() has always documented this; until now
        # nothing outside the test suite ever called register_circuit_breaker,
        # so the registry was empty in production and every operator control
        # fell through to editing a cached JSON blob instead.
        self.name = name or self._unique_name(self._derive_name(broker))
        register_circuit_breaker(self.name, self)

    @staticmethod
    def _derive_name(broker) -> str:
        """Registry key for this breaker, from the broker it guards.

        Only a real string is accepted off the broker: test doubles answer any
        attribute, so a permissive ``getattr`` would key the registry on a
        ``<MagicMock id=…>`` repr.
        """
        for attr in ("broker_name", "name"):
            value = getattr(broker, attr, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return type(broker).__name__

    @staticmethod
    def _unique_name(base: str) -> str:
        """Ensure *base* does not displace an already-registered breaker.

        ``register_circuit_breaker`` overwrites by key, and ``_derive_name``
        falls back to the broker's class name, so two brokers of the same class
        with no ``broker_name`` would map to one entry. A superadmin force-open
        would then halt the survivor and answer ``new_orders_blocked: true``
        while the other breaker kept passing orders — the same "reports success
        without controlling anything" failure this class was just fixed for.
        """
        existing = _registry
        if base not in existing:
            return base
        for suffix in itertools.count(2):
            candidate = f"{base}-{suffix}"
            if candidate not in existing:
                logger.warning(
                    "CircuitBreaker: %r is already registered; this one is %r. "
                    "Pass name= or set broker.broker_name so operators can tell them apart.",
                    base,
                    candidate,
                )
                return candidate
        raise AssertionError("unreachable")  # pragma: no cover

    def _initialize_monitoring(self):
        """Start background monitoring"""
        initial_balance = self.broker.get_balance()
        # Guard: if broker returns 0 (not yet connected), use a sentinel so
        # the first real balance update sets the peak correctly.
        self.peak_balance = initial_balance if initial_balance > 0 else 0.0
        self.session_start_balance = initial_balance
        self.day_open_balance = initial_balance
        self._current_day = datetime.now(UTC).day

        try:
            loop = asyncio.get_running_loop()
            self._monitoring_task = loop.create_task(self._monitoring_loop())
        except RuntimeError:
            # No running event loop — monitoring task will be started
            # explicitly via start_monitoring() when an async context is available.
            self._monitoring_task = None

    async def _monitoring_loop(self):
        """Continuous risk monitoring"""
        consecutive_failures = 0
        while not self._shutdown:
            try:
                await self._check_risk_limits()
                consecutive_failures = 0
                await asyncio.sleep(1)  # Check every second
            except Exception as e:
                consecutive_failures += 1
                logger.error(
                    "Risk monitoring error (%d consecutive): %s",
                    consecutive_failures,
                    e,
                )
                # Fail CLOSED: if risk limits cannot be evaluated for several
                # consecutive cycles, trip the breaker rather than silently
                # leaving trading unguarded.
                if consecutive_failures >= _MONITOR_MAX_CONSECUTIVE_FAILURES:
                    try:
                        await self._trigger_circuit_breaker(
                            "MONITOR_FAILURE",
                            f"Risk monitoring failed {consecutive_failures} "
                            f"consecutive cycles; halting as a safety measure: {e}",
                            severity="CRITICAL",
                        )
                    except Exception as trip_exc:
                        logger.critical(
                            "Failed to trip circuit breaker after monitoring failures: %s",
                            trip_exc,
                        )
                await asyncio.sleep(5)

    async def _check_risk_limits(self):
        """Check all risk limits and trigger circuit breakers if breached"""
        current_balance = self.broker.get_balance()

        # Update P&L tracking
        self.total_pnl = current_balance - self.session_start_balance
        self.daily_pnl = self._calculate_daily_pnl()

        # Day rollover: reset daily anchor at midnight UTC
        today = datetime.now(UTC).day
        if today != self._current_day:
            self.day_open_balance = current_balance
            self._current_day = today
            logger.info("CircuitBreaker: day rollover — day_open_balance=%.2f", self.day_open_balance)

        # Update all-time peak (never decreases)
        self.peak_balance = max(self.peak_balance, current_balance)

        # Total drawdown: from all-time peak.  Guard against peak_balance == 0
        # (broker not yet connected or returned 0 on first call).
        if self.peak_balance > 0:
            self.current_drawdown = (self.peak_balance - current_balance) / self.peak_balance
        else:
            self.current_drawdown = 0.0

        # Daily drawdown: from today's open balance.  Guard against zero anchor.
        if self.day_open_balance > 0:
            self.daily_drawdown = (self.day_open_balance - current_balance) / self.day_open_balance
        else:
            self.daily_drawdown = 0.0

        # Check daily drawdown limit (measured from day-open, not all-time peak)
        if self.daily_drawdown >= self.limits.max_daily_drawdown_pct:
            await self._trigger_circuit_breaker(
                "DAILY_DRAWDOWN",
                f"Daily drawdown limit breached: {self.daily_drawdown:.2%}",
            )
            return

        # Check total drawdown limit (measured from all-time peak)
        if self.current_drawdown >= self.limits.max_total_drawdown_pct:
            await self._trigger_circuit_breaker(
                "TOTAL_DRAWDOWN",
                f"Total drawdown limit breached: {self.current_drawdown:.2%}",
                severity="CRITICAL",
            )
            return

        # Check order rate limits
        now = datetime.now(UTC)
        cutoff_minute = now - timedelta(minutes=1)
        cutoff_hour = now - timedelta(hours=1)

        recent_minute = sum(1 for t in self.orders_last_minute if t > cutoff_minute)
        recent_hour = sum(1 for t in self.orders_last_hour if t > cutoff_hour)

        if recent_minute >= self.limits.max_orders_per_minute:
            await self._trigger_circuit_breaker(
                "ORDER_RATE",
                f"Order rate limit: {recent_minute} orders/minute",
            )
            return

        max_orders_per_hour = getattr(self.limits, "max_orders_per_hour", 100)
        if recent_hour >= max_orders_per_hour:
            await self._trigger_circuit_breaker(
                "ORDER_RATE_HOUR",
                f"Hourly order rate limit: {recent_hour} orders/hour",
            )
            return

        # Check consecutive losses — either condition alone is enough to halt
        if (
            self.consecutive_losses >= self.limits.max_consecutive_losses
            or self.loss_streak_amount >= self.limits.max_loss_streak_pct * self.session_start_balance
        ):
            await self._trigger_circuit_breaker(
                "LOSS_STREAK",
                f"Loss streak: {self.consecutive_losses} trades, ${self.loss_streak_amount:.2f}",
            )
            return

    async def _trigger_circuit_breaker(
        self,
        reason: str,
        message: str,
        severity: str = "HIGH",
    ):
        """Trigger circuit breaker and halt trading"""
        with self.state_lock:
            if self.state == CircuitState.OPEN:
                return  # Already open

            self.state = CircuitState.OPEN

            # Record breach
            breach = {
                "timestamp": datetime.now(UTC).isoformat(),
                "reason": reason,
                "message": message,
                "severity": severity,
                "balance": self.broker.get_balance(),
                "drawdown": self.current_drawdown,
                "daily_pnl": self.daily_pnl,
            }
            self.breach_history.append(breach)
            self._persist_state()

            logger.critical("🚨 CIRCUIT BREAKER TRIGGERED: %s - %s", reason, message)

            # Telegram / notification alert for consecutive-loss and other critical events
            _send_circuit_breaker_telegram(reason, message)

            # Execute kill switch
            await self._execute_kill_switch(reason)

            # Notify
            if self.on_breach:
                try:
                    self.on_breach(breach)
                except Exception as e:
                    logger.error("Breach callback error: %s", e)

            # Schedule recovery attempt
            _t = asyncio.create_task(self._schedule_recovery())
            _HELD_TASKS.add(_t)
            _t.add_done_callback(_HELD_TASKS.discard)

    async def _execute_kill_switch(self, reason: str):
        """
        Emergency position flattening with retry logic.

        Phase 1: Python-level — cancel orders + close positions via broker API.
        Phase 2: Broker-level escalation — if any positions remain after all
                 retries, trigger a broker-native global cancel (e.g. IBKR
                 reqGlobalCancel), capture to Sentry, and page ops via Telegram.
        """
        logger.critical("🔴 EXECUTING KILL SWITCH - CLOSING ALL POSITIONS")

        max_retries = 3
        for attempt in range(max_retries):
            try:
                # S12-04e: `call_broker`, not a bare call. Every BaseBroker
                # method is `async def`, so this used to bind a coroutine —
                # truthy, so the "nothing to close" exit never fired, and
                # iterating it raised TypeError straight into the except-block
                # below. Three retries later the kill switch had closed nothing
                # and reported a partial failure of a mechanism that never ran.
                positions = await call_broker(self.broker.get_positions)
                if not positions:
                    logger.info("No open positions to close")
                    break

                # Cancel all pending orders first
                await call_broker(self.broker.cancel_all_orders)
                await asyncio.sleep(0.5)  # Brief pause

                # Close all positions at market
                for position in positions:
                    try:
                        await call_broker(self.broker.close_position, position, order_type="MARKET")
                        logger.info("Closed position: %s", position)

                    except Exception as e:
                        logger.error("Failed to close position %s: %s", position, e)

                # Verify closure
                await asyncio.sleep(1)
                remaining = await call_broker(self.broker.get_positions)
                if not remaining:
                    logger.info("✅ All positions closed successfully")
                    break
                logger.warning("⚠️ %s positions still open, retrying...", len(remaining))

            except Exception as e:
                logger.error("Kill switch attempt %s failed: %s", attempt + 1, e)

                await asyncio.sleep(1)

        # ── Final verification + broker-level escalation ──────────────────────
        final_positions = await call_broker(self.broker.get_positions)
        if final_positions:
            n_remaining = len(final_positions)
            critical_msg = (
                f"🚨 KILL SWITCH PARTIAL FAILURE: {n_remaining} position(s) remain "
                f"after {max_retries} retries — escalating to broker-level cancel"
            )
            logger.critical(critical_msg)

            # Phase 2a: Broker-native global cancel (IBKR reqGlobalCancel)
            self._broker_level_cancel_all(reason)

            # Phase 2b: Capture to Sentry with full context
            try:
                import sentry_sdk

                sentry_sdk.capture_message(
                    critical_msg,
                    level="fatal",
                    extras={
                        "reason": reason,
                        "remaining_positions": n_remaining,
                        "broker": type(self.broker).__name__,
                    },
                )
            except Exception:  # nosec B110  # noqa: S110
                pass

            # Phase 2c: Send emergency Telegram/notification alert
            self._send_emergency_alert(
                f"Kill switch partial failure: {n_remaining} position(s) remain after "
                f"{max_retries} retries. Broker-level cancel triggered. "
                f"MANUAL INTERVENTION REQUIRED.",
            )

    def _broker_level_cancel_all(self, reason: str) -> None:
        """
        Trigger broker-native emergency cancel-all.

        Supports:
        - IBKR: reqGlobalCancel() cancels ALL orders across all accounts.
        - Generic: Calls broker.cancel_all_orders() as a last resort.

        Failures are logged but never propagated (must not block kill-switch path).
        """
        broker = self.broker
        logger.critical("BROKER-LEVEL CANCEL-ALL triggered. reason=%s broker=%s", reason, type(broker).__name__)

        # IBKR: ib_insync IB.reqGlobalCancel()
        try:
            ib_obj = getattr(broker, "_ib", None)
            if ib_obj is not None and hasattr(ib_obj, "reqGlobalCancel"):
                ib_obj.reqGlobalCancel()
                logger.critical("IBKR reqGlobalCancel() executed.")
                return
        except Exception as exc:  # nosec B110
            logger.error("IBKR reqGlobalCancel failed: %s", exc)

        # Generic fallback: cancel_all_orders()
        try:
            if hasattr(broker, "cancel_all_orders"):
                broker.cancel_all_orders()
                logger.critical("broker.cancel_all_orders() executed as broker-level escalation.")
        except Exception as exc:  # nosec B110
            logger.error("broker.cancel_all_orders() escalation failed: %s", exc)

    async def _schedule_recovery(self):
        """Schedule automatic recovery attempt after cooldown"""
        cooldown = self.limits.circuit_breaker_cooldown_minutes * 60

        logger.info(
            "⏱️ Circuit breaker active. Recovery attempt in %s minutes", self.limits.circuit_breaker_cooldown_minutes
        )

        await asyncio.sleep(cooldown)

        with self.state_lock:
            if self._manual_override:
                logger.info("Manual override active, skipping auto-recovery")
                return

            self.state = CircuitState.HALF_OPEN
            logger.info(
                "🟡 Circuit breaker entering HALF_OPEN state - testing with reduced size",
            )

            # Reduce position sizes for testing. Set from the configured
            # baseline (not the current value) so re-entering HALF_OPEN after a
            # failed recovery does not compound the reduction.
            self.limits.max_position_size_pct = self._original_max_position_size_pct * 0.5

            # Schedule full recovery check
            _t = asyncio.create_task(self._check_recovery())
            _HELD_TASKS.add(_t)
            _t.add_done_callback(_HELD_TASKS.discard)

    async def _check_recovery(self):
        """Check if conditions allow full recovery"""
        await asyncio.sleep(300)  # 5 minutes in half-open state

        with self.state_lock:
            if self.state != CircuitState.HALF_OPEN:
                return

            # Check if daily drawdown has recovered below 50% of the daily limit
            if self.daily_drawdown < self.limits.max_daily_drawdown_pct * 0.5:
                self.state = CircuitState.CLOSED
                # Restore the exact configured baseline (idempotent) rather than
                # arithmetically doubling, which drifts over repeated cycles.
                self.limits.max_position_size_pct = self._original_max_position_size_pct
                logger.info("🟢 Circuit breaker CLOSED - normal trading resumed")
                self._persist_state()
            else:
                # Re-open circuit
                self.state = CircuitState.OPEN
                logger.warning("🔴 Recovery failed - circuit breaker re-opened")
                _t = asyncio.create_task(self._schedule_recovery())
                _HELD_TASKS.add(_t)
                _t.add_done_callback(_HELD_TASKS.discard)

    def pre_trade_check(self, order: dict) -> tuple[bool, str | None]:
        """
        Pre-trade risk check. Call this before every order.
        Returns: (allowed: bool, reason: Optional[str])
        """
        with self.state_lock:
            if self.state == CircuitState.OPEN:
                return False, f"Circuit breaker OPEN: {self._get_last_breach_reason()}"

            # Fresh balance read — reused for the inline drawdown and exposure
            # checks below. Fail CLOSED if it cannot be read.
            try:
                balance = self.broker.get_balance()
            except Exception as exc:
                logger.error("pre_trade_check: get_balance failed; rejecting (fail-closed): %s", exc)
                return False, "cannot verify account balance"
            if balance is None or not math.isfinite(balance) or balance <= 0:
                return False, "invalid account balance"

            symbol = order.get("symbol")
            if not isinstance(symbol, str) or not symbol.strip():
                return False, "order symbol is missing or invalid"

            # Inline drawdown check: the async monitor only samples ~1/s, so an
            # order arriving between ticks could otherwise slip past a fresh
            # breach that has not yet tripped the breaker.
            if self.peak_balance > 0:
                total_dd = (self.peak_balance - balance) / self.peak_balance
                if total_dd >= self.limits.max_total_drawdown_pct:
                    return (
                        False,
                        f"Total drawdown {total_dd:.2%} >= limit {self.limits.max_total_drawdown_pct:.2%}",
                    )
            if self.day_open_balance > 0:
                daily_dd = (self.day_open_balance - balance) / self.day_open_balance
                if daily_dd >= self.limits.max_daily_drawdown_pct:
                    return (
                        False,
                        f"Daily drawdown {daily_dd:.2%} >= limit {self.limits.max_daily_drawdown_pct:.2%}",
                    )

            # Check order size
            notional = order.get("size", 0) * order.get("price", 0)
            if notional > self.limits.max_order_size:
                return (
                    False,
                    f"Order size ${notional:,.2f} exceeds limit ${self.limits.max_order_size:,.2f}",
                )

            # Check exposure
            current_exposure = self._calculate_total_exposure()
            new_exposure = current_exposure + notional
            max_exposure = balance * self.limits.max_total_exposure_pct

            if new_exposure > max_exposure:
                return (
                    False,
                    f"Exposure limit would be breached: {new_exposure / max_exposure:.1%}",
                )

            # Check correlation
            if self._would_breach_correlation_limit(symbol):
                return False, f"Correlation limit would be breached for {symbol}"

            # Record order for rate limiting
            now = datetime.now(UTC)
            self.orders_last_minute.append(now)
            self.orders_last_hour.append(now)

            # In half-open state, reduce size
            if self.state == CircuitState.HALF_OPEN:
                order["size"] = order.get("size", 0) * 0.5
                logger.info("Half-open state: reduced order size by 50%%")

            return True, None

    def update_trade_result(self, pnl: float):
        """Update risk state after trade completion"""
        if pnl < 0:
            self.consecutive_losses += 1
            self.loss_streak_amount += abs(pnl)
        else:
            self.consecutive_losses = 0
            self.loss_streak_amount = 0.0

        self._persist_state()

    def manual_override(self, enable: bool, reason: str, authorized_by: str):
        """Manual override with full audit trail"""
        with self.state_lock:
            self._manual_override = enable
            self._override_reason = reason if enable else None

            action = "ENABLED" if enable else "DISABLED"
            logger.critical("🔧 MANUAL OVERRIDE %s by %s: %s", action, authorized_by, reason)

            audit_record = {
                "timestamp": datetime.now(UTC).isoformat(),
                "action": f"MANUAL_OVERRIDE_{action}",
                "authorized_by": authorized_by,
                "reason": reason,
                "state_before": self.state.value,
                "balance": self.broker.get_balance(),
            }
            self.state_changes.append(audit_record)
            self._persist_state()

            if not enable:
                # Re-evaluate state
                self._spawn(self._check_risk_limits())

    @staticmethod
    def _spawn(coro) -> None:
        """Schedule *coro* if a loop is running, otherwise close it cleanly.

        These controls are reachable from an async request handler and from a
        synchronous operator script alike. ``asyncio.create_task`` raises
        ``RuntimeError`` outside a running loop, and an un-awaited coroutine
        emits a "never awaited" warning, so neither is left to chance.
        """
        try:
            task = asyncio.create_task(coro)
        except RuntimeError:
            coro.close()
            logger.warning(
                "circuit breaker: no running event loop, skipping deferred re-evaluation; "
                "state remains as set (fail-closed)"
            )
            return
        _HELD_TASKS.add(task)
        task.add_done_callback(_HELD_TASKS.discard)

    # ── Operator controls ────────────────────────────────────────────────────
    #
    # Both are reached from POST /superadmin/risk/circuit-breakers/{name}/…
    #
    # The state model these build on:
    #   * ``pre_trade_check`` rejects every order while ``state is OPEN``, so
    #     tripping the state is what halts trading.
    #   * ``_schedule_recovery`` returns early while ``_manual_override`` is
    #     set, so the override is what keeps a breaker open rather than letting
    #     it heal on the cooldown timer.

    def force_open(self, reason: str, authorized_by: str) -> None:
        """Halt trading now and hold the breaker open until a human resets it.

        Trips the state to OPEN and sets the manual override so the cooldown
        timer cannot walk it back to HALF_OPEN on its own.

        This stops *new* orders. It deliberately does not flatten open positions
        or cancel resting orders — that is the kill switch's job
        (``kill_switch.activate``), and quietly closing a book from a button
        labelled "force open" would be a surprising amount of money to move.
        """
        with self.state_lock:
            state_before = self.state.value
            self.state = CircuitState.OPEN
            self._manual_override = True
            self._override_reason = reason

            logger.critical(
                "🔴 CIRCUIT BREAKER FORCE-OPENED by %s: %s (was %s)",
                authorized_by,
                reason,
                state_before,
            )
            self.state_changes.append(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "action": "MANUAL_FORCE_OPEN",
                    "authorized_by": authorized_by,
                    "reason": reason,
                    "state_before": state_before,
                    "state_after": self.state.value,
                }
            )
            # Record the breach too, not just the state change: it is
            # breach_history that pre_trade_check quotes back when it rejects an
            # order, so without this every rejected order reads
            # "Circuit breaker OPEN: Unknown" and the trader has no idea a human
            # halted it deliberately.
            self.breach_history.append(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "reason": f"MANUAL_HALT by {authorized_by}: {reason}",
                    "message": reason,
                    "severity": "HIGH",
                    "manual": True,
                }
            )
            self._persist_state()

    def reset(self, reason: str, authorized_by: str) -> None:
        """Lift the operator's hold and let the risk state decide from here.

        Reset clears the manual override and re-enters the normal recovery
        path: OPEN → HALF_OPEN after the cooldown → CLOSED only once the daily
        drawdown is back under half the limit.

        It does **not** force the state to CLOSED. An operator clicking reset
        during a live drawdown breach would otherwise resume trading straight
        through the limit the breaker exists to enforce, and the next tick of
        ``_check_risk_limits`` would simply trip it again — after orders had
        already gone out.
        """
        with self.state_lock:
            state_before = self.state.value
            self._manual_override = False
            self._override_reason = None

            logger.critical(
                "🔧 CIRCUIT BREAKER RESET by %s: %s (state %s, recovery re-armed)",
                authorized_by,
                reason,
                state_before,
            )
            self.state_changes.append(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "action": "MANUAL_RESET",
                    "authorized_by": authorized_by,
                    "reason": reason,
                    "state_before": state_before,
                    "state_after": self.state.value,
                }
            )
            self._persist_state()

            if self.state == CircuitState.OPEN:
                # Re-arm the cooldown that force_open suppressed.
                self._spawn(self._schedule_recovery())
            else:
                self._spawn(self._check_risk_limits())

    def _persist_state(self):
        """Persist state to Redis for recovery"""
        if self.redis:
            state_data = {
                "state": self.state.value,
                "daily_pnl": self.daily_pnl,
                "peak_balance": self.peak_balance,
                "day_open_balance": self.day_open_balance,
                "current_day": self._current_day,
                "consecutive_losses": self.consecutive_losses,
                "breach_history": json.dumps(self.breach_history[-10:]),  # Last 10
                "timestamp": datetime.now(UTC).isoformat(),
            }
            try:
                self.redis.hset("circuit_breaker:state", mapping=state_data)
                self.redis.expire("circuit_breaker:state", 86400)  # 24h TTL
            except Exception as e:
                logger.error("Failed to persist state: %s", e)

    def _load_state(self):
        """Load previous state from Redis"""
        if not self.redis:
            return

        try:
            data = self.redis.hgetall("circuit_breaker:state")
            if data:
                self.daily_pnl = float(data.get(b"daily_pnl", 0))
                self.peak_balance = float(data.get(b"peak_balance", 0))
                self.consecutive_losses = int(data.get(b"consecutive_losses", 0))
                # Restore day_open_balance only when the persisted day matches today.
                # If the process restarted on a new day, the anchor must be reset
                # to the current balance (done in _initialize_monitoring).
                persisted_day = int(data.get(b"current_day", 0))
                today = datetime.now(UTC).day
                if persisted_day == today:
                    self.day_open_balance = float(data.get(b"day_open_balance", 0))
                    self._current_day = today
                logger.info("Loaded previous risk state from Redis")
        except Exception as e:
            logger.error("Failed to load state: %s", e)

    def _calculate_daily_pnl(self) -> float:
        """Calculate today's P&L"""
        # Implementation depends on broker API
        return self.broker.get_daily_pnl() if hasattr(self.broker, "get_daily_pnl") else 0.0

    def _calculate_total_exposure(self) -> float:
        """Calculate current total exposure"""
        positions = self.broker.get_positions()
        return sum(p.get("notional", 0) for p in positions)

    def _would_breach_correlation_limit(self, symbol: str) -> bool:
        """Check if adding this symbol would breach correlation limits"""
        # Simplified - implement actual correlation matrix check
        positions = self.broker.get_positions()
        correlated_count = sum(1 for p in positions if self._is_correlated(p["symbol"], symbol))
        return correlated_count >= self.limits.max_correlated_positions

    def _is_correlated(self, sym1: str, sym2: str) -> bool:
        """Check if two symbols are correlated"""
        # Implement actual correlation logic (e.g., EUR/USD and GBP/USD)
        correlated_groups = [
            {"EUR/USD", "GBP/USD", "AUD/USD", "NZD/USD"},  # USD pairs
            {"XAU/USD", "XAG/USD"},  # Metals
            {"US30", "US500", "USTEC"},  # Indices
        ]
        return any(sym1 in group and sym2 in group for group in correlated_groups)

    def _get_last_breach_reason(self) -> str:
        """Get reason for last breach"""
        if self.breach_history:
            return self.breach_history[-1].get("reason", "Unknown")
        return "Unknown"

    def _send_emergency_alert(self, message: str):
        """Send emergency notification through all channels"""
        logger.critical("EMERGENCY ALERT: %s", message)

        # Implement actual notification (SMS, phone call, etc.)

    def get_status(self) -> dict:
        """Get current circuit breaker status"""
        with self.state_lock:
            return {
                "state": self.state.value,
                "total_drawdown": self.current_drawdown,
                "daily_drawdown": self.daily_drawdown,
                "daily_pnl": self.daily_pnl,
                "peak_balance": self.peak_balance,
                "day_open_balance": self.day_open_balance,
                "consecutive_losses": self.consecutive_losses,
                "open_positions": len(self.broker.get_positions()),
                "manual_override": self._manual_override,
                "last_breach": self.breach_history[-1] if self.breach_history else None,
                "limits": {
                    "max_daily_dd": self.limits.max_daily_drawdown_pct,
                    "max_total_dd": self.limits.max_total_drawdown_pct,
                    "max_position": self.limits.max_position_size_pct,
                },
            }

    def shutdown(self):
        """Graceful shutdown"""
        self._shutdown = True
        if self._monitoring_task:
            self._monitoring_task.cancel()
        self._persist_state()


# ── Registry of active CircuitBreaker instances ──────────────────────────────
_registry: dict[str, "CircuitBreaker"] = {}


def get_circuit_breakers() -> dict[str, "CircuitBreaker"]:
    """Return the global registry of all active CircuitBreaker instances.

    Entries are added when a CircuitBreaker is constructed with a named broker.

    Returns:
        Mapping of broker-identifier → CircuitBreaker instance.
    """
    return _registry


def register_circuit_breaker(name: str, cb: "CircuitBreaker") -> None:
    """Register a CircuitBreaker under *name* in the global registry.

    Args:
        name: Unique identifier for this breaker (usually the broker name).
        cb:   The CircuitBreaker instance to register.
    """
    _registry[name] = cb
