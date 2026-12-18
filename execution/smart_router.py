# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
execution/smart_router.py
==========================
SmartRouter — microstructure-aware, sentiment-gated order routing.

Design invariants
-----------------
- Routing decisions are driven by orchestrator microstructure features and
  sentiment scores. No broker API is called for price data.
- Broker selection uses a composite score: latency, fill rate, slippage,
  spread regime, OFI direction alignment, and sentiment risk.
- News blackout and high-impact macro windows suppress routing entirely.
- Every routing decision is written to DataLineageStore.
- Fallback chain: primary → secondary → paper (never silently drops).
- Circuit breaker: broker removed from pool after 3 consecutive errors
  within 60 s; re-admitted after CIRCUIT_RESET_S.

Routing score formula (per broker)
-----------------------------------
  score = w_lat  * latency_score(ema_latency_ms)
        + w_fill * fill_rate
        + w_slip * slippage_score(avg_slippage_bps)
        + w_ofi  * ofi_alignment(ofi, direction)
        + w_sent * sentiment_penalty(sentiment_score)
        + w_rel  * reliability_score

  All weights configurable via env vars.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any

from core.side import UnknownSideError, normalise_side
from execution.algo_orders import AlgoOrderManager
from execution.throttler import MessageThrottler

logger = logging.getLogger(__name__)

# ── algo delegation thresholds (env-overridable) ──────────────────────────────
# Orders at or above ALGO_LARGE_ORDER_THRESHOLD lots are never sent as a plain
# market order. They run through AlgoOrderManager (TWAP/VWAP/Iceberg) only when
# an AlgoExecutionContext is fully wired, and are refused otherwise
# (algo_delegation_disabled). These mirror the thresholds in AlgoOrderManager.
_ALGO_LARGE_THRESHOLD = float(os.getenv("ALGO_LARGE_ORDER_THRESHOLD", "10.0"))
_ALGO_ICEBERG_THRESHOLD = float(os.getenv("ALGO_ICEBERG_THRESHOLD", "50.0"))

# ── routing weights (env-overridable) ─────────────────────────────────────────
_W_LATENCY = float(os.getenv("ROUTER_W_LATENCY", "0.25"))
_W_FILL = float(os.getenv("ROUTER_W_FILL", "0.25"))
_W_SLIPPAGE = float(os.getenv("ROUTER_W_SLIPPAGE", "0.20"))
_W_OFI = float(os.getenv("ROUTER_W_OFI", "0.15"))
_W_SENTIMENT = float(os.getenv("ROUTER_W_SENTIMENT", "0.10"))
_W_RELIABILITY = float(os.getenv("ROUTER_W_RELIABILITY", "0.05"))

# ── circuit breaker ────────────────────────────────────────────────────────────
_CB_ERROR_WINDOW_S = float(os.getenv("ROUTER_CB_WINDOW_S", "60.0"))
_CB_ERROR_THRESHOLD = int(os.getenv("ROUTER_CB_ERRORS", "3"))
_CB_RESET_S = float(os.getenv("ROUTER_CB_RESET_S", "120.0"))

# ── execution limits ──────────────────────────────────────────────────────────
_ORDER_TIMEOUT_S = float(os.getenv("ROUTER_ORDER_TIMEOUT_S", "5.0"))
_MAX_SPREAD_BPS = float(os.getenv("ROUTER_MAX_SPREAD_BPS", "50.0"))

# ── sentiment thresholds ──────────────────────────────────────────────────────
_SENT_BLACKOUT_THRESH = float(os.getenv("ROUTER_SENT_BLACKOUT", "0.80"))  # |score| > this → block
_IMPACT_BLACKOUT = float(os.getenv("ROUTER_IMPACT_BLACKOUT", "0.75"))


@dataclass
class BrokerState:
    """Per-broker rolling execution quality state."""

    broker_id: str
    ema_latency_ms: float = 100.0
    fill_rate: float = 0.95
    avg_slippage_bps: float = 5.0
    reliability: float = 1.0
    error_times: list[float] = field(default_factory=list)
    circuit_open: bool = False
    circuit_open_at: float = 0.0
    total_orders: int = 0
    total_fills: int = 0
    total_errors: int = 0

    def record_fill(self, latency_ms: float, slippage_bps: float) -> None:
        self.ema_latency_ms = 0.7 * self.ema_latency_ms + 0.3 * latency_ms
        self.avg_slippage_bps = 0.8 * self.avg_slippage_bps + 0.2 * slippage_bps
        self.total_fills += 1
        self.total_orders += 1
        self.fill_rate = self.total_fills / max(self.total_orders, 1)
        self.reliability = min(1.0, self.reliability * 1.001)  # slow recovery

    def record_error(self) -> None:
        now = time.monotonic()
        self.error_times.append(now)
        # Prune old errors outside window
        self.error_times = [t for t in self.error_times if now - t < _CB_ERROR_WINDOW_S]
        self.total_errors += 1
        self.total_orders += 1
        self.reliability *= 0.90
        if len(self.error_times) >= _CB_ERROR_THRESHOLD:
            self.circuit_open = True
            self.circuit_open_at = now
            logger.error(
                "Circuit breaker OPEN for broker=%s after %d errors in %.0fs",
                self.broker_id,
                len(self.error_times),
                _CB_ERROR_WINDOW_S,
            )

    def check_circuit_reset(self) -> None:
        if self.circuit_open and time.monotonic() - self.circuit_open_at > _CB_RESET_S:
            self.circuit_open = False
            self.error_times = []
            logger.warning("Circuit breaker RESET for broker=%s", self.broker_id)

    def routing_score(
        self,
        direction: str,
        ofi: float,
        sentiment_score: float,
    ) -> float:
        """Composite routing score [0, 1]. Higher = better."""
        # Latency: 0 ms → 1.0, 500 ms → ~0.0
        lat_score = 1.0 / (1.0 + self.ema_latency_ms / 100.0)

        # Slippage: 0 bps → 1.0, 50 bps → ~0.0
        slip_score = 1.0 / (1.0 + self.avg_slippage_bps / 10.0)

        # OFI alignment: reward routing in direction of order flow
        ofi_align = _ofi_alignment(ofi, direction)

        # Sentiment penalty: high absolute sentiment = higher uncertainty
        sent_pen = 1.0 - min(abs(sentiment_score), 1.0) * 0.5

        return (
            _W_LATENCY * lat_score
            + _W_FILL * self.fill_rate
            + _W_SLIPPAGE * slip_score
            + _W_OFI * ofi_align
            + _W_SENTIMENT * sent_pen
            + _W_RELIABILITY * self.reliability
        )


@dataclass
class RoutingDecision:
    """Full routing decision record for lineage."""

    decision_id: str
    order_id: str
    selected_broker: str
    fallback_chain: list[str]
    scores: dict[str, float]
    ofi: float
    sentiment_score: float
    impact_score: float
    spread_bps: float
    reason: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class AlgoExecutionContext:
    """What the router needs before it may run a large order as an algo.

    ``risk_manager`` re-approves every child through ``size_order``, the same
    path a normal order takes, and is read for the kill switch and halt.
    ``data_orchestrator`` prices every child from a fresh
    ``get_latest_tick(symbol)``. Without this context the router refuses large
    orders and every child (owner decision, step 0). ``fill_sink`` is a
    ``PositionTracker`` (``add_position`` / ``update_position``) that books ONE
    aggregated position per parent order.
    """

    risk_manager: Any
    data_orchestrator: Any = None
    fill_sink: Any = None


@dataclass
class _AlgoParent:
    """One large order this router is running as an algo; children must match it."""

    key: str
    symbol: str
    direction: str  # "long" | "short"
    total_quantity: float
    decision_id: str
    confidence: float = 0.0
    probability: float = 0.5
    sentiment: float = 0.0
    impact: float = 0.0
    ofi: float = 0.0
    stop_loss: float | None = None
    take_profit: float | None = None
    algo_id: str | None = None
    filled_quantity: float = 0.0
    filled_notional: float = 0.0
    children_sent: int = 0
    position_id: str | None = None
    # Set when a confirmed fill could not be booked; every later child is refused.
    booking_failed: str | None = None


class _ChildSizingSignal:
    """The object ``RiskManager.size_order`` reads with ``getattr`` for one child.

    ``size_order`` takes a signal object, not a dict, so a dict would be sized
    as ``XAU_USD`` / ``long`` / confidence 0.0 whatever its keys said.
    """

    def __init__(self, parent: _AlgoParent, tick: Any, tick_ts: float) -> None:
        self.symbol = parent.symbol
        self.direction = parent.direction
        self.confidence = parent.confidence
        self.probability = parent.probability
        self.tick_mid = float(tick.mid)
        self.tick_bid = float(tick.bid)
        self.tick_ask = float(tick.ask)
        self.tick_spread = float(getattr(tick, "spread", 0.0) or (self.tick_ask - self.tick_bid))
        self.tick_ts = tick_ts
        self.decision_id = parent.decision_id
        self.stop_loss_price = parent.stop_loss
        self.take_profit_price = parent.take_profit
        self.features: dict[str, Any] = {}


#: A tick dated more than this far ahead of the clock is refused. The same 1s
#: tolerance invariants.constitution.verify_tick allows for clock skew.
_FUTURE_TICK_TOLERANCE_S = 1.0


def _risk_staleness_budget_s() -> float:
    """risk.manager's tick-staleness budget (RISK_MAX_TICK_STALENESS_S, default 5s).

    Read at call time from the risk module, so the child path and size_order
    can never disagree about what "fresh" means.
    """
    import risk.manager as _risk_manager

    return float(_risk_manager._MAX_TICK_STALENESS_S)


def _epoch(value: Any) -> float | None:
    """A POSIX timestamp from a tick's ``timestamp`` (datetime or number)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, datetime):
        ts = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return ts.timestamp()
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def _positive_finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


class SmartRouter:
    """
    Routes orders to the optimal broker using microstructure + sentiment.

    Wiring
    ------
    - Receives microstructure features (OFI, spread, pressure) from the
      order_request dict, which was populated by HopeFXEngine from orchestrator.
    - Receives sentiment scores from the same feature dict.
    - Never calls any broker for price data.
    - Writes every routing decision to lineage_store.

    Usage
    -----
        router = SmartRouter(lineage_store=lineage_store)
        router.add_broker("oanda", oanda_broker_instance)
        router.add_broker("ibkr",  ibkr_broker_instance)
        fill = await router.route_and_execute(order_request)
    """

    def __init__(
        self,
        lineage_store: Any = None,
        algo_manager: AlgoOrderManager | None = None,
        throttler: MessageThrottler | None = None,
        algo_context: AlgoExecutionContext | None = None,
    ) -> None:
        self._lineage: Any = lineage_store
        self._brokers: dict[str, Any] = {}  # broker_id → broker instance
        self._states: dict[str, BrokerState] = {}
        self._decisions: list[RoutingDecision] = []
        self._total_routed: int = 0
        self._total_filled: int = 0
        self._total_throttled: int = 0

        # FIA 3.4 message rate limiter.  Cancellations are never throttled
        # (enforced inside MessageThrottler.can_send).
        self._throttler: MessageThrottler = throttler or MessageThrottler()

        # AlgoOrderManager handles large orders (TWAP/VWAP/Iceberg). If none is
        # injected the router owns a private one. It used to take the module
        # singleton and call set_broker_submit_fn on it, so the last router
        # built (or ExecutionEngine) received every other owner's children.
        self._algo: AlgoOrderManager = algo_manager if algo_manager is not None else AlgoOrderManager()
        self._algo.set_broker_submit_fn(self._submit_child_order)
        set_listener = getattr(self._algo, "set_completion_listener", None)
        if callable(set_listener):
            set_listener(self._on_algo_done)

        # Without this context large orders and every child are refused.
        self._algo_context: AlgoExecutionContext | None = algo_context

        # Large orders this router is running: parent key → _AlgoParent. A child
        # whose parent is not in here is refused (another router's, or a stale one).
        self._pending_algo_orders: dict[str, _AlgoParent] = {}

    def add_broker(self, broker_id: str, broker_instance: Any) -> None:
        """Register a broker. Broker must implement place_order(order_dict)."""
        self._brokers[broker_id] = broker_instance
        self._states[broker_id] = BrokerState(broker_id=broker_id)
        logger.info("SmartRouter: registered broker=%s", broker_id)

    def remove_broker(self, broker_id: str) -> None:
        self._brokers.pop(broker_id, None)
        self._states.pop(broker_id, None)
        logger.warning("SmartRouter: removed broker=%s", broker_id)

    # ── Main routing entry point ──────────────────────────────────────────────

    async def route_and_execute(self, order_request: dict[str, Any]) -> dict[str, Any]:
        """
        Select optimal broker and execute order.

        order_request must contain:
          symbol, direction, quantity, order_type, mid_price, bid, ask,
          spread, confidence, sentiment (from orchestrator features),
          impact (macro impact score), features (full orchestrator feature dict)

        Returns fill dict with: status, fill_price, quantity, broker, latency_ms
        """
        self._total_routed += 1

        # Extract microstructure + sentiment from orchestrator-populated features
        features = order_request.get("features", {})
        ofi = float(features.get("order_flow_imbalance", 0.0))
        _trade_pressure = float(features.get("trade_pressure", 0.0))
        spread_bps = _spread_to_bps(
            order_request.get("spread", 0.0),
            order_request.get("mid_price", 1.0),
        )
        sentiment_score = float(order_request.get("sentiment", 0.0))
        impact_score = float(order_request.get("impact", 0.0))
        direction = order_request.get("direction", "long")

        # ── Pre-routing gates ──────────────────────────────────────────────
        # Unwind orders bypass sentiment/impact gates — they are unconditional.
        is_unwind = bool(order_request.get("is_unwind", False))
        if not is_unwind:
            gate_result = self._pre_route_gate(spread_bps, sentiment_score, impact_score, direction, ofi)
            if gate_result is not None:
                return {"status": "rejected", "reason": gate_result, "broker": "none"}

        # ── FIA 3.4 message throttle ───────────────────────────────────────
        # Cancellations are never throttled (MessageThrottler enforces this).
        # Unwind orders are treated as regular orders for throttle purposes —
        # they are time-sensitive but still subject to FIA rate limits.
        order_type = order_request.get("order_type", "order")
        if not self._throttler.can_send(order_type):
            self._total_throttled += 1
            throttle_status = self._throttler.get_status()
            logger.warning(
                "Router: FIA 3.4 throttle active — rejecting order symbol=%s level=%s",
                order_request.get("symbol", "?"),
                throttle_status.get("level"),
            )
            return {
                "status": "rejected",
                "reason": f"fia_throttle:{throttle_status.get('level')}",
                "broker": "none",
            }

        # ── Standing limits on a live engine order (owner decision 2026-12-13) ──
        # With live-order approvals on, an order that could reach a live broker must
        # fit the limits in force for its strategy, or nothing is sent. An unwind only
        # reduces exposure and is not checked. The refusal reason starts with
        # "engine_limit:", which is a policy denial: terminal for every caller.
        if not is_unwind:
            from core.live_order_gate import engine_order_refusal

            limit_refusal = await engine_order_refusal(
                source=str(order_request.get("strategy") or "smart_router"),
                brokers=self._brokers,
                symbol=order_request.get("symbol"),
                side=direction,
                quantity=order_request.get("quantity"),
                risk_manager=self._algo_context.risk_manager if self._algo_context else None,
            )
            if limit_refusal is not None:
                return {"status": "rejected", "reason": limit_refusal, "broker": "none"}

        # ── Large orders: an algo only when fully wired, else refused ──────
        # Owner decision. A large order runs as TWAP/VWAP/Iceberg only when the
        # risk manager (per-child re-approval), the data orchestrator
        # (per-child price) and a fill sink (one aggregated position) are all
        # wired. Otherwise it is refused (step 0). Nothing is sent, so the
        # refusal is terminal for every caller.
        quantity = float(order_request.get("quantity", 0.0))
        if not is_unwind and quantity >= _ALGO_LARGE_THRESHOLD:
            if self._algo_fully_wired():
                return await self._route_via_algo(order_request, quantity, direction)
            reason = f"algo_delegation_disabled:large_order:qty={quantity:.2f}"
            logger.error(
                "Router: REFUSED large order %s %s qty=%.2f (>= %.2f) — algo delegation is disabled; nothing sent",
                order_request.get("symbol", "?"),
                direction,
                quantity,
                _ALGO_LARGE_THRESHOLD,
            )
            return {"status": "rejected", "reason": reason, "broker": "none"}

        # ── Score and rank brokers ─────────────────────────────────────────
        ranked = self._rank_brokers(direction, ofi, sentiment_score)
        if not ranked:
            return {
                "status": "rejected",
                "reason": "no_brokers_available",
                "broker": "none",
            }

        # ── Build routing decision ─────────────────────────────────────────
        decision = RoutingDecision(
            decision_id=str(uuid.uuid4()),
            order_id=order_request.get("order_id", ""),
            selected_broker=ranked[0][0],
            fallback_chain=[b for b, _ in ranked[1:]],
            scores={b: round(s, 4) for b, s in ranked},
            ofi=ofi,
            sentiment_score=sentiment_score,
            impact_score=impact_score,
            spread_bps=spread_bps,
            reason=self._explain_selection(ranked[0][0], ofi, sentiment_score),
        )
        self._decisions.append(decision)
        self._write_routing_lineage(decision, order_request)

        # ── Execute with fallback chain ────────────────────────────────────
        return await self._execute_with_fallback(order_request, ranked, decision)

    # ── Algo order delegation ─────────────────────────────────────────────────

    async def _route_via_algo(
        self,
        order_request: dict[str, Any],
        quantity: float,
        direction: str,
    ) -> dict[str, Any]:
        """Run a large order as an algo, after verifying and using up its token.

        The parent's risk-approval token and ``decision_id`` are checked here,
        in EVERY invariant mode. The token is used up before ``submit_auto``,
        so it can approve exactly one algo. (This path used to return before
        ``_execute_with_fallback``'s authorization check, so a missing or forged
        token was accepted even in enforce mode.) Each child is then
        re-approved on its own: see ``_submit_child_order``.

        Returns ``algo_submitted`` once the algo is launched. The children's
        fills are booked by the router into one position (``_book_child_fill``),
        not by the caller. If ``submit_auto`` returns None, or raises, the order
        is refused; it is never sent as a plain market order instead.
        """
        from risk import approval_tokens

        symbol = str(order_request.get("symbol") or "")
        try:
            side = normalise_side(direction)
        except UnknownSideError:
            return self._refuse_large(order_request, f"unauthorized:side_unrecognised:{direction!r}")
        token = str(order_request.get("risk_approval_token") or "")
        if not str(order_request.get("decision_id") or ""):
            return self._refuse_large(order_request, "unauthorized:no_decision_id")
        if not token:
            return self._refuse_large(order_request, "unauthorized:no_risk_approval_token")
        problem = approval_tokens.consume(token, symbol, direction, quantity)
        if problem:
            return self._refuse_large(order_request, f"unauthorized:{problem}")

        parent = self._open_algo_parent(order_request)
        logger.info("SmartRouter: running %.2f lots %s %s as an algo (parent=%s)", quantity, side, symbol, parent.key)
        try:
            algo_id = await self._algo.submit_auto(
                symbol=symbol,
                side=side,
                total_quantity=quantity,
                strategy_id=parent.key,
            )
        except Exception as exc:
            self._pending_algo_orders.pop(parent.key, None)
            logger.exception("Router: algo launch raised for parent=%s", parent.key)
            return self._refuse_large(order_request, f"algo_delegation_disabled:launch_failed:{type(exc).__name__}")
        if algo_id is None:
            self._pending_algo_orders.pop(parent.key, None)
            return self._refuse_large(order_request, f"algo_delegation_disabled:no_algo_for_qty={quantity:.2f}")
        parent.algo_id = algo_id
        self._total_routed += 1

        return {
            "status": "algo_submitted",
            "algo_id": algo_id,
            "quantity": quantity,
            "symbol": symbol,
            "direction": direction,
            "broker": "algo_manager",
            "reason": f"large_order_delegated:qty={quantity:.2f}",
        }

    def _algo_fully_wired(self) -> bool:
        ctx = self._algo_context
        return (
            ctx is not None
            and ctx.risk_manager is not None
            and ctx.data_orchestrator is not None
            and ctx.fill_sink is not None
        )

    @staticmethod
    def _refuse_large(order_request: dict[str, Any], reason: str) -> dict[str, Any]:
        logger.error(
            "Router: REFUSED large order %s %s qty=%s — %s; nothing sent",
            order_request.get("symbol", "?"),
            order_request.get("direction", "?"),
            order_request.get("quantity"),
            reason,
        )
        return {"status": "rejected", "reason": reason, "broker": "none"}

    def _on_algo_done(self, report: Any) -> None:
        """Drop the parent context when its algo ends, and say how it ended."""
        for key, parent in list(self._pending_algo_orders.items()):
            if parent.algo_id == getattr(report, "algo_id", None):
                self._pending_algo_orders.pop(key, None)
                status = getattr(getattr(report, "status", None), "value", "?")
                log = logger.info if status == "completed" else logger.error
                log(
                    "Router: algo %s for parent %s ended %s — filled %.4f/%.4f, position=%s%s",
                    parent.algo_id,
                    key,
                    status,
                    parent.filled_quantity,
                    parent.total_quantity,
                    parent.position_id,
                    f", stop_reason={report.stop_reason}" if getattr(report, "stop_reason", "") else "",
                )

    def _open_algo_parent(self, order_request: dict[str, Any]) -> _AlgoParent:
        """Register a large order this router will run; its children must match it."""
        features = order_request.get("features") or {}

        def _num(value: Any, default: float) -> float:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return default
            return number if math.isfinite(number) else default

        parent = _AlgoParent(
            key=f"smart_router:{uuid.uuid4()}",
            symbol=str(order_request.get("symbol") or ""),
            direction="long" if normalise_side(order_request.get("direction")) == "BUY" else "short",
            total_quantity=float(order_request["quantity"]),
            decision_id=str(order_request.get("decision_id") or ""),
            confidence=_num(order_request.get("confidence"), 0.0),
            probability=_num(order_request.get("probability"), 0.5),
            sentiment=_num(order_request.get("sentiment"), 0.0),
            impact=_num(order_request.get("impact"), 0.0),
            ofi=_num(features.get("order_flow_imbalance"), 0.0),
            stop_loss=_positive_finite(order_request.get("stop_loss")),
            take_profit=_positive_finite(order_request.get("take_profit")),
        )
        self._pending_algo_orders[parent.key] = parent
        return parent

    @staticmethod
    def _refuse_child(parent_key: str, reason: str) -> dict[str, Any]:
        logger.error("Router: algo child REFUSED (parent=%s): %s — nothing sent", parent_key or "?", reason)
        return {"status": "rejected", "reason": f"algo_child:{reason}", "broker": "none"}

    def _child_pre_send_refusal(
        self, parent: _AlgoParent, side: Any, symbol: Any, quantity: float | None
    ) -> str | None:
        """Every check a child must pass before it is priced and sized.

        These refuse in EVERY invariant mode: they are this path's own rules, not
        invariant-facade checks that only ``enforce`` turns into a refusal.
        """
        if parent.booking_failed is not None:
            return f"booking_failed:{parent.booking_failed}"
        try:
            child_side = normalise_side(side)
        except UnknownSideError:
            return f"side:unrecognised:{side!r}"
        if ("long" if child_side == "BUY" else "short") != parent.direction:
            return f"side:{child_side}_contradicts_parent_{parent.direction}"
        if not symbol or str(symbol) != parent.symbol:
            return f"symbol:{symbol!r}_is_not_parent_{parent.symbol}"
        if quantity is None:
            return "quantity:missing_or_not_positive"

        # E: the first two checks of validate_trade, re-read for every child.
        rm = self._algo_context.risk_manager if self._algo_context else None
        if rm is None:
            return "risk_manager:not_wired"
        kill_switch_reason = rm._kill_switch_refusal()
        if kill_switch_reason:
            return kill_switch_reason
        if getattr(rm, "_halt", False) or getattr(rm, "_trading_halted", False):
            return f"halted:{getattr(rm, '_halt_reason', '') or 'risk_halt'}"
        return None

    async def _submit_child_order(
        self,
        *,
        symbol: Any = None,
        side: Any = None,
        quantity: Any = None,
        order_type: str = "MARKET",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send ONE algo child, only after it is re-approved like a normal order.

        Takes exactly the keyword call ``AlgoOrder._submit_child`` makes. It
        used to take one dict, so every child died with TypeError before
        reaching a broker. ``metadata`` carries the algo's ``algo_id`` and
        ``strategy_id``, which is the parent key this router registered.

        In order, and each failure refuses the child before anything is sent:
        the child must belong to a parent this router opened and match its
        side and symbol; the kill switch and the risk halt are re-read; a fresh
        tick prices it; the router's own pre-route gates and the FIA throttle
        are re-run on that tick; and ``RiskManager.size_order`` sizes it afresh.
        A zero size, or a child above the fresh size, is refused. The child
        then carries the fresh token and the parent's ``decision_id`` through
        ``_execute_with_fallback``, which uses the token up at the send.
        """
        meta = metadata if isinstance(metadata, dict) else {}
        parent_key = str(meta.get("strategy_id") or "")
        algo_id = str(meta.get("algo_id") or "")
        parent = self._pending_algo_orders.get(parent_key)
        if self._algo_context is None:
            return self._refuse_child(parent_key, "algo_context:not_wired")
        if parent is None or (parent.algo_id is not None and parent.algo_id != algo_id):
            return self._refuse_child(parent_key, f"unknown_parent:{parent_key or algo_id or '?'}")
        if str(order_type).upper() != "MARKET":
            return self._refuse_child(parent.key, f"order_type:{order_type!r}_not_market")

        try:
            child_qty = _positive_finite(quantity)
            reason = self._child_pre_send_refusal(parent, side, symbol, child_qty)
            if reason or child_qty is None:
                return self._refuse_child(parent.key, reason or "quantity:missing_or_not_positive")
            quantity = child_qty

            orch = self._algo_context.data_orchestrator
            if orch is None:
                return self._refuse_child(parent.key, "data_orchestrator:not_wired")
            tick = orch.get_latest_tick(parent.symbol)
            if tick is None:
                return self._refuse_child(parent.key, "tick:missing")
            tick_ts = _epoch(getattr(tick, "timestamp", None))
            mid = _positive_finite(getattr(tick, "mid", None))
            bid = _positive_finite(getattr(tick, "bid", None))
            ask = _positive_finite(getattr(tick, "ask", None))
            if tick_ts is None or mid is None or bid is None or ask is None:
                return self._refuse_child(parent.key, "tick:unpriceable")
            # B: refuse a stale or future-dated tick here, in every mode. The
            # check inside size_order (enforce_pre_trade) refuses only in
            # enforce mode, and never refuses a future tick.
            stale_after = _risk_staleness_budget_s()
            age_s = time.time() - tick_ts
            if age_s > stale_after:
                return self._refuse_child(parent.key, f"tick:stale:{age_s:.1f}s>{stale_after:.1f}s")
            if age_s < -_FUTURE_TICK_TOLERANCE_S:
                return self._refuse_child(parent.key, f"tick:future:{-age_s:.1f}s_ahead")
            spread = ask - bid

            gate = self._pre_route_gate(
                _spread_to_bps(spread, mid), parent.sentiment, parent.impact, parent.direction, parent.ofi
            )
            if gate is not None:
                return self._refuse_child(parent.key, gate)
            if not self._throttler.can_send("MARKET"):
                self._total_throttled += 1
                return self._refuse_child(parent.key, f"fia_throttle:{self._throttler.get_status().get('level')}")

            # A: the same sizing path as a normal order, never the parent's token.
            sized = self._algo_context.risk_manager.size_order(_ChildSizingSignal(parent, tick, tick_ts))
            approved = _positive_finite(getattr(sized, "quantity", None))
            token = getattr(sized, "risk_approval_token", "") or ""
            if approved is None or not token:
                return self._refuse_child(parent.key, f"sizing:{getattr(sized, 'reason', '') or 'zero_size'}")
            if quantity > approved + 1e-9:
                return self._refuse_child(parent.key, f"exceeds_fresh_size:{quantity:.4f}>{approved:.4f}")
        except Exception as exc:
            logger.exception("Router: algo child check raised before any send (parent=%s)", parent.key)
            return self._refuse_child(parent.key, f"check_failed:{type(exc).__name__}")

        order_request = {
            "order_id": str(uuid.uuid4()),
            "signal_id": parent.key,
            "symbol": parent.symbol,
            "direction": parent.direction,
            "quantity": quantity,
            "order_type": "MARKET",
            "mid_price": mid,
            "bid": bid,
            "ask": ask,
            "spread": spread,
            "confidence": parent.confidence,
            "sentiment": parent.sentiment,
            "impact": parent.impact,
            "features": {},
            "lineage_id": parent.key,
            "risk_approval_token": token,
            "decision_id": parent.decision_id,
            "is_child_order": True,
            "algo_id": algo_id,
        }

        ranked = self._rank_brokers(parent.direction, parent.ofi, parent.sentiment)
        if not ranked:
            return self._refuse_child(parent.key, "no_brokers_available")

        decision = RoutingDecision(
            decision_id=str(uuid.uuid4()),
            order_id=order_request["order_id"],
            selected_broker=ranked[0][0],
            fallback_chain=[b for b, _ in ranked[1:]],
            scores={b: round(s, 4) for b, s in ranked},
            ofi=parent.ofi,
            sentiment_score=parent.sentiment,
            impact_score=parent.impact,
            spread_bps=_spread_to_bps(spread, mid),
            reason=f"child_order:algo={algo_id}",
        )
        self._decisions.append(decision)
        parent.children_sent += 1

        # _execute_with_fallback records the broker's fill statistics once; the
        # second record_fill that used to follow here double-counted them.
        result = await self._execute_with_fallback(order_request, ranked, decision)
        if result.get("status") == "filled":
            await self._book_child_fill(parent, result)
        return result

    async def _book_child_fill(self, parent: _AlgoParent, fill: dict[str, Any]) -> None:
        """Book a confirmed child fill into the parent's ONE aggregated position.

        The first fill opens the position: the parent's stop and target are
        applied, and ``notify_position_opened`` is called once. Later fills
        update the same position through ``PositionTracker.update_position``,
        and ``entry_price`` becomes the volume-weighted average of all fills.

        Never raises. A failure here comes after a confirmed fill, so the fill
        is still returned to the algo (it really executed; it is not an unknown
        outcome). The failure is logged at CRITICAL, and the latch refuses every
        later child of this parent.
        """
        try:
            quantity = _positive_finite(fill.get("quantity"))
            price = _positive_finite(fill.get("fill_price"))
            if quantity is None or price is None:
                raise ValueError(f"fill without a bookable size/price: {fill!r}")
            parent.filled_quantity += quantity
            parent.filled_notional += quantity * price
            vwap = parent.filled_notional / parent.filled_quantity

            sink = self._algo_context.fill_sink if self._algo_context else None
            if sink is None:
                raise RuntimeError("no fill sink wired")
            if parent.position_id is None:
                from execution.position_tracker import Position

                parent.position_id = f"algo-{uuid.uuid4()}"
                # Exposure is real from this fill on: tell risk first and once.
                self._algo_context.risk_manager.notify_position_opened(parent.symbol)
                opened = await sink.add_position(
                    Position(
                        id=parent.position_id,
                        symbol=parent.symbol,
                        side=parent.direction,
                        quantity=parent.filled_quantity,
                        entry_price=vwap,
                        current_price=price,
                        stop_loss=parent.stop_loss,
                        take_profit=parent.take_profit,
                    )
                )
                if opened is False:
                    raise RuntimeError(f"tracker refused to open {parent.position_id}")
            else:
                updated = await sink.update_position(
                    parent.position_id,
                    quantity=parent.filled_quantity,
                    entry_price=vwap,
                    current_price=price,
                )
                if updated is False:
                    raise RuntimeError(f"tracker has no position {parent.position_id}")
        except Exception as exc:
            parent.booking_failed = f"{type(exc).__name__}"
            logger.critical(
                "Router: algo child FILLED but BOOKING FAILED (parent=%s, position=%s, filled %.4f/%.4f): %s — "
                "later children refused; reconcile the position with the broker",
                parent.key,
                parent.position_id,
                parent.filled_quantity,
                parent.total_quantity,
                exc,
            )

    # ── Pre-routing gates ─────────────────────────────────────────────────────

    def _pre_route_gate(
        self,
        spread_bps: float,
        sentiment_score: float,
        impact_score: float,
        direction: str,
        ofi: float,
    ) -> str | None:
        """
        Return rejection reason string if order should not be routed.
        Return None if routing should proceed.
        """
        # Spread too wide
        if spread_bps > _MAX_SPREAD_BPS:
            logger.warning(
                "Router: spread %.1f bps > max %.1f bps — rejecting",
                spread_bps,
                _MAX_SPREAD_BPS,
            )
            return f"spread_too_wide:{spread_bps:.1f}bps"

        # Extreme sentiment — news blackout
        if abs(sentiment_score) > _SENT_BLACKOUT_THRESH:
            logger.warning(
                "Router: extreme sentiment %.3f — news blackout active",
                sentiment_score,
            )
            return f"sentiment_blackout:{sentiment_score:.3f}"

        # High macro impact
        if impact_score > _IMPACT_BLACKOUT:
            logger.warning(
                "Router: macro impact %.3f > threshold %.3f — blocking",
                impact_score,
                _IMPACT_BLACKOUT,
            )
            return f"macro_impact_blackout:{impact_score:.3f}"

        # OFI strongly against direction — adverse microstructure
        if direction == "long" and ofi < -0.70:
            logger.warning("Router: OFI=%.3f strongly against long — rejecting", ofi)
            return f"adverse_ofi:{ofi:.3f}"
        if direction == "short" and ofi > 0.70:
            logger.warning("Router: OFI=%.3f strongly against short — rejecting", ofi)
            return f"adverse_ofi:{ofi:.3f}"

        return None

    # ── Broker ranking ────────────────────────────────────────────────────────

    def _rank_brokers(
        self,
        direction: str,
        ofi: float,
        sentiment_score: float,
    ) -> list[tuple[str, float]]:
        """Return list of (broker_id, score) sorted descending, circuit-open excluded."""
        ranked = []
        for broker_id, state in self._states.items():
            state.check_circuit_reset()
            if state.circuit_open:
                logger.debug("Router: broker=%s circuit open — excluded", broker_id)
                continue
            score = state.routing_score(direction, ofi, sentiment_score)
            ranked.append((broker_id, score))
        ranked.sort(key=lambda x: x[1], reverse=True)
        return ranked

    # ── Execution with fallback ───────────────────────────────────────────────

    async def _execute_with_fallback(
        self,
        order_request: dict[str, Any],
        ranked: list[tuple[str, float]],
        decision: RoutingDecision,
    ) -> dict[str, Any]:
        # Keep the authorization fields stable while broker calls await; each
        # venue also receives its own mapping, not one it can alter for another.
        order_request = dict(order_request)
        # A chain that can reach a live venue must atomically consume an actual
        # approval, independent of the invariant facade's monitor/off setting.
        # An unrecognized or missing broker is treated as live.
        try:
            from core.live_order_gate import is_paper_broker

            # Freeze venues: another task can reconfigure the router while a
            # prior broker call is awaiting its acknowledgement.
            venues = {broker_id: self._brokers.get(broker_id) for broker_id, _ in ranked}
            if any(not is_paper_broker(venue) for venue in venues.values()):
                from risk import approval_tokens

                token = order_request.get("risk_approval_token")
                decision_id = order_request.get("decision_id")
                if (
                    not isinstance(token, str)
                    or not token.strip()
                    or not isinstance(decision_id, str)
                    or not decision_id.strip()
                ):
                    return {"status": "rejected", "reason": "unauthorized:missing_token_or_decision", "broker": "none"}
                problem = approval_tokens.consume(
                    token,
                    order_request.get("symbol"),
                    order_request.get("side") or order_request.get("direction"),
                    order_request.get("quantity"),
                )
                if problem is not None:
                    logger.critical("Router BLOCKED order %s: %s", order_request.get("order_id"), problem)
                    return {"status": "rejected", "reason": f"unauthorized:{problem}", "broker": "none"}
            else:
                # Preserve the existing mode-aware behavior for paper-only chains.
                from invariants.enforcement import enforce_order_authorization

                _auth = enforce_order_authorization(order_request, consume=True)
                if _auth.allowed is not True:
                    logger.critical("Router BLOCKED order %s: %s", order_request.get("order_id"), _auth.reason)
                    return {"status": "rejected", "reason": f"unauthorized:{_auth.reason}", "broker": "none"}
        except Exception as _auth_exc:
            # An unavailable control is not permission to submit, in any mode.
            logger.error("Router: authorization check raised %s — blocking order", type(_auth_exc).__name__)
            return {"status": "rejected", "reason": "unauthorized:check_failed", "broker": "none"}

        last_error = "unknown"
        for broker_id, score in ranked:
            t0 = time.monotonic()
            try:
                result = await asyncio.wait_for(
                    venues[broker_id].place_order(dict(order_request)),
                    timeout=_ORDER_TIMEOUT_S,
                )
                latency_ms = (time.monotonic() - t0) * 1000

                if not isinstance(result, dict):
                    self._states[broker_id].record_error()
                    return {"status": "unknown", "reason": "malformed_acknowledgement", "broker": broker_id}
                if result.get("status") == "filled":
                    values = (result.get("fill_price"), result.get("quantity"))
                    if (
                        not isinstance(result.get("order_id"), str)
                        or not result["order_id"].strip()
                        or any(
                            isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            or not math.isfinite(value)
                            or value <= 0
                            for value in values
                        )
                    ):
                        self._states[broker_id].record_error()
                        return {
                            **result,
                            "status": "unknown",
                            "reason": "incomplete_fill_evidence",
                            "broker": broker_id,
                        }
                    self._total_filled += 1
                    fill_price = float(result["fill_price"])
                    expected = order_request.get(
                        "ask" if order_request.get("direction") == "long" else "bid",
                        fill_price,
                    )
                    slippage_bps = abs(fill_price - expected) / expected * 10000 if expected > 0 else 0.0
                    self._states[broker_id].record_fill(latency_ms, slippage_bps)
                    # Record the sent message for FIA 3.4 sliding-window accounting.
                    self._throttler.record_message(order_request.get("order_type", "order"))
                    logger.info(
                        "Router: FILL broker=%s score=%.3f latency=%.1fms slip=%.2fbps",
                        broker_id,
                        score,
                        latency_ms,
                        slippage_bps,
                    )
                    return {
                        **result,
                        "broker": broker_id,
                        "latency_ms": latency_ms,
                        "routing_score": score,
                    }

                # Only a definitive rejection permits another submission.
                # Partial/pending/unknown responses can already hold exposure.
                self._states[broker_id].record_error()
                if result.get("status") != "rejected":
                    return {**result, "status": result.get("status") or "unknown", "broker": broker_id}
                last_error = result.get("reason", "broker_non_fill")
                logger.warning(
                    "Router: broker=%s non-fill: %s — trying fallback",
                    broker_id,
                    last_error,
                )

            except TimeoutError:
                self._states[broker_id].record_error()
                # A timeout is an UNKNOWN outcome — the order may have filled
                # while the response was slow. Do NOT try the next broker;
                # re-routing would risk a duplicate fill. Return immediately and
                # let the caller reconcile against the broker.
                logger.error(
                    "Router: broker=%s timed out after %.1fs — NOT re-routing "
                    "(order outcome unknown, manual reconciliation required)",
                    broker_id,
                    _ORDER_TIMEOUT_S,
                )
                return {
                    "status": "unknown",
                    "reason": f"timeout:{broker_id}",
                    "broker": broker_id,
                }
            except (RuntimeError, ConnectionError, ValueError) as exc:
                self._states[broker_id].record_error()
                logger.error("Router: broker=%s submission outcome unknown: %s", broker_id, exc)
                return {"status": "unknown", "reason": f"submission_error:{broker_id}", "broker": broker_id}

        logger.critical("Router: ALL brokers failed. last_error=%s", last_error)
        return {
            "status": "rejected",
            "reason": f"all_brokers_failed:{last_error}",
            "broker": "none",
        }

    # ── Lineage ───────────────────────────────────────────────────────────────

    def _write_routing_lineage(self, decision: RoutingDecision, order: dict[str, Any]) -> None:
        if self._lineage is None:
            return
        try:
            self._lineage.record_signal(
                direction=f"ROUTE:{order.get('direction', '?')}→{decision.selected_broker}",
                confidence=float(order.get("confidence", 0.0)),
                probability=0.0,
                features_hash="",
                model_version=f"smart_router:ofi={decision.ofi:.3f}",
                lineage_id=decision.decision_id,
                symbol=order.get("symbol", "XAU_USD"),
            )
        except (RuntimeError, AttributeError, OSError, TypeError) as exc:
            logger.debug("Router lineage write failed: %s", exc)

    # ── Diagnostics ───────────────────────────────────────────────────────────

    def _explain_selection(self, broker_id: str, ofi: float, sentiment: float) -> str:
        state = self._states.get(broker_id)
        if not state:
            return "only_available"
        reasons = []
        if state.ema_latency_ms < 50:
            reasons.append("low_latency")
        if state.fill_rate > 0.97:
            reasons.append("high_fill_rate")
        if state.avg_slippage_bps < 3:
            reasons.append("low_slippage")
        if abs(ofi) > 0.3:
            reasons.append(f"ofi_aligned:{ofi:.2f}")
        if abs(sentiment) < 0.2:
            reasons.append("neutral_sentiment")
        return ",".join(reasons) if reasons else "best_composite_score"

    def metrics(self) -> dict[str, Any]:
        active_algos = self._algo.get_all_active()
        return {
            "total_routed": self._total_routed,
            "total_filled": self._total_filled,
            "total_throttled": self._total_throttled,
            "fill_rate": self._total_filled / max(self._total_routed, 1),
            "algo_active_orders": len(active_algos),
            "algo_orders": active_algos,
            "throttle": self._throttler.get_status(),
            "brokers": {
                bid: {
                    "ema_latency_ms": round(s.ema_latency_ms, 2),
                    "fill_rate": round(s.fill_rate, 4),
                    "avg_slippage_bps": round(s.avg_slippage_bps, 3),
                    "reliability": round(s.reliability, 4),
                    "circuit_open": s.circuit_open,
                    "total_orders": s.total_orders,
                    "total_errors": s.total_errors,
                }
                for bid, s in self._states.items()
            },
        }


# ── Helpers ───────────────────────────────────────────────────────────────────


def _ofi_alignment(ofi: float, direction: str) -> float:
    """
    Return [0, 1] score for how well OFI aligns with trade direction.
    OFI > 0 = buy pressure, OFI < 0 = sell pressure.
    """
    if direction == "long":
        return (ofi + 1.0) / 2.0  # +1 OFI → 1.0, -1 OFI → 0.0
    if direction == "short":
        return (-ofi + 1.0) / 2.0  # -1 OFI → 1.0, +1 OFI → 0.0
    return 0.5


def _spread_to_bps(spread_usd: float, mid: float) -> float:
    if mid <= 0:
        return 0.0
    return (spread_usd / mid) * 10000
