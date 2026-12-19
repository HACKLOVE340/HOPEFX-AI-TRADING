# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
execution/engine.py

Production execution engine — wires broker manager, pre-trade gate,
OMS, position tracker, kill switch, and circuit breakers into a single
async entry point.

Latency target: <50ms end-to-end (signal → broker ACK).
All operations are instrumented with monotonic timestamps.

Design invariants:
- Kill switch checked at engine level (belt-and-suspenders after gate)
- Every exception is logged + Sentry captured — no silent failures
- Circuit breaker: opens after 3 consecutive broker errors in 60s window
- Order state persisted to Redis (via execution/redis_state.py) for crash recovery
- TCA (Transaction Cost Analysis) recorded for every fill
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import math
import os
import time
import traceback
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any

from execution.broker_call import call_broker

# ── Live-mode safety constants ─────────────────────────────────────────────────
# Set LIVE_MODE_CONFIRMED=true in the environment to enable live order execution.
# Without this flag, any broker that is NOT paper trading will refuse to execute.
_LIVE_MODE_CONFIRMED: bool = os.getenv("LIVE_MODE_CONFIRMED", "false").lower() == "true"

# ── Maximum leverage ratio (notional / account equity) ─────────────────────────
_MAX_LEVERAGE_RATIO: float = float(os.getenv("MAX_LEVERAGE_RATIO", "10.0"))

# ── Minimum margin buffer before any order is submitted ─────────────────────────
# Require at least this ratio of free margin to used margin (200% = 2.0).
_MIN_MARGIN_BUFFER: float = float(os.getenv("MIN_MARGIN_BUFFER", "2.0"))

logger = logging.getLogger(__name__)

# Observability — make silent failures visible. Falls back to a no-op context
# manager if the harness isn't present, so the engine never depends on it.
try:
    from hopefx_observability import observe
except Exception:  # harness is optional
    from contextlib import contextmanager as _cm

    @_cm
    def observe(_label, *, fatal=False, **_ctx):  # type: ignore[misc]
        try:
            yield
        except Exception:
            if fatal:
                raise
            logger.warning("silent failure in %s", _label, exc_info=True)


# Optional Sentry
try:
    import sentry_sdk

    _SENTRY = True
except ImportError:
    _SENTRY = False


# ---------------------------------------------------------------------------
# No-op OTel context manager (used when opentelemetry-sdk is not installed)
# ---------------------------------------------------------------------------


class _NullSpanCtx:
    """Minimal no-op context manager used when OTel tracing is unavailable.

    Implements the same interface used in ``execute()`` so all span code paths
    degrade gracefully without branching everywhere.
    """

    def set_attribute(self, *_: Any, **__: Any) -> None:
        pass

    def add_event(self, *_: Any, **__: Any) -> None:
        pass

    def __enter__(self) -> _NullSpanCtx:
        return self

    def __exit__(self, *_: Any) -> None:
        pass


# Module-level tracer cache.  Loaded once on first execute() call to avoid
# repeated import+try/except overhead on the hot order path.
# None  → not yet resolved.
# False → api.tracing unavailable (permanent, stop retrying).
# Any other value → the live tracer object.
_module_tracer: Any = None


def _get_module_tracer() -> Any:
    """Return the cached module-level OTel tracer (or _NullSpanCtx factory)."""
    global _module_tracer
    if _module_tracer is None:
        try:
            from api.tracing import get_tracer as _get_tracer

            _module_tracer = _get_tracer("hopefx.execution")
        except (ImportError, RuntimeError):
            _module_tracer = False  # permanent failure sentinel
    return _module_tracer if _module_tracer else None


class ExecutionStatus(Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    FILLED = "filled"
    PARTIAL = "partial"
    REJECTED = "rejected"
    BLOCKED = "blocked"  # blocked by pre-trade gate or kill switch
    ERROR = "error"
    # The order may have reached the venue: an exception after the send, or a
    # fill report without fill details. Never a refusal; reconcile before retry.
    UNKNOWN = "unknown"


@dataclass
class ExecutionRequest:
    """Inbound execution request from strategy/signal layer."""

    symbol: str
    side: str  # "BUY" | "SELL"
    quantity: float
    order_type: str = "MARKET"  # "MARKET" | "LIMIT" | "STOP"
    price: float | None = None
    stop_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy_id: str = "unknown"
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:16])
    metadata: dict[str, Any] = field(default_factory=dict)
    #: The durable risk decision that authorised this order, and its token.
    #:
    #: These existed nowhere on the request, so the `finance.risk_enforcement`
    #: decision could not reach the engine even in principle: there was no field
    #: to carry it. Empty means "this order names no decision", which is what an
    #: unwired engine produces and what `_require_durable_authorisation` refuses
    #: when enforcement is configured. A default is deliberately NOT generated:
    #: inventing an id here would fabricate the very evidence being checked.
    decision_id: str = ""
    approval_token: str = field(default="", repr=False)
    #: The account the decision was issued against, when known.
    account_id: str = ""
    #: Opaque paper-account scope, independently checked against the broker.
    broker_account_scope: str = ""

    def __post_init__(self) -> None:
        if self.side not in ("BUY", "SELL"):
            raise ValueError(f"side must be 'BUY' or 'SELL', got {self.side!r}")

        def require_positive_finite(name: str, value: Any) -> None:
            try:
                valid = not isinstance(value, bool) and math.isfinite(value) and value > 0
            except (TypeError, ValueError, OverflowError):
                valid = False
            if not valid:
                raise ValueError(f"{name} must be > 0 and finite")

        require_positive_finite("quantity", self.quantity)
        if self.order_type not in ("MARKET", "LIMIT", "STOP"):
            raise ValueError(f"order_type must be MARKET/LIMIT/STOP, got {self.order_type!r}")
        if self.order_type == "LIMIT" and self.price is None:
            raise ValueError("price required for LIMIT orders")
        if self.order_type == "STOP" and self.stop_price is None:
            raise ValueError("stop_price required for STOP orders")
        if self.price is not None:
            require_positive_finite("price", self.price)
        if self.stop_price is not None:
            require_positive_finite("stop_price", self.stop_price)


@dataclass
class ExecutionReport:
    """Result of an execution attempt."""

    request_id: str
    status: ExecutionStatus
    order_id: str | None = None
    filled_quantity: float = 0.0
    average_price: float = 0.0
    commission: float = 0.0
    latency_ms: float = 0.0
    message: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        # SUBMITTED is treated as success: async and paper-trading brokers return
        # SUBMITTED when the order is accepted by the broker without waiting for
        # an exchange fill acknowledgement.  Excluding it would make the circuit
        # breaker never record a success for the paper-trading path and would
        # prevent the signal→order callback chain from firing.
        return self.status in (
            ExecutionStatus.FILLED,
            ExecutionStatus.PARTIAL,
            ExecutionStatus.SUBMITTED,
        )


# ---------------------------------------------------------------------------
# Engine-level circuit breaker
# ---------------------------------------------------------------------------


class EngineCircuitBreaker:
    """
    Opens after `max_failures` consecutive broker errors within `window_sec`.
    When open, all order submissions are rejected immediately.
    Resets after `reset_sec` seconds with no new orders.
    """

    def __init__(
        self,
        max_failures: int = 3,
        window_sec: float = 60.0,
        reset_sec: float = 120.0,
    ) -> None:
        self._max_failures = max_failures
        self._window_sec = window_sec
        self._reset_sec = reset_sec
        self._failures: list[float] = []  # monotonic timestamps of failures
        self._open = False
        self._opened_at: float | None = None
        self._lock = asyncio.Lock()

    async def record_failure(self) -> None:
        async with self._lock:
            now = time.monotonic()
            # Prune failures outside window
            self._failures = [t for t in self._failures if now - t < self._window_sec]
            self._failures.append(now)
            if len(self._failures) >= self._max_failures and not self._open:
                self._open = True
                self._opened_at = now
                logger.critical(
                    "ENGINE CIRCUIT BREAKER OPEN: %d failures in %.0fs window.",
                    len(self._failures),
                    self._window_sec,
                )
                if _SENTRY:
                    try:
                        sentry_sdk.capture_message(
                            f"Execution engine circuit breaker opened: "
                            f"{len(self._failures)} failures in {self._window_sec}s",
                            level="critical",
                        )
                    except (RuntimeError, AttributeError) as _exc:
                        logger.debug("Suppressed exception: %s", _exc)

    async def record_success(self) -> None:
        async with self._lock:
            if self._open:
                logger.info("ENGINE CIRCUIT BREAKER: success recorded, resetting.")
            self._failures.clear()
            self._open = False
            self._opened_at = None

    async def check(self) -> None:
        """Raise RuntimeError if circuit is open."""
        async with self._lock:
            if not self._open:
                return
            if self._opened_at is None:
                logger.error("EngineCircuitBreaker: _open=True but _opened_at=None — forcing close")
                self._open = False
                return
            elapsed = time.monotonic() - self._opened_at
            if elapsed >= self._reset_sec:
                logger.info(
                    "ENGINE CIRCUIT BREAKER: auto-reset after %.0fs.",
                    elapsed,
                )
                self._open = False
                self._opened_at = None
                return
            raise RuntimeError(
                f"Execution engine circuit breaker is OPEN "
                f"({len(self._failures)} failures in {self._window_sec}s window). "
                f"Auto-reset in {self._reset_sec - elapsed:.0f}s.",
            )

    @property
    def is_open(self) -> bool:
        return self._open


# ---------------------------------------------------------------------------
# Execution Engine
# ---------------------------------------------------------------------------


class ExecutionEngine:
    """
    Production async execution engine.

    Wires together:
    - BrokerManager (order routing)
    - PreTradeGate (risk checks)
    - OMS (order lifecycle)
    - PositionTracker (position state)
    - KillSwitch (emergency halt)
    - EngineCircuitBreaker (consecutive failure protection)
    - Redis state persistence (crash recovery)
    - TCA recording

    Usage:
        engine = ExecutionEngine(broker_manager, risk_manager, kill_switch)
        await engine.start()
        report = await engine.execute(ExecutionRequest(...))
        await engine.stop()
    """

    def __init__(
        self,
        broker_manager: Any,
        risk_manager: Any,
        kill_switch: Any = None,
        redis_client: Any = None,
        tca_recorder: Any = None,
        max_latency_ms: float = 50.0,
        position_manager: Any = None,
        risk_authorizer: Any = None,
    ) -> None:
        self._broker = broker_manager
        self._risk = risk_manager
        self._risk_authorizer = risk_authorizer
        # Durable SQL journal of intents and fills (EXEC-004/004e/007). None means
        # "use the process default", resolved on first use.
        self._execution_journal: Any = None
        # Default to the process-wide kill-switch singleton when a caller does
        # not inject one. Without this, callers that omit kill_switch (e.g. the
        # standalone engine) leave self._kill_switch = None and the pre-submit
        # guard at _check_pre_submission_guards becomes a silent no-op.
        self._kill_switch = kill_switch
        if self._kill_switch is None:
            try:
                from kill_switch import kill_switch as _ks_singleton

                self._kill_switch = _ks_singleton
            except Exception:  # pragma: no cover - import should never fail
                self._kill_switch = None
        self._redis = redis_client
        self._tca = tca_recorder
        self._max_latency_ms = max_latency_ms
        self._position_manager = position_manager

        self._circuit_breaker = EngineCircuitBreaker(
            max_failures=3,
            window_sec=60.0,
            reset_sec=120.0,
        )

        # Execution callbacks (e.g. for strategy feedback)
        self._on_fill_callbacks: list[Callable[[ExecutionReport], None]] = []

        # Metrics
        self._total_orders = 0
        self._total_fills = 0
        self._total_blocks = 0
        self._total_errors = 0
        self._latencies_ms: deque[float] = deque(maxlen=100)  # rolling 100, O(1) append/evict

        self._running = False
        self._lock = asyncio.Lock()
        # Dedicated counter lock — keeps metric mutations off the general _lock
        # so lifecycle operations (start/stop) never contend with hot-path counters.
        self._counter_lock = asyncio.Lock()

        # Tick feed integration — last validated tick per symbol
        # Updated by TickFeedManager bridge via update_last_tick()
        self._last_ticks: dict[str, Any] = {}

        # SL/TP monitor — started in start(), stopped in stop()
        self._sltp_monitor: Any = None

        # Self-trade prevention singleton — lazy-initialised on first order
        self._stp: Any = None

        logger.info(
            "ExecutionEngine initialised | max_latency=%.0fms",
            max_latency_ms,
        )

        # Warn loudly if live trading is enabled without LIVE_MODE_CONFIRMED
        self._live_mode_confirmed = _LIVE_MODE_CONFIRMED
        if not self._live_mode_confirmed:
            logger.info(
                "ExecutionEngine: LIVE_MODE_CONFIRMED not set — "
                "live broker orders will be BLOCKED. "
                "Set LIVE_MODE_CONFIRMED=true to enable live trading."
            )

    # ------------------------------------------------------------------
    # Thread-safe counter helpers
    # All mutations go through _counter_lock so reads in get_metrics_async()
    # see a consistent snapshot and never race with concurrent increments.
    # ------------------------------------------------------------------

    async def _inc_orders(self) -> None:
        async with self._counter_lock:
            self._total_orders += 1

    async def _inc_fills(self) -> None:
        async with self._counter_lock:
            self._total_fills += 1

    async def _inc_blocks(self) -> None:
        async with self._counter_lock:
            self._total_blocks += 1

    async def _inc_errors(self) -> None:
        async with self._counter_lock:
            self._total_errors += 1

    async def _append_latency(self, latency_ms: float) -> None:
        async with self._counter_lock:
            self._latencies_ms.append(latency_ms)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the execution engine and background safety monitors."""
        self._running = True

        # Start SL/TP monitor (prevents unlimited loss on open positions)
        if self._position_manager is not None:
            try:
                from execution.sl_tp_monitor import SLTPMonitor

                self._sltp_monitor = SLTPMonitor(
                    position_manager=self._position_manager,
                    broker=self._broker,
                    tick_cache=self._last_ticks,
                )
                await self._sltp_monitor.start()
                logger.info("ExecutionEngine: SL/TP monitor started.")
            except Exception as exc:
                logger.error("ExecutionEngine: could not start SL/TP monitor: %s", exc)

        logger.info("ExecutionEngine started.")

    async def stop(self) -> None:
        """Stop the execution engine and all background tasks gracefully."""
        self._running = False

        if self._sltp_monitor is not None:
            try:
                await self._sltp_monitor.stop()
            except Exception as exc:
                logger.error("ExecutionEngine: error stopping SL/TP monitor: %s", exc)
            self._sltp_monitor = None

        logger.info("ExecutionEngine stopped.")

    def add_fill_callback(self, callback: Callable[[ExecutionReport], None]) -> None:
        """Register a callback invoked on every fill."""
        self._on_fill_callbacks.append(callback)

    def update_last_tick(self, symbol: str, tick: Any) -> None:
        """
        Update the last validated tick for a symbol.

        Called by the TickFeedManager bridge on every validated tick so the
        execution engine always has the freshest bid/ask for MARKET order pricing.
        This eliminates the need to call the broker REST API for the current price
        on every order — reducing execution latency by 20–80ms.

        Also feeds the spread monitor to maintain a rolling reference baseline.
        Validates the tick through the LiveTradingGuard to reject future-dated
        or stale ticks before they can influence order pricing.
        """
        # The cache supplies order prices: a refusal or broken guard must not
        # admit the new tick or leave an old price looking current.
        try:
            from risk.lookahead_guard import live_guard

            live_guard.validate_tick(tick, symbol=symbol)
        except Exception:
            self._last_ticks.pop(symbol, None)
            logger.warning("ExecutionEngine: tick not validated for %s; cache cleared", symbol, exc_info=True)
            return

        self._last_ticks[symbol] = tick
        # Feed spread monitor for real-time spike detection (non-fatal, now visible)
        with observe("execution: spread_monitor.on_tick", symbol=symbol):
            from execution.spread_monitor import get_spread_monitor

            get_spread_monitor().on_tick_obj(symbol, tick)

    def get_last_tick(self, symbol: str) -> Any | None:
        """Return the most recent validated tick for a symbol, or None."""
        return self._last_ticks.get(symbol)

    def get_tick_feed_status(self) -> dict[str, Any]:
        """Return tick feed status for health checks."""
        return {
            "symbols_with_ticks": list(self._last_ticks.keys()),
            "tick_count": len(self._last_ticks),
            "last_ticks": {
                sym: {
                    "mid": round(tick.mid, 5),
                    "timestamp": tick.timestamp.isoformat(),
                    "source": tick.source,
                }
                for sym, tick in self._last_ticks.items()
                if hasattr(tick, "mid")
            },
        }

    # ------------------------------------------------------------------
    # Main execution path
    # ------------------------------------------------------------------

    async def execute(self, request: ExecutionRequest) -> ExecutionReport:
        """
        Execute a trading request end-to-end.

        Flow:
          1. Data-layer safety check + price enrichment
          2. Kill-switch / engine-stopped / circuit-breaker guards
          3. Pre-trade gate (risk checks)
          4. Algo routing (TWAP/VWAP/Iceberg for large orders)
          5. Sharpe circuit-breaker model gate
          6. TCA signal-price capture
          7. Broker submission
          8. Post-fill processing (Redis, TCA fill, callbacks, Sharpe record)

        Returns ExecutionReport — never raises.
        """
        # ── OTel instrumentation — use module-level cached tracer ─────────────
        _tracer = _get_module_tracer()

        _root_span_ctx = _tracer.start_as_current_span("execution.execute") if _tracer is not None else _NullSpanCtx()

        with _root_span_ctx as _root_span:
            # Attach request attributes to the root span
            try:
                _root_span.set_attribute("symbol", request.symbol)
                _root_span.set_attribute("side", request.side)
                _root_span.set_attribute("quantity", request.quantity)
                _root_span.set_attribute("strategy_id", request.strategy_id)
                _root_span.set_attribute("request_id", request.request_id)
                _root_span.set_attribute("order_type", request.order_type)
            except (TypeError, ValueError, AttributeError) as _span_exc:
                logger.debug("OTel span error in %s: %s", __name__, _span_exc)

            t0 = time.monotonic()
            await self._inc_orders()

            # Requests are mutable after construction. Validate again before
            # enrichment, gates, or submission even when durable decisions
            # are not enabled.
            try:
                ExecutionRequest.__post_init__(request)
            except (TypeError, ValueError, OverflowError) as exc:
                await self._inc_blocks()
                return self._blocked_report(request, f"[INVALID_REQUEST] {exc}", t0)

            _enriched = await self._enrich_price_from_data_layer(request, t0)
            if isinstance(_enriched, ExecutionReport):
                try:
                    _root_span.add_event("data_layer.blocked", {"reason": _enriched.message})
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                return _enriched  # data-layer block
            request = _enriched

            request = self._enrich_price_from_tick_feed(request)

            block = await self._check_pre_submission_guards(request, t0)
            if block is not None:
                try:
                    is_ks = "[KILL_SWITCH]" in block.message
                    _root_span.add_event(
                        "kill_switch.active" if is_ks else "engine.stopped",
                        {"reason": block.message},
                    )
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                return block

            request = await self._authorize_paper_request_if_configured(request, t0)
            if isinstance(request, ExecutionReport):
                return request

            # ── pre_trade_gate child span ─────────────────────────────────
            _gate_ctx = (
                _tracer.start_as_current_span("execution.pre_trade_gate") if _tracer is not None else _NullSpanCtx()
            )
            with _gate_ctx as _gate_span:
                try:
                    _gate_span.set_attribute("symbol", request.symbol)
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                block = await self._check_pre_trade_gate(request, t0)
                if block is not None:
                    try:
                        is_cb = "[CIRCUIT_BREAKER]" in block.message
                        _gate_span.add_event(
                            "circuit_breaker.open" if is_cb else "gate.blocked",
                            {"reason": block.message},
                        )
                        _root_span.add_event(
                            "circuit_breaker.open" if is_cb else "gate.blocked",
                            {"reason": block.message},
                        )
                    except (TypeError, ValueError, AttributeError) as _span_exc:
                        logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                    return block
                try:
                    _gate_span.add_event("gate.passed")
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)

            algo_report = await self._try_algo_routing(request, t0)
            if algo_report is not None:
                try:
                    _root_span.add_event("algo.routed", {"algo_id": str(algo_report.metadata.get("algo_id", ""))})
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                return algo_report

            block = await self._check_sharpe_circuit_breaker(request, t0)
            if block is not None:
                try:
                    _root_span.add_event("sharpe_circuit_breaker.open", {"reason": block.message})
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)
                return block

            self._record_tca_signal_price(request)

            # ── broker_submit child span ──────────────────────────────────
            _broker_ctx = (
                _tracer.start_as_current_span("execution.broker_submit") if _tracer is not None else _NullSpanCtx()
            )
            with _broker_ctx as _broker_span:
                try:
                    _broker_span.set_attribute("symbol", request.symbol)
                    _broker_span.set_attribute("side", request.side)
                    _broker_span.set_attribute("quantity", request.quantity)
                except (TypeError, ValueError, AttributeError) as _span_exc:
                    logger.debug("OTel span error in %s: %s", __name__, _span_exc)

                report = await self._submit_and_process(request, t0)

                # ── post_fill child span ──────────────────────────────────
                _fill_ctx = (
                    _tracer.start_as_current_span("execution.post_fill") if _tracer is not None else _NullSpanCtx()
                )
                with _fill_ctx as _fill_span:
                    try:
                        if report.status == ExecutionStatus.SUBMITTED:
                            _fill_span.add_event("order.submitted", {"order_id": str(report.order_id or "")})
                            _root_span.add_event("order.submitted", {"order_id": str(report.order_id or "")})
                        elif report.success:
                            _fill_span.add_event(
                                "fill.success",
                                {
                                    "order_id": str(report.order_id or ""),
                                    "filled_qty": report.filled_quantity,
                                    "avg_price": report.average_price,
                                    "latency_ms": report.latency_ms,
                                },
                            )
                            _root_span.add_event("fill.success", {"order_id": str(report.order_id or "")})
                        else:
                            _fill_span.add_event("fill.failure", {"reason": report.message})
                            _root_span.add_event("fill.failure", {"reason": report.message})
                        _fill_span.set_attribute("status", report.status.value)
                        _root_span.set_attribute("execution.status", report.status.value)
                        _root_span.set_attribute("execution.latency_ms", report.latency_ms)
                    except (TypeError, ValueError, AttributeError) as _span_exc:
                        logger.debug("OTel span error in %s: %s", __name__, _span_exc)

                return report

    # ------------------------------------------------------------------
    # execute() sub-steps — each ≤ 30 lines, independently testable
    # ------------------------------------------------------------------

    async def _enrich_price_from_data_layer(
        self, request: ExecutionRequest, t0: float
    ) -> ExecutionRequest | ExecutionReport:
        """
        Check data-layer safety and inject the current mid-price when absent.

        Returns a blocked ExecutionReport when the data layer signals unsafe
        conditions. Returns the (possibly enriched) request otherwise.
        Data-layer unavailability is non-fatal — execution proceeds without enrichment.
        """
        try:
            from data_layer.orchestrator import orchestrator

            # No `_started` conjunct. It used to read
            #     if orchestrator._started and not orchestrator.is_safe_to_trade()
            # which made the whole gate a no-op whenever the data layer was not
            # running — and that is the *normal degraded state*, not a rare one.
            # core/startup_helpers.py starts the orchestrator "(non-fatal)":
            # it catches both TimeoutError and bare Exception, logs at warning,
            # and returns, after which the app serves and executes orders.
            # `_started = True` is the last line of start(), so a failure in any
            # of the ten feed-startup steps leaves it False permanently with no
            # retry. is_safe_to_trade() reported unsafe and the caller discarded
            # the answer (F84), bypassing the blackout window, the no-tick check,
            # the confidence floor and the dead-feed check.
            #
            # Every sibling call site fails closed, and one says so in a comment:
            # ml/inference_engine.py logs "failing CLOSED (not safe)";
            # execution/hopefx_engine.py:392 has no _started guard at all;
            # data_layer/orchestrator.py: "a missing tick must NOT be treated as
            # safe to trade."
            try:
                _safe = orchestrator.is_safe_to_trade()
            except Exception as _dl_exc:
                # An orchestrator that cannot answer has not said yes.
                logger.error(
                    "Data-layer safety check failed — BLOCKING order (fail closed): %s",
                    _dl_exc,
                )
                _safe = False
            if not _safe:
                await self._inc_blocks()
                return self._blocked_report(request, "[DATA_LAYER] Unsafe trading conditions (blackout/no feed)", t0)

            if request.price is None and request.order_type == "MARKET":
                tick = orchestrator.get_latest_tick(request.symbol)
                if tick and tick.mid > 0:
                    return self._clone_request_with_price(
                        request,
                        tick.mid,
                        {
                            "dl_mid": tick.mid,
                            # tick.source may be an enum or a plain string; handle both.
                            "dl_source": getattr(tick.source, "value", str(tick.source)),
                            "dl_confidence": tick.confidence,
                        },
                    )
        except (AttributeError, TypeError, ValueError, ImportError) as exc:
            logger.warning("Data-layer enrichment skipped: %s", exc)
        return request

    def _enrich_price_from_tick_feed(self, request: ExecutionRequest) -> ExecutionRequest:
        """
        Inject the TickFeed last-tick mid-price for MARKET orders without a price.

        The TickFeed cache is the lowest-latency price source — no REST call needed.
        Returns the request unchanged when no tick is available.
        """
        if request.price is not None or request.order_type != "MARKET":
            return request
        tf_tick = self._last_ticks.get(request.symbol)
        if tf_tick is None:
            return request
        try:
            from risk.lookahead_guard import _extract_tick_ts, _fmt, live_guard

            # A timestamp-less tick passes LiveTradingGuard by design, but it
            # cannot prove freshness for order pricing. Require strict checking
            # again at the point of use because a cached tick can age out.
            if live_guard.strict is not True:
                raise ValueError("live guard is not strict")
            ts = _extract_tick_ts(tf_tick)
            if ts is None or not math.isfinite(ts):
                raise ValueError("missing or invalid tick timestamp")
            live_guard.validate_tick(tf_tick, symbol=request.symbol)
            mid = float(tf_tick.mid)
            if not math.isfinite(mid) or mid <= 0:
                raise ValueError("invalid tick mid price")
            timestamp = getattr(tf_tick, "timestamp", None)
            ts_text = timestamp.isoformat() if isinstance(timestamp, datetime) else _fmt(ts)
        except Exception:
            # Avoid discarding a different tick that replaced this one while
            # validation was in progress; cache access is not otherwise locked.
            if self._last_ticks.get(request.symbol) is tf_tick:
                self._last_ticks.pop(request.symbol, None)
            logger.warning("ExecutionEngine: cached tick unusable for %s", request.symbol, exc_info=True)
            return request
        logger.debug("ExecutionEngine: price enriched from TickFeed — %s mid=%.5f", request.symbol, mid)
        return self._clone_request_with_price(
            request,
            mid,
            {"tf_mid": mid, "tf_source": getattr(tf_tick, "source", "tick_feed"), "tf_ts": ts_text},
        )

    @staticmethod
    def _clone_request_with_price(
        request: ExecutionRequest, price: float, extra_meta: dict[str, Any]
    ) -> ExecutionRequest:
        """Copy the request, changing only price and a new metadata mapping.

        Authorization and account bindings must survive enrichment, including
        any future dataclass fields that callers attach to the order contract.
        """
        return replace(request, price=price, metadata={**request.metadata, **extra_meta})

    async def _check_pre_submission_guards(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Check kill-switch, engine-stopped, and LIVE_MODE_CONFIRMED state.

        The circuit-breaker check (async) is handled in _check_pre_trade_gate().
        Returns a blocked ExecutionReport on the first failed guard, or None.
        """
        if self._kill_switch and self._kill_switch.is_active():
            reason = getattr(self._kill_switch, "_reason", "kill switch active")
            await self._inc_blocks()
            return self._blocked_report(request, f"[KILL_SWITCH] {reason}", t0)

        # A previous order's outcome is unknown (F0-04J): a position may exist that
        # nothing has recorded. No new order until an operator has reconciled it.
        unknown = getattr(self, "_submission_unknown", None)
        if unknown is not None:
            await self._inc_blocks()
            return self._blocked_report(
                request,
                f"[SUBMISSION_UNKNOWN] order {unknown['request_id']} ({unknown['symbol']}) has an unknown "
                f"outcome: {unknown['reason']}. Reconcile with the broker; a possibly running worker "
                "requires process quiescence before recovery.",
                t0,
            )

        if not self._running:
            await self._inc_blocks()
            return self._blocked_report(request, "[ENGINE_STOPPED]", t0)

        # ── LIVE_MODE_CONFIRMED safety gate ───────────────────────────────────
        if not self._live_mode_confirmed and self._is_live_broker():
            await self._inc_blocks()
            msg = (
                "[LIVE_MODE_NOT_CONFIRMED] Live broker detected but LIVE_MODE_CONFIRMED "
                "is not set. Set LIVE_MODE_CONFIRMED=true in the environment to allow "
                "live order execution. Orders are blocked to prevent accidental live trading."
            )
            logger.critical(msg)
            return self._blocked_report(request, msg, t0)

        # ── Spread spike guard ────────────────────────────────────────────────
        spread_block = await self._check_spread_spike(request, t0)
        if spread_block is not None:
            return spread_block

        return None

    def _is_live_broker(self) -> bool:
        """Treat anything not proven to be a paper broker as live.

        Names, flags, or a wrapper's ``current_broker`` attribute are not
        evidence about where the wrapper's ``place_order`` sends. Only the
        actual submission object can qualify for the paper exemption.
        """
        try:
            from core.live_order_gate import is_paper_broker

            return not is_paper_broker(self._broker)
        except Exception as exc:
            logger.error("Could not determine broker mode (%s); treating it as live", type(exc).__name__)
            return True

    async def _check_spread_spike(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Block the order if the current spread for the symbol is abnormally wide.

        Uses the spread monitor singleton which is updated on every tick via
        :meth:`update_last_tick`. Returns a blocked report when spiking, or
        ``None`` to allow the order through.

        Non-fatal on spread monitor unavailability — execution proceeds.
        """
        try:
            from execution.spread_monitor import get_spread_monitor

            monitor = get_spread_monitor()
            if monitor.is_spread_spiking(request.symbol):
                snap = monitor.get_snapshot(request.symbol)
                msg = (
                    f"[SPREAD_SPIKE] {request.symbol} spread {snap.current_spread:.5f} "
                    f"is {snap.ratio:.1f}× baseline {snap.baseline_spread:.5f} — "
                    f"order blocked to prevent adverse execution"
                )
                logger.warning(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)
        except (ImportError, AttributeError, RuntimeError) as exc:
            logger.debug("Spread spike check failed (non-fatal): %s", exc)
        return None

    async def _authorize_paper_request_if_configured(
        self, request: ExecutionRequest, t0: float
    ) -> ExecutionRequest | ExecutionReport:
        """Optionally issue a complete paper authorization using an injected policy.

        No policy is installed by default. Live targets, ambiguous accounts and
        partial pre-existing credentials are refused, not auto-approved.
        """
        required = os.getenv("EXECUTION_REQUIRE_RISK_DECISION", "").strip().lower() in {"1", "true", "yes"}
        authorizer = getattr(self, "_risk_authorizer", None)
        if not required or authorizer is None or (request.decision_id and request.approval_token):
            return request
        if request.decision_id or request.approval_token:
            await self._inc_blocks()
            return self._blocked_report(request, "[RISK_DECISION] incomplete authorization", t0)
        try:
            import copy

            from core.live_order_gate import is_paper_broker
            from execution.paper_authorization import paper_account_scope
            from finance.execution_authorization import intent_from_request
            from finance.risk_enforcement import RiskEnforcementService

            broker = self._broker
            if not is_paper_broker(broker) or not isinstance(authorizer, RiskEnforcementService):
                raise ValueError("paper broker or configured policy is not verified")
            snapshot = copy.deepcopy(request)
            actual_scope = paper_account_scope(broker)
            if snapshot.broker_account_scope and snapshot.broker_account_scope != actual_scope:
                raise ValueError("paper account scope does not match")
            snapshot.broker_account_scope = actual_scope
            intent = intent_from_request(snapshot)
            account = await call_broker(broker.get_account_info)
            if (
                self._broker is not broker
                or getattr(account, "account_id", None) != intent["account_id"]
                or getattr(broker, "_user_id", None) != intent["account_id"]
            ):
                raise ValueError("paper account binding changed")
            approval = await authorizer.authorize_execution_async(intent)
            if approval.approved is not True or not approval.decision_id or not approval.approval_token:
                raise ValueError("policy did not issue authorization")
            snapshot.decision_id = approval.decision_id
            snapshot.approval_token = approval.approval_token
            return snapshot
        except Exception as exc:
            logger.warning("ExecutionEngine: paper authorization unavailable: %s", type(exc).__name__)
            await self._inc_blocks()
            return self._blocked_report(request, "[RISK_DECISION] paper authorization refused or unavailable", t0)

    def _require_durable_authorisation(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """Refuse an order that does not carry a valid, matching risk decision.

        Two sources of authorisation exist in this codebase. `risk.pre_trade_gate`
        answers "may this process trade?" — kill switch, pause, risk-manager
        availability. `finance.risk_enforcement` answers "was *this order*
        approved, by whom, and is that approval still good?" and persists a
        decision with an id and expiry. This check is opt-in via
        ``EXECUTION_REQUIRE_RISK_DECISION`` and refuses missing, unreadable,
        expired or mismatched records when enabled.

        It is NOT a complete durable authorization: the decision ID is not a
        secret, the check is replayable, the order binding omits fields, and
        the account is not authenticated against the actual broker. The
        experimental single-use capability is not used here. Do not rely on
        this gate alone to authorize live broker execution.
        """
        if os.getenv("EXECUTION_REQUIRE_RISK_DECISION", "").strip().lower() not in {"1", "true", "yes"}:
            return None

        decision_id = str(getattr(request, "decision_id", "") or "").strip()
        if not decision_id:
            return self._blocked_report(
                request,
                "[RISK_DECISION] no durable risk decision accompanies this order",
                t0,
            )

        try:
            from finance.risk_decision import risk_decision_service

            record = risk_decision_service.get_decision(decision_id)
        except Exception as exc:
            # An unreadable store is not an approval.
            return self._blocked_report(request, f"[RISK_DECISION] decision store unreadable: {exc}", t0)

        if not record:
            return self._blocked_report(request, f"[RISK_DECISION] unknown decision {decision_id}", t0)

        if str(record.get("decision") or "").lower() != "approved":
            return self._blocked_report(
                request,
                f"[RISK_DECISION] decision {decision_id} is {record.get('decision')!r}, not approved",
                t0,
            )

        try:
            still_valid = risk_decision_service.is_decision_valid(decision_id)
        except Exception as exc:
            return self._blocked_report(request, f"[RISK_DECISION] validity unreadable: {exc}", t0)
        if still_valid is not True:
            reason = "has expired or been revoked" if still_valid is False else "returned an invalid validity result"
            return self._blocked_report(request, f"[RISK_DECISION] decision {decision_id} {reason}", t0)

        # Bind the decision to THIS order. A NULL binding is not a match: a
        # decision recorded before the binding existed cannot confirm this order,
        # and treating NULL as "approved for anything" is the defect the columns
        # were added to close.
        for field_name in ("symbol", "side", "quantity"):
            decided = record.get(field_name)
            requested = getattr(request, field_name, None)
            if decided is None:
                return self._blocked_report(
                    request,
                    f"[RISK_DECISION] decision {decision_id} records no {field_name}; it cannot be bound to this order",
                    t0,
                )
            if field_name == "quantity":
                try:
                    if isinstance(decided, bool) or isinstance(requested, bool):
                        raise ValueError("boolean quantity")
                    approved_qty, order_qty = float(decided), float(requested)
                    if not (math.isfinite(approved_qty) and math.isfinite(order_qty)):
                        raise ValueError("non-finite quantity")
                    if approved_qty <= 0 or order_qty <= 0:
                        raise ValueError("non-positive quantity")
                except (TypeError, ValueError, OverflowError):
                    return self._blocked_report(
                        request, f"[RISK_DECISION] decision {decision_id} has an invalid quantity binding", t0
                    )
                # The stored schema is floating point. Compare the same
                # representation exactly: an absolute tolerance can authorize
                # orders hundreds of times larger than a tiny approval.
                if approved_qty != requested:
                    return self._blocked_report(
                        request,
                        f"[RISK_DECISION] decision {decision_id} approved quantity {decided}, order is {requested}",
                        t0,
                    )
            else:
                if (
                    not isinstance(decided, str)
                    or not decided.strip()
                    or not isinstance(requested, str)
                    or not requested.strip()
                    or (field_name == "side" and requested not in {"BUY", "SELL"})
                ):
                    return self._blocked_report(
                        request, f"[RISK_DECISION] decision {decision_id} has an invalid {field_name} binding", t0
                    )
                if decided.strip().upper() != requested.strip().upper():
                    return self._blocked_report(
                        request,
                        f"[RISK_DECISION] decision {decision_id} approved {field_name} {decided!r}, order is {requested!r}",
                        t0,
                    )

        account = getattr(request, "account_id", None)
        decided_account = record.get("account_id")
        if not isinstance(account, str) or not account.strip():
            return self._blocked_report(request, "[RISK_DECISION] order has no valid account binding", t0)
        if not isinstance(decided_account, str) or not decided_account.strip():
            return self._blocked_report(
                request, f"[RISK_DECISION] decision {decision_id} has no valid account binding", t0
            )
        if decided_account.strip() != account.strip():
            return self._blocked_report(
                request,
                f"[RISK_DECISION] decision {decision_id} was issued for another account",
                t0,
            )
        return None

    async def _check_pre_trade_gate(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Run circuit-breaker check then pre-trade risk gate, self-trade prevention,
        margin check, and leverage cap.

        Returns a blocked report on failure, None when all checks pass.
        """
        auth_block = self._require_durable_authorisation(request, t0)
        if auth_block is not None:
            await self._inc_blocks()
            return auth_block

        try:
            await self._circuit_breaker.check()
        except RuntimeError as exc:
            await self._inc_blocks()
            return self._blocked_report(request, f"[CIRCUIT_BREAKER] {exc}", t0)

        try:
            gate_reason = await self._run_pre_trade_gate(request)
        except (TimeoutError, RuntimeError) as exc:
            await self._inc_blocks()
            logger.error("ExecutionEngine: pre-trade gate error for %s: %s", request.request_id, exc)
            self._capture_sentry(exc)
            return self._blocked_report(request, f"[GATE_ERROR] {exc}", t0)

        if gate_reason is not None:
            await self._inc_blocks()
            return self._blocked_report(request, gate_reason, t0)

        # ── Self-trade prevention ─────────────────────────────────────────────
        stp_reason = self._check_self_trade(request)
        if stp_reason is not None:
            await self._inc_blocks()
            return self._blocked_report(request, stp_reason, t0)

        # ── Margin check ──────────────────────────────────────────────────────
        margin_reason = await self._check_margin(request, t0)
        if margin_reason is not None:
            return margin_reason

        # ── Leverage hard cap ─────────────────────────────────────────────────
        leverage_reason = await self._check_leverage(request, t0)
        if leverage_reason is not None:
            return leverage_reason

        return None

    def _check_self_trade(self, request: ExecutionRequest) -> str | None:
        """
        Check the request against resting orders for self-trade prevention.

        Returns a block reason string if a self-trade would occur, else None.

        Fail-closed on STP unavailability (owner decision): a market-abuse
        control that cannot run must not be treated as "no self-trade found".
        The order is blocked rather than allowed through silently.
        """
        try:
            from risk.self_trade_prevention import Order as STPOrder, SelfTradePrevention

            # Account labels in requests and metadata are not independently
            # authenticated here. Use the conservative firm scope within this
            # engine's local book rather than trusting those labels to split it.
            if self._stp is None:
                self._stp = SelfTradePrevention(prevention_level="firm")

            stp_order = STPOrder(
                id=request.request_id,
                symbol=request.symbol,
                side=request.side.lower(),  # STP uses 'buy'/'sell'
                size=request.quantity,
                price=float(request.price or 0.0),
                timestamp=datetime.now(UTC),
                account_id=request.metadata.get("account_id", "default"),
                strategy_id=request.strategy_id,
                unbounded_price=request.order_type in ("MARKET", "STOP"),
            )
            result = self._stp.check_self_trade(stp_order)
            if result is not None:
                action = result.get("action", "unknown")
                # This path cannot confirm broker cancellation or decrement of
                # the resting order. A proposed action is not an executed one.
                return (
                    "[SELF_TRADE_PREVENTION] Potential self-match; "
                    f"blocking new order because action={action} is not executed here"
                )
            # Register the new order as a resting order after the check
            # (it becomes resting until filled or cancelled)
            self._stp.add_resting_order(stp_order)
        except (ImportError, AttributeError, TypeError, RuntimeError) as exc:
            # Fail-closed (owner decision): a market-abuse control being
            # unavailable must block the order, not silently allow it. It
            # must also leave a trace production emits — DEBUG is not
            # emitted in production.
            logger.error(
                "[SELF_TRADE_PREVENTION_UNAVAILABLE] STP check skipped for order %s (%s %s %s): %s",
                request.request_id,
                request.side,
                request.quantity,
                request.symbol,
                exc,
            )
            return (
                f"[SELF_TRADE_PREVENTION_UNAVAILABLE] STP module unavailable for order "
                f"{request.request_id} — blocking order (fail-closed): {exc}"
            )
        return None

    async def _reduces_held_position(self, request: ExecutionRequest) -> bool:
        """True only when the broker confirms this order reduces or closes a held position.

        The broker's own positions are read; an order on the opposite side of
        the net held quantity, no larger than it, is a reduce. Anything that
        cannot be read, or that would open, add or reverse, is not.
        """
        try:
            from core.side import normalise_side
            from execution.order_gate import canonical_symbol

            positions = await call_broker(self._broker.get_positions)
            key = canonical_symbol(request.symbol)
            net = 0.0
            for p in positions or []:
                if canonical_symbol(getattr(p, "symbol", "")) != key:
                    continue
                qty = float(getattr(p, "quantity", 0) or 0)
                net += qty if normalise_side(getattr(p, "side", None)) == "BUY" else -qty
        except Exception as exc:
            logger.warning(
                "ExecutionEngine: held position for %s unreadable (%s); margin is checked", request.symbol, exc
            )
            return False
        if net == 0.0 or (request.side == "BUY") == (net > 0):
            return False
        return float(request.quantity) <= abs(net) * (1 + 1e-9)

    async def _check_margin(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Query broker account info and verify adequate margin before submission.

        Blocks the order if free margin would be insufficient (margin_available /
        margin_used < MIN_MARGIN_BUFFER after the notional of this order).

        Fail-closed: any unexpected exception from the broker API blocks the
        trade rather than allowing it through. A broken margin check must never
        silently permit an order that could blow the account.
        """
        if self._broker is None:
            # HFX-MARGIN-013: no broker means the account cannot be measured.
            # An unmeasured gate refuses; it never answers "pass".
            msg = "[MARGIN_CHECK_FAILED] No broker attached — account not measurable, blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        if await self._reduces_held_position(request):
            # A reduce or close releases margin; refusing it for want of free
            # margin strands the exposure (it refused a close of XAUUSD while
            # an unpriced position held free margin at 0.0 -- independent review
            # of #439). New risk is still measured below.
            return None
        try:
            account = await call_broker(self._broker.get_account_info)
            if account is None:
                # Broker returned no account data — cannot verify margin; block.
                msg = "[MARGIN_CHECK_FAILED] Broker returned no account info — blocking order (fail-closed)"
                logger.error(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)

            margin_available = float(getattr(account, "margin_available", 0) or 0)
            margin_used = float(getattr(account, "margin_used", 0) or 0)
            equity = float(getattr(account, "equity", getattr(account, "balance", 0)) or 0)

            # Estimate notional of this order (price × qty)
            price = float(request.price or 0)
            notional = price * float(request.quantity) if price > 0 else 0.0

            # A14 (owner decision): an order we cannot price has an unknown
            # margin impact — refuse it rather than skip the gate. The usual
            # cause is price enrichment failing (no data layer, no tick feed).
            if notional <= 0:
                msg = (
                    f"[MARGIN_CHECK_FAILED] Order has no usable price (price={request.price!r}) — "
                    "margin impact not computable, blocking order (fail-closed)"
                )
                logger.error(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)

            # After this order, projected margin used increases by notional
            projected_used = margin_used + notional
            # We require margin_available / projected_used >= MIN_MARGIN_BUFFER
            if projected_used > 0 and equity > 0:
                buffer = margin_available / projected_used
                if buffer < _MIN_MARGIN_BUFFER:
                    msg = (
                        f"[MARGIN_INSUFFICIENT] Free margin buffer {buffer:.2f}x < "
                        f"required {_MIN_MARGIN_BUFFER:.1f}x "
                        f"(available={margin_available:.2f} used={margin_used:.2f} "
                        f"order_notional={notional:.2f})"
                    )
                    logger.warning(msg)
                    await self._inc_blocks()
                    return self._blocked_report(request, msg, t0)
        except (AttributeError, TypeError, ValueError) as exc:
            # Data-shape errors from a malformed account object — block (fail-closed).
            # ValueError: float() on a non-numeric string (A14).
            msg = f"[MARGIN_CHECK_FAILED] Malformed account data: {exc} — blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        except (RuntimeError, OSError) as exc:
            # Broker connectivity error — cannot verify margin; block (fail-closed).
            msg = f"[MARGIN_CHECK_FAILED] Broker unreachable: {exc} — blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        return None

    async def _check_leverage(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Verify that the order does not breach the maximum leverage ratio.

        Leverage = order_notional / account_equity.
        Blocks if leverage > MAX_LEVERAGE_RATIO.

        Fail-closed: any unexpected exception from the broker API blocks the
        trade rather than allowing it through.
        """
        if self._broker is None:
            # HFX-MARGIN-013: no broker means the account cannot be measured.
            # An unmeasured gate refuses; it never answers "pass".
            msg = "[LEVERAGE_CHECK_FAILED] No broker attached — account not measurable, blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        price = float(request.price or 0)
        if price <= 0:
            # A14 (owner decision): leverage of an unpriced order is unknown — refuse.
            msg = (
                f"[LEVERAGE_CHECK_FAILED] Order has no usable price (price={request.price!r}) — "
                "leverage not computable, blocking order (fail-closed)"
            )
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        notional = price * float(request.quantity)
        try:
            account = await call_broker(self._broker.get_account_info)
            if account is None:
                msg = "[LEVERAGE_CHECK_FAILED] Broker returned no account info — blocking order (fail-closed)"
                logger.error(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)
            equity = float(getattr(account, "equity", getattr(account, "balance", 0)) or 0)
            if equity <= 0:
                msg = (
                    f"[LEVERAGE_CHECK_FAILED] Account equity is zero or negative ({equity}) "
                    "— blocking order (fail-closed)"
                )
                logger.error(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)
            leverage = notional / equity
            if leverage > _MAX_LEVERAGE_RATIO:
                msg = (
                    f"[LEVERAGE_EXCEEDED] Order leverage {leverage:.1f}x > cap {_MAX_LEVERAGE_RATIO:.1f}x "
                    f"(notional={notional:.2f} equity={equity:.2f})"
                )
                logger.warning(msg)
                await self._inc_blocks()
                return self._blocked_report(request, msg, t0)
        except (AttributeError, TypeError, ValueError) as exc:
            msg = f"[LEVERAGE_CHECK_FAILED] Malformed account data: {exc} — blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        except (RuntimeError, OSError) as exc:
            msg = f"[LEVERAGE_CHECK_FAILED] Broker unreachable: {exc} — blocking order (fail-closed)"
            logger.error(msg)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        return None

    async def _try_algo_routing(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Route large orders through the algo layer (TWAP/VWAP/Iceberg).

        Returns a SUBMITTED report when the order is handed off, None for
        small orders that should proceed as plain market orders.
        """
        # This engine's algo callback bypasses the parent's durable decision,
        # intent journal and per-child risk checks. Do not start a live-capable
        # or durable-enforced algo until those checks are wired for each child.
        require_decision = os.getenv("EXECUTION_REQUIRE_RISK_DECISION", "").strip().lower() in {"1", "true", "yes"}
        if require_decision or self._is_live_broker():
            try:
                from execution.algo_orders import AlgoOrderManager

                thresholds = (float(AlgoOrderManager.LARGE_ORDER_THRESHOLD), float(AlgoOrderManager.ICEBERG_THRESHOLD))
                if any(not math.isfinite(value) or value <= 0 for value in thresholds):
                    raise ValueError("invalid algo threshold")
            except (ImportError, AttributeError, TypeError, ValueError, OverflowError):
                return self._blocked_report(request, "[ALGO_AUTH] Cannot determine safe algo threshold", t0)
            if request.quantity >= min(thresholds):
                return self._blocked_report(request, "[ALGO_AUTH] Per-child authorization is not wired", t0)
            return None

        try:
            from execution.algo_orders import get_algo_manager

            algo_mgr = get_algo_manager()
            if algo_mgr._broker_submit is None:
                algo_mgr.set_broker_submit_fn(self._make_algo_broker_fn())

            algo_id = await algo_mgr.submit_auto(
                symbol=request.symbol,
                side=request.side,
                total_quantity=request.quantity,
                strategy_id=request.strategy_id,
            )
            if algo_id is not None:
                latency_ms = (time.monotonic() - t0) * 1000.0
                return ExecutionReport(
                    request_id=request.request_id,
                    status=ExecutionStatus.SUBMITTED,
                    latency_ms=latency_ms,
                    message=f"[ALGO] Order routed to algo layer (id={algo_id})",
                    metadata={"algo_id": algo_id},
                )
        except (TimeoutError, ImportError, RuntimeError) as exc:
            logger.debug("Algo order routing check failed: %s", exc)
        return None

    def _make_algo_broker_fn(self) -> Any:
        """Return an async broker-submit callable for the algo manager."""

        async def _broker_fn(**kwargs: Any) -> Any:
            # A previously created callback can outlive a mode or broker change.
            # Recheck on every child; it has no independently authorized decision.
            require_decision = os.getenv("EXECUTION_REQUIRE_RISK_DECISION", "").strip().lower() in {"1", "true", "yes"}
            if require_decision or self._is_live_broker():
                return {"success": False, "reason": "[ALGO_AUTH] Per-child authorization is not wired"}
            req = ExecutionRequest(
                symbol=kwargs["symbol"],
                side=kwargs["side"],
                quantity=kwargs["quantity"],
                order_type=kwargs.get("order_type", "MARKET"),
                strategy_id=kwargs.get("metadata", {}).get("strategy_id", "algo"),
                metadata=kwargs.get("metadata", {}),
            )
            rep = await self._submit_to_broker(req, time.monotonic())
            return {
                "success": rep.success,
                "fill_price": rep.average_price,
                "filled_quantity": rep.filled_quantity,
            }

        return _broker_fn

    async def _check_sharpe_circuit_breaker(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """
        Gate the model out when its rolling live Sharpe is below threshold.

        Returns a blocked report when the model is gated, None otherwise.
        Sharpe CB unavailability is non-fatal — execution proceeds.
        """
        model_version = request.metadata.get("model_version") or request.strategy_id
        if not model_version:
            return None
        try:
            from ml.sharpe_circuit_breaker import get_sharpe_cb

            if get_sharpe_cb().is_open(model_version):
                await self._inc_blocks()
                return self._blocked_report(
                    request,
                    f"[SHARPE_CIRCUIT_OPEN] Model '{model_version}' gated — rolling Sharpe below threshold",
                    t0,
                )
        except (ImportError, RuntimeError, AttributeError) as exc:
            logger.debug("SharpeCircuitBreaker check failed: %s", exc)
        return None

    def _record_tca_signal_price(self, request: ExecutionRequest) -> None:
        """
        Capture the signal price in TCA before broker submission.

        Slippage = fill_price − signal_price, computed post-fill in _record_tca().
        Non-fatal — TCA unavailability must never block order submission.
        """
        signal_price = float(request.metadata.get("signal_price") or request.price or 0.0)
        if signal_price <= 0:
            return
        try:
            from execution.tca_recorder import get_tca_recorder

            get_tca_recorder().record_signal(
                request_id=request.request_id,
                symbol=request.symbol,
                side=request.side,
                signal_price=signal_price,
                quantity=request.quantity,
                model_version=request.metadata.get("model_version", "unknown"),
            )
        except (ImportError, RuntimeError, AttributeError) as exc:
            logger.debug("TCA record_signal failed: %s", exc)

    @property
    def submission_unknown(self) -> dict[str, Any] | None:
        """The order whose outcome is unknown, or None. While set, execute() refuses."""
        latched = getattr(self, "_submission_unknown", None)
        return dict(latched) if latched is not None else None

    def _latch_submission_unknown(
        self, request: ExecutionRequest, reason: str, *, worker_may_continue: bool = False
    ) -> None:
        # Multiple submissions can already be in flight when the first one
        # becomes unknown. Preserve each instead of overwriting the first latch.
        pending = getattr(self, "_submission_unknowns", None)
        if pending is None:
            pending = self._submission_unknowns = {}
            existing = getattr(self, "_submission_unknown", None)
            if existing is not None:
                pending[existing["request_id"]] = existing
        # Once cancellation/timeout could have left a worker running, a later
        # latch for the same ID must not erase that uncertainty.
        sticky = worker_may_continue or pending.get(request.request_id, {}).get("worker_may_continue", False)
        pending[request.request_id] = {
            "request_id": request.request_id,
            "symbol": request.symbol,
            "reason": reason,
            "at": time.time(),
            "worker_may_continue": sticky,
        }
        self._submission_unknown = next(iter(pending.values()))
        logger.critical(
            "ExecutionEngine: outcome of %s (%s) is UNKNOWN (%s); new orders refused until reconciled",
            request.request_id,
            request.symbol,
            reason,
        )

    def clear_submission_unknown(self, request_id: str, *, operator: str, reason: str) -> bool:
        """Release the latch after the order was reconciled with the broker.

        Requires the latched request id (so a stale clear cannot release a newer
        unknown) and a named operator and reason. Returns True when released.
        A possibly still-running worker cannot be proven quiescent here, so its
        latch cannot be cleared in this engine instance, even after a lookup.
        """
        pending = getattr(self, "_submission_unknowns", None)
        latched = getattr(self, "_submission_unknown", None)
        if pending is None:
            pending = {latched["request_id"]: latched} if latched is not None else {}
        if request_id not in pending or pending[request_id].get("worker_may_continue", False):
            return False
        if not str(operator or "").strip() or not str(reason or "").strip():
            return False
        logger.warning(
            "ExecutionEngine: submission-unknown latch for %s cleared by %s: %s", request_id, operator, reason
        )
        pending.pop(request_id)
        self._submission_unknowns = pending
        self._submission_unknown = next(iter(pending.values()), None)
        return True

    async def _submit_and_process(self, request: ExecutionRequest, t0: float) -> ExecutionReport:
        """Latch uncertainty if cancellation interrupts any submission phase."""
        try:
            return await self._submit_and_process_inner(request, t0)
        except asyncio.CancelledError:
            # A worker thread can continue after cancellation, and cancellation
            # can also interrupt fill persistence after a successful broker call.
            # Both cases require reconciliation, not an assumed refusal.
            self._latch_submission_unknown(request, "submission task cancelled", worker_may_continue=True)
            raise

    async def _submit_and_process_inner(self, request: ExecutionRequest, t0: float) -> ExecutionReport:
        """
        Submit to broker and run all post-fill processing.

        On broker error: records circuit-breaker failure, increments error
        counter, and returns an ERROR report — never raises.
        On fill success: persists to Redis, records TCA fill, fires callbacks,
        updates Sharpe CB, and warns on latency breach.
        """
        blocked = await self._write_ahead_intent(request, t0)
        if blocked is not None:
            return blocked
        try:
            report = await self._submit_to_broker(request, t0)
        except Exception as exc:
            logger.error(
                "ExecutionEngine: broker submission error for %s: %s\n%s",
                request.request_id,
                exc,
                traceback.format_exc(),
            )
            self._capture_sentry(exc)
            await self._circuit_breaker.record_failure()
            await self._inc_errors()
            # The exception may have come after the venue accepted the order, so
            # this is not a refusal (F0-04J). Latch until reconciled.
            self._latch_submission_unknown(
                request, f"broker call raised {type(exc).__name__}", worker_may_continue=True
            )
            return ExecutionReport(
                request_id=request.request_id,
                status=ExecutionStatus.UNKNOWN,
                latency_ms=(time.monotonic() - t0) * 1000.0,
                message="[SUBMISSION_UNKNOWN] The broker call failed after it may have been sent; "
                "reconcile before retry",
            )

        if report.status == ExecutionStatus.BLOCKED:
            # The final target check refused before any send, after the intent
            # was written. Do not count this as a broker failure or unknown
            # outcome. If updating the journal fails, leave its conservative
            # pending row for operator reconciliation.
            try:
                journal = self._journal()
                await asyncio.get_running_loop().run_in_executor(
                    None, lambda: journal.mark_intent(request.request_id, "blocked")
                )
            except Exception as exc:
                logger.error("ExecutionEngine: refused intent could not be marked blocked: %s", exc)
            return report

        if report.status == ExecutionStatus.SUBMITTED:
            # Broker acceptance is a successful submission, but no trade has
            # filled yet. Fill metrics/callbacks wait for a confirmed fill.
            await self._circuit_breaker.record_success()
            await self._record_latency(report.latency_ms)
            try:
                await self._persist_to_redis(request, report)
            except (TimeoutError, RuntimeError, ConnectionError) as exc:
                logger.warning("Order acceptance persistence failed: %s", exc)
        elif report.status in (ExecutionStatus.FILLED, ExecutionStatus.PARTIAL):
            if report.filled_quantity > 0 and report.average_price > 0:
                await self._handle_fill_success(request, report)
            else:
                # A malformed fill is not evidence of an executed position.
                # Its broker outcome may still need reconciliation.
                logger.error(
                    "Broker reported %s without confirmed fill details: %s",
                    report.status.value,
                    report.request_id,
                )
                report.status = ExecutionStatus.UNKNOWN
                report.message = "[FILL_UNCONFIRMED] Reconcile broker order before retry"
                self._latch_submission_unknown(request, f"{report.status.value} without fill details")
                await self._circuit_breaker.record_failure()
                await self._inc_errors()
        else:
            await self._circuit_breaker.record_failure()
            await self._inc_errors()

        return report

    async def _handle_fill_success(self, request: ExecutionRequest, report: ExecutionReport) -> None:
        """
        Run all post-fill side-effects for a successful order.

        Each side-effect is individually guarded — a failure in Redis, TCA,
        or callbacks must never prevent the ExecutionReport from being returned
        to the caller. Circuit-breaker success and metrics are always recorded.
        """
        await self._circuit_breaker.record_success()
        await self._inc_fills()
        await self._record_latency(report.latency_ms)

        # The durable record comes first and outside the best-effort loop below.
        await self._record_fill_durably(request, report)

        for coro, label in [
            (self._persist_to_redis(request, report), "redis"),
            (self._record_tca(request, report), "tca"),
            (self._record_paper_clock_fill(request, report), "paper_clock"),
            (self._notify_callbacks(report), "callbacks"),
        ]:
            try:
                await coro
            except (TimeoutError, RuntimeError, ConnectionError) as exc:
                logger.warning("Post-fill %s failed (non-fatal): %s", label, exc)

        self._update_sharpe_circuit_breaker(request, report)
        self._warn_on_latency_breach(request, report)

        # ── Publish to Redis CH_ORDER event bus ───────────────────────────────
        # Subscribers: strategy orchestra, WebSocket feed, analytics consumers
        try:
            from core.event_bus import bus as _event_bus

            _order_payload = {
                "order_id": report.order_id,
                "symbol": request.symbol,
                "side": request.side,
                "quantity": float(report.filled_quantity),
                "price": float(report.average_price),
                "status": report.status.value,
                "strategy_id": request.strategy_id,
                "latency_ms": report.latency_ms,
            }
            try:
                from core.task_handles import spawn

                # require_loop keeps the old semantics exactly — a sync caller skips the
                # publish rather than blocking on it — and the running-loop case now
                # holds the task until the event is actually out.
                spawn(
                    _event_bus.publish_order(_order_payload),
                    name="engine_order_event",
                    require_loop=True,
                )
            except RuntimeError:  # nosec B110 — no running loop in sync context; publish is non-fatal
                pass  # no running loop — skip non-critical publish
        except Exception as _bus_exc:
            logger.debug("CH_ORDER publish skipped: %s", _bus_exc)

    def _update_sharpe_circuit_breaker(self, request: ExecutionRequest, report: ExecutionReport) -> None:
        """Record explicit, finite model-attributed realised P&L only.

        An opening fill has no measured outcome; a strategy name is not model
        provenance. Neither may manufacture a sample in the safety window.
        """
        model_version = request.metadata.get("model_version")
        if not isinstance(model_version, str) or not model_version.strip():
            return
        pnl = report.metadata.get("realised_pnl")
        if pnl is None or isinstance(pnl, bool):
            return
        try:
            pnl = float(pnl)
        except (TypeError, ValueError, OverflowError):
            logger.warning("SharpeCircuitBreaker skipped invalid realised P&L")
            return
        if not math.isfinite(pnl):
            logger.warning("SharpeCircuitBreaker skipped non-finite realised P&L")
            return
        try:
            from ml.sharpe_circuit_breaker import get_sharpe_cb

            get_sharpe_cb().record_trade(pnl=pnl, model_version=model_version)
        except (ImportError, RuntimeError, AttributeError) as exc:
            logger.debug("SharpeCircuitBreaker record failed: %s", exc)

    def _warn_on_latency_breach(self, request: ExecutionRequest, report: ExecutionReport) -> None:
        """Log a warning when fill latency exceeds the configured target."""
        if report.latency_ms > self._max_latency_ms:
            logger.warning(
                "ExecutionEngine: latency %.2fms exceeds target %.0fms | symbol=%s request_id=%s",
                report.latency_ms,
                self._max_latency_ms,
                request.symbol,
                request.request_id,
            )

    # ------------------------------------------------------------------
    # Pre-trade gate
    # ------------------------------------------------------------------

    async def _run_pre_trade_gate(self, request: ExecutionRequest) -> str | None:
        """
        Run pre-trade gate checks.

        Returns None if all checks pass, or a block reason string.
        Raises on unexpected gate errors (caller blocks the trade).
        """
        from risk.pre_trade_gate import (
            GateOrder,
            PreTradeGate,
            RiskManagerError,
            TradeBlockedError,
        )

        # Open positions come from the position manager, so the currency-exposure
        # check sees real holdings. Without a manager it falls back to the risk manager.
        gate = PreTradeGate(self._risk, position_source=self._position_manager)
        gate_order = GateOrder(
            symbol=request.symbol,
            side=request.side,
            quantity=request.quantity,
            price=request.price,
            stop_loss=request.stop_loss,
            take_profit=request.take_profit,
            strategy_id=request.strategy_id,
        )

        try:
            gate.check(gate_order)
            return None  # all checks passed
        except TradeBlockedError as exc:
            logger.warning(
                "ExecutionEngine: trade blocked | request_id=%s reason=%s detail=%s",
                request.request_id,
                exc.reason_code,
                exc.detail,
            )
            return f"[{exc.reason_code}] {exc.detail}"
        except RiskManagerError as exc:
            logger.critical(
                "ExecutionEngine: risk manager error — blocking trade | request_id=%s error=%s",
                request.request_id,
                exc,
            )
            self._capture_sentry(exc)
            return f"[RISK_MANAGER_ERROR] {exc}"

    # ------------------------------------------------------------------
    # Broker submission
    # ------------------------------------------------------------------

    async def _submit_to_broker(
        self,
        request: ExecutionRequest,
        t0: float,
    ) -> ExecutionReport:
        """Submit order to broker and return ExecutionReport."""
        from brokers.base import OrderSide, OrderType

        # The request may be shared with strategy code. Snapshot it before any
        # await so the intent checked here is exactly what this send will use.
        import copy

        try:
            request = copy.deepcopy(request)
        except Exception:
            await self._inc_blocks()
            return self._blocked_report(request, "[RISK_DECISION] request could not be snapshotted", t0)

        # Freeze the actual callable before the circuit breaker can await. A
        # manager or wrapper cannot claim a paper exemption on another object's
        # behalf, and rebinding self._broker during the await must not redirect
        # this submission to an unchecked venue.
        submission_broker = self._broker
        try:
            submit = submission_broker.place_order
            from core.live_order_gate import is_paper_broker

            paper = is_paper_broker(submission_broker)
            if paper:
                from brokers.paper_trading import PaperTradingBroker

                paper = (
                    getattr(submit, "__self__", None) is submission_broker
                    and getattr(submit, "__func__", None) is PaperTradingBroker.place_order
                )
        except Exception:
            submit = None
            paper = False
        if getattr(self, "_live_mode_confirmed", False) is not True and not paper:
            await self._inc_blocks()
            return self._blocked_report(
                request, "[LIVE_MODE_NOT_CONFIRMED] Submission target is not verified as paper", t0
            )
        if submit is None:
            raise RuntimeError("broker submission callable is unavailable")

        durable_required = os.getenv("EXECUTION_REQUIRE_RISK_DECISION", "").strip().lower() in {"1", "true", "yes"}
        if durable_required:
            # Only a directly bound paper account has a verified implementation
            # here. Live adapters and broker managers must fail closed until
            # their independently authenticated account contract exists.
            if not paper:
                await self._inc_blocks()
                return self._blocked_report(request, "[RISK_DECISION] broker account identity is not verified", t0)
            try:
                from execution.paper_authorization import paper_account_scope
                from finance.execution_authorization import encode_intent, intent_from_request
                from finance.risk_decision import risk_decision_service

                intent = intent_from_request(request)
                account = await call_broker(submission_broker.get_account_info)
                actual_account = getattr(account, "account_id", None)
                if (
                    not isinstance(actual_account, str)
                    or not actual_account
                    or actual_account != intent["account_id"]
                    or getattr(submission_broker, "_user_id", None) != actual_account
                    or paper_account_scope(submission_broker) != intent["broker_account_scope"]
                ):
                    raise ValueError("paper account does not match authorization")
                expected = encode_intent(intent)
            except Exception as exc:
                logger.warning("ExecutionEngine: durable authorization refused: %s", type(exc).__name__)
                await self._inc_blocks()
                return self._blocked_report(request, "[RISK_DECISION] durable authorization refused or unavailable", t0)

        side = OrderSide.BUY if request.side == "BUY" else OrderSide.SELL
        order_type_map = {
            "MARKET": OrderType.MARKET,
            "LIMIT": OrderType.LIMIT,
            "STOP": OrderType.STOP,
        }
        order_type = order_type_map[request.order_type]

        logger.info(
            "ExecutionEngine: submitting | request_id=%s symbol=%s side=%s type=%s qty=%.4f price=%s",
            request.request_id,
            request.symbol,
            request.side,
            request.order_type,
            request.quantity,
            request.price,
        )

        # Run synchronous broker call in thread pool, protected by the broker
        # circuit breaker. If the broker has been failing, the breaker opens
        # and rejects the call immediately rather than blocking for a timeout.
        try:
            breaker_module: Any = importlib.import_module("resilience.service_circuit_breakers")
            broker_breaker: Any = breaker_module.broker_breaker
            _CBOpen: type[BaseException] = breaker_module.CircuitBreakerOpenError
        except ImportError:
            broker_breaker = None
            _CBOpen = Exception

        class _PaperAuthorityRefused(RuntimeError):
            """No paper broker call was made because authority was unavailable."""

        async def _place_order_async():
            # Pass a stable client order id for idempotency to brokers that
            # accept it (e.g. Binance -> newClientOrderId), so a retried
            # submission dedupes server-side instead of creating a duplicate
            # order. Only pass it when the broker's place_order signature accepts
            # it (named param or **kwargs) — connectors that don't are called
            # exactly as before, avoiding a TypeError.
            _po_kwargs: dict[str, Any] = {
                "symbol": request.symbol,
                "side": side,
                "order_type": order_type,
                "quantity": request.quantity,
                "price": request.price,
                "stop_price": request.stop_price,
            }
            if durable_required and paper:
                # Only the directly verified paper implementation is known to
                # accept these fields. The signed intent must not lose them.
                _po_kwargs["stop_loss"] = request.stop_loss
                _po_kwargs["take_profit"] = request.take_profit
            try:
                import inspect

                _params = inspect.signature(submit).parameters
                model_version = request.metadata.get("model_version")
                if (
                    "model_version" in _params
                    and not request.metadata.get("fallback")
                    and isinstance(model_version, str)
                    and model_version.strip()
                ):
                    _po_kwargs["model_version"] = model_version
                if "client_order_id" in _params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in _params.values()
                ):
                    _po_kwargs["client_order_id"] = request.request_id
            except (TypeError, ValueError) as _sig_err:
                # Could not introspect place_order signature — fall back to
                # calling it without client_order_id. Benign; log at debug.
                logger.debug("place_order signature introspection failed: %s", _sig_err)
            if durable_required and paper:
                # Consume inside the executor and paper consistency operation,
                # after circuit-breaker admission and immediately before send.
                # A cancelled await cannot stop this worker; its caller must
                # reconcile rather than assume either refusal or execution.
                from types import MethodType

                from execution.paper_authorization import paper_account_scope

                def checked_submit(target, **kwargs):
                    try:
                        if self._broker is not target or paper_account_scope(target) != intent["broker_account_scope"]:
                            raise ValueError("paper broker account changed before submission")
                        consumed = risk_decision_service._consume_execution_capability(
                            request.decision_id,
                            request.approval_token,
                            account_id=intent["account_id"],
                            order_id=intent["order_id"],
                            symbol=intent["symbol"],
                            side=intent["side"],
                            quantity=intent["quantity"],
                            expected_inputs_json=expected,
                        )
                        if consumed is not True:
                            raise ValueError("capability not valid or already used")
                        if self._broker is not target or paper_account_scope(target) != intent["broker_account_scope"]:
                            raise ValueError("paper broker account changed before submission")
                    except Exception as exc:
                        raise _PaperAuthorityRefused("paper authorization refused or unavailable") from exc
                    return submit(**kwargs)

                return await call_broker(MethodType(checked_submit, submission_broker), **_po_kwargs)
            return await call_broker(submit, **_po_kwargs)

        try:
            if broker_breaker is not None:
                try:
                    order = await broker_breaker.call(_place_order_async)
                except _CBOpen as _cb_err:
                    raise RuntimeError(
                        f"Broker circuit breaker OPEN — order rejected for {request.symbol}: {_cb_err}"
                    ) from _cb_err
            else:
                order = await _place_order_async()
        except _PaperAuthorityRefused:
            # A refusal must not count as broker success (which could reset an
            # open/failing circuit). The current breaker counts it as failure.
            await self._inc_blocks()
            return self._blocked_report(request, "[RISK_DECISION] durable authorization refused or unavailable", t0)

        latency_ms = (time.monotonic() - t0) * 1000.0

        from brokers.base import OrderStatus as BrokerOrderStatus

        status_map = {
            BrokerOrderStatus.FILLED: ExecutionStatus.FILLED,
            BrokerOrderStatus.PARTIAL: ExecutionStatus.PARTIAL,
            BrokerOrderStatus.REJECTED: ExecutionStatus.REJECTED,
            BrokerOrderStatus.CANCELLED: ExecutionStatus.REJECTED,
            BrokerOrderStatus.PENDING: ExecutionStatus.SUBMITTED,
            BrokerOrderStatus.OPEN: ExecutionStatus.SUBMITTED,
        }
        exec_status = status_map.get(order.status, ExecutionStatus.SUBMITTED)

        report = ExecutionReport(
            request_id=request.request_id,
            status=exec_status,
            order_id=order.id,
            filled_quantity=order.filled_quantity or 0.0,
            average_price=order.average_price or 0.0,
            commission=0.0,  # populated by TCA if available
            latency_ms=latency_ms,
            message=f"Order {order.status.value}",
            metadata={
                "broker_order_id": order.id,
                "broker_status": order.status.value,
                "symbol": request.symbol,
                "strategy_id": request.strategy_id,
            },
        )

        logger.info(
            "ExecutionEngine: order report | request_id=%s order_id=%s status=%s filled=%.4f avg_px=%.4f latency=%.2fms",
            request.request_id,
            order.id,
            exec_status.value,
            report.filled_quantity,
            report.average_price,
            latency_ms,
        )
        return report

    # ------------------------------------------------------------------
    # Post-fill processing
    # ------------------------------------------------------------------

    def _journal(self) -> Any:
        if self._execution_journal is None:
            from finance.order_journal import get_execution_journal

            return get_execution_journal()
        return self._execution_journal

    async def _write_ahead_intent(self, request: ExecutionRequest, t0: float) -> ExecutionReport | None:
        """Durably record the order intent BEFORE the broker is asked (EXEC-004).

        A failure refuses this attempt. An existing ID may represent an earlier
        submission and must be reconciled rather than assumed unsent.
        """
        try:
            journal = self._journal()
            await asyncio.get_running_loop().run_in_executor(
                None,
                lambda: journal.record_intent(
                    request.request_id,
                    source="execution_engine",
                    symbol=request.symbol,
                    side=request.side,
                    quantity=request.quantity,
                    order_type=request.order_type,
                    price=request.price,
                    strategy_id=request.strategy_id,
                ),
            )
        except Exception as exc:
            msg = (
                f"[INTENT_JOURNAL_UNAVAILABLE] Order intent could not be recorded durably "
                f"({type(exc).__name__}) — this attempt was not sent; reconcile any earlier attempt"
            )
            logger.error("%s: %s", msg, exc)
            await self._inc_blocks()
            return self._blocked_report(request, msg, t0)
        return None

    async def _record_fill_durably(self, request: ExecutionRequest, report: ExecutionReport) -> None:
        """Write a confirmed fill to the SQL journal (EXEC-004e/007).

        The fill has happened; a failure here cannot undo it. It is logged
        CRITICAL and latched so the book is reconciled before more risk.
        """
        try:
            journal = self._journal()

            def _write() -> None:
                journal.record_fill(
                    report.order_id or request.request_id,
                    intent_id=request.request_id,
                    symbol=request.symbol,
                    side=request.side,
                    quantity=report.filled_quantity,
                    price=report.average_price,
                    status=report.status.value,
                    commission=report.commission,
                )
                journal.mark_intent(request.request_id, report.status.value)

            await asyncio.get_running_loop().run_in_executor(None, _write)
        except Exception as exc:
            logger.critical(
                "ExecutionEngine: confirmed fill %s for %s NOT recorded in the durable journal: %s",
                report.order_id,
                request.request_id,
                exc,
            )
            self._latch_submission_unknown(request, f"fill not durably recorded: {type(exc).__name__}")

    async def _persist_to_redis(
        self,
        request: ExecutionRequest,
        report: ExecutionReport,
    ) -> None:
        """Persist order state to Redis for crash recovery."""
        if self._redis is None:
            return
        try:
            import json

            key = f"execution:order:{report.order_id}"
            payload = json.dumps(
                {
                    "request_id": request.request_id,
                    "order_id": report.order_id,
                    "symbol": request.symbol,
                    "side": request.side,
                    "quantity": request.quantity,
                    "filled_quantity": report.filled_quantity,
                    "average_price": report.average_price,
                    "status": report.status.value,
                    "latency_ms": report.latency_ms,
                    "timestamp": report.timestamp.isoformat(),
                    "strategy_id": request.strategy_id,
                }
            )
            # TTL: 7 days
            await asyncio.get_running_loop().run_in_executor(
                None,
                lambda: self._redis.setex(key, 604800, payload),
            )
        except (OSError, RuntimeError) as exc:
            # Redis failure must not block execution (ConnectionError is a subclass of OSError)
            logger.error("ExecutionEngine: Redis persist failed: %s", exc)
            self._capture_sentry(exc)

    async def _record_tca(
        self,
        request: ExecutionRequest,
        report: ExecutionReport,
    ) -> None:
        """
        Record transaction cost analysis.

        Uses TCARecorder to compute slippage as fill_price - signal_price.
        Also calls the legacy tca_recorder if one was injected at construction.
        """
        # ── New TCARecorder: signal_price vs fill_price ───────────────────────
        try:
            from execution.tca_recorder import get_tca_recorder

            broker = report.metadata.get("broker", "unknown") if report.metadata else "unknown"
            get_tca_recorder().record_fill(
                request_id=request.request_id,
                fill_price=report.average_price,
                filled_quantity=report.filled_quantity,
                broker=broker,
                latency_ms=report.latency_ms,
            )
        except (ImportError, RuntimeError, AttributeError) as exc:
            logger.debug("TCARecorder record_fill failed: %s", exc)

        # ── Legacy tca_recorder (backward compat) ─────────────────────────────
        if self._tca is None:
            return
        try:
            if hasattr(self._tca, "record"):
                self._tca.record(
                    symbol=request.symbol,
                    side=request.side,
                    quantity=report.filled_quantity,
                    avg_price=report.average_price,
                    latency_ms=report.latency_ms,
                    strategy_id=request.strategy_id,
                )
        except (RuntimeError, AttributeError, TypeError) as exc:
            logger.error("ExecutionEngine: legacy TCA record failed: %s", exc)

    async def _record_paper_clock_fill(
        self,
        request: ExecutionRequest,
        report: ExecutionReport,
    ) -> None:
        """Feed explicitly measured realised outcomes into the Sharpe tracker.

        The fractional return is taken from ``report.metadata["realised_pnl"]``
        divided by positive finite notional (fill_price * quantity). Opening
        fills without realised P&L contribute no closed-trade evidence.

        This is best-effort — any import or runtime error is logged at DEBUG
        and must not block the fill path.
        """
        try:
            from brokers.oanda_paper_clock import get_clock

            raw_pnl = (report.metadata or {}).get("realised_pnl")
            if (
                raw_pnl is None
                or isinstance(raw_pnl, bool)
                or report.average_price is None
                or isinstance(report.average_price, bool)
                or report.filled_quantity is None
                or isinstance(report.filled_quantity, bool)
            ):
                return
            realised_pnl = float(raw_pnl)
            price = float(report.average_price)
            quantity = float(report.filled_quantity)
            if not all(math.isfinite(value) for value in (realised_pnl, price, quantity)):
                return
            if price <= 0 or quantity <= 0:
                return
            notional = price * quantity
            if not math.isfinite(notional) or notional <= 0:
                return
            trade_return = realised_pnl / notional
            if not math.isfinite(trade_return):
                return
            get_clock().record_fill(trade_return=trade_return, symbol=request.symbol)
        except Exception as exc:
            logger.debug("ExecutionEngine: paper clock record_fill failed: %s", exc)

    async def _notify_callbacks(self, report: ExecutionReport) -> None:
        """Invoke all registered fill callbacks."""
        for cb in self._on_fill_callbacks:
            try:
                if asyncio.iscoroutinefunction(cb):
                    await cb(report)
                else:
                    cb(report)
            except (RuntimeError, TypeError) as exc:
                logger.error("ExecutionEngine: fill callback error: %s", exc)
                self._capture_sentry(exc)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _blocked_report(
        self,
        request: ExecutionRequest,
        reason: str,
        t0: float,
    ) -> ExecutionReport:
        latency_ms = (time.monotonic() - t0) * 1000.0
        logger.warning(
            "ExecutionEngine: ORDER BLOCKED | request_id=%s symbol=%s side=%s qty=%s reason=%s",
            request.request_id,
            request.symbol,
            request.side,
            request.quantity,
            reason,
        )
        return ExecutionReport(
            request_id=request.request_id,
            status=ExecutionStatus.BLOCKED,
            latency_ms=latency_ms,
            message=reason,
        )

    async def _record_latency(self, latency_ms: float) -> None:
        await self._append_latency(latency_ms)  # lock-protected deque append
        # Emit to Prometheus histogram for real-time SLA alerting.
        # Lazy-import so prometheus_client is optional (degrades gracefully).
        try:
            from execution._prom_metrics import EXECUTION_LATENCY_HISTOGRAM

            EXECUTION_LATENCY_HISTOGRAM.observe(latency_ms / 1000.0)
        except (ImportError, AttributeError) as _prom_exc:
            logger.debug("Prometheus histogram observe failed: %s", _prom_exc)

    def get_metrics(self) -> dict[str, Any]:
        """Return execution metrics snapshot (best-effort sync read).

        Counter reads are individually atomic in CPython (GIL), so this is
        safe for monitoring/health endpoints that cannot await.  For a
        fully consistent snapshot use get_metrics_async().
        """
        # Take a local copy of the deque to avoid mutation during iteration
        latencies = list(self._latencies_ms)
        n = len(latencies)
        avg_latency = sum(latencies) / n if n else 0.0
        p99_latency = sorted(latencies)[int(n * 0.99)] if n >= 2 else 0.0
        total_orders = self._total_orders
        total_fills = self._total_fills
        return {
            "total_orders": total_orders,
            "total_fills": total_fills,
            "total_blocks": self._total_blocks,
            "total_errors": self._total_errors,
            "fill_rate": total_fills / max(total_orders, 1),
            "avg_latency_ms": avg_latency,
            "p99_latency_ms": p99_latency,
            "circuit_breaker_open": self._circuit_breaker.is_open,
        }

    async def get_metrics_async(self) -> dict[str, Any]:
        """Return a fully consistent metrics snapshot under the counter lock."""
        async with self._counter_lock:
            latencies = list(self._latencies_ms)
            total_orders = self._total_orders
            total_fills = self._total_fills
            total_blocks = self._total_blocks
            total_errors = self._total_errors
        n = len(latencies)
        avg_latency = sum(latencies) / n if n else 0.0
        p99_latency = sorted(latencies)[int(n * 0.99)] if n >= 2 else 0.0
        return {
            "total_orders": total_orders,
            "total_fills": total_fills,
            "total_blocks": total_blocks,
            "total_errors": total_errors,
            "fill_rate": total_fills / max(total_orders, 1),
            "avg_latency_ms": avg_latency,
            "p99_latency_ms": p99_latency,
            "circuit_breaker_open": self._circuit_breaker.is_open,
        }

    @staticmethod
    def _capture_sentry(exc: Exception) -> None:
        if _SENTRY:
            try:
                sentry_sdk.capture_exception(exc)
            except (RuntimeError, AttributeError) as _exc:
                logger.debug("Suppressed exception: %s", _exc)
