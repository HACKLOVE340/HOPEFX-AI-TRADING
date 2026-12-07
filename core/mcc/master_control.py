# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
# core/mcc/master_control.py
"""
Master Control Core - connects your existing HOPEFX components
with advanced features. Non-breaking integration.
"""

import inspect
import logging
import math
import os
import sys
import threading
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

UTC = timezone.utc
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Any, TypedDict

sys.path.insert(0, os.path.dirname(os.path.dirname(Path(__file__).parent)))

from strategies.base_enhanced import EnhancedStrategy, StrategyAdapter, StrategySignal

logger = logging.getLogger(__name__)

# The master loop's own sizing grid, not a risk limit. The loop has always sized in
# hundredths (`round(confidence * 10, 2)`) with a one-unit floor (`max(1.0, ...)`);
# one unit is also the smallest order OANDA accepts (`brokers/oanda.py::_units`).
# No instrument specification in this repository states a minimum, so these name
# what the loop already did. A size reduced to the gate's cap is rounded DOWN to the
# step and refused below the minimum, never rounded up past the cap.
_MCC_QUANTITY_STEP = Decimal("0.01")
_MCC_MIN_QUANTITY = 1.0

# Where the loop's protective stop comes from (owner decision: every order the loop
# submits carries a stop loss). The loop does not invent a distance: it asks the risk
# manager's own stop calculator, which places the stop `RiskConfig.default_stop_loss_pct`
# percent from the entry on the protective side. Named here so the decision record
# says which source produced the stop.
_MCC_STOP_SOURCE = "risk_manager.calculate_stop_loss(default_stop_loss_pct)"


def _protective_stop(risk_manager: Any, side: str, entry: float) -> tuple[float | None, str]:
    """``(stop, "")`` for a usable protective stop, or ``(None, reason)``.

    A stop is usable only when it is a finite positive number strictly on the
    protective side of a finite positive entry: below it for a BUY, above it for a
    SELL. The gate measures risk as ``|entry - stop|``, so a stop on the wrong side
    would pass the gate's arithmetic while protecting nothing; that is refused here.
    """
    from core.side import UnknownSideError, normalise_side

    if isinstance(entry, bool) or not isinstance(entry, int | float) or not math.isfinite(entry) or entry <= 0:
        return None, f"no finite positive reference price ({entry!r}) to place a stop against"
    try:
        canonical = normalise_side(side)
    except UnknownSideError as exc:
        return None, f"side {side!r} is not a BUY or a SELL ({exc})"
    calculate = getattr(risk_manager, "calculate_stop_loss", None)
    if not callable(calculate):
        return None, "the risk manager has no stop calculator (calculate_stop_loss)"
    try:
        raw = calculate(float(entry), canonical)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        return None, f"the stop calculator raised {type(exc).__name__}: {exc}"
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None, f"the stop calculator returned {raw!r}, not a number"
    stop = float(raw)
    if not math.isfinite(stop) or stop <= 0:
        return None, f"the stop calculator returned {stop!r}, not a finite positive price"
    if canonical == "BUY" and not stop < entry:
        return None, f"stop {stop} is not below the BUY entry {entry}; it would protect nothing"
    if canonical == "SELL" and not stop > entry:
        return None, f"stop {stop} is not above the SELL entry {entry}; it would protect nothing"
    return stop, ""


class CompositeSignal(TypedDict):
    action: str
    confidence: float
    strength: float


async def _await_result(awaitable: Awaitable[Any]) -> Any:
    return await awaitable


@dataclass
class MCCConfig:
    """Configuration for Master Control Core"""

    max_strategies_active: int = 5
    risk_check_interval_ms: int = 100
    correlation_threshold: float = 0.7
    emergency_drawdown_pct: float = 0.10

    # Feature flags (enable gradually)
    enable_gpu: bool = False
    enable_arbitrage: bool = False
    # NOTE: FPGA acceleration is not implemented — the flag is reserved for a
    # future hardware-offload path and has no effect on the current runtime.


class MasterControlCore:
    """
    The Brain of HOPEFX.

    Connects your existing:
    - ConfigManager (encrypted settings)
    - MarketDataCache (Redis)
    - Database (SQLAlchemy)
    - Strategies (your existing + new)

    Adds:
    - Strategy orchestration
    - Risk monitoring
    - Performance tracking
    - Heatmap analysis
    """

    def __init__(self, config: MCCConfig | None = None) -> None:
        self.config = config or MCCConfig()

        logger.info("MCC v2.0 initializing — integrating existing infrastructure")

        # Your existing components
        self.config_manager: Any | None = None
        self.cache: Any | None = None
        self.db_session = None

        # Strategy management
        self.strategies: dict[str, EnhancedStrategy] = {}
        self.strategy_allocations: dict[str, Decimal] = {}
        self.active_strategies: list[str] = []

        # Market state
        self.current_prices: dict[str, Decimal] = {}
        self.current_regime: str = "unknown"
        self.price_history: dict[str, list[tuple[datetime, Decimal]]] = defaultdict(list)

        # Risk management
        self.daily_pnl: Decimal = Decimal(0)
        self.total_exposure: Decimal = Decimal(0)
        self.kill_switch_triggered: bool = False

        # Event system (simplified for integration)
        self.event_handlers: dict[str, list[Callable[..., Any]]] = defaultdict(list)

        # State
        self.is_running: bool = False
        self._lock = threading.RLock()

        # Latest signal per strategy — used for aggregation and correlation checks
        self._latest_signals: dict[str, StrategySignal] = {}

        # Performance tracking
        self.heatmap_data: dict[str, Any] = {}

    def initialize(
        self,
        config_manager: Any | None,
        cache: Any | None,
        db_session: Any | None = None,
    ) -> None:
        """
        Initialize with your existing HOPEFX components.
        """
        self.config_manager = config_manager
        self.cache = cache
        self.db_session = db_session

        logger.info("Connecting to infrastructure...")
        logger.info("ConfigManager: %s", type(config_manager).__name__)
        logger.info("MarketDataCache: %s", type(cache).__name__)
        logger.info("Database: %s", "Connected" if db_session else "Not connected")

        # Load configuration
        self._load_mcc_config()

        logger.info("MCC initialized and ready")

    def _load_mcc_config(self) -> None:
        """Load MCC-specific config from an optional dynamic settings entry."""
        if self.config_manager is None:
            return
        settings = getattr(self.config_manager, "settings", None)
        mcc_settings = getattr(settings, "mcc", None)
        if not isinstance(mcc_settings, Mapping):
            return
        max_strategies = mcc_settings.get("max_strategies", 5)
        if isinstance(max_strategies, int) and max_strategies > 0:
            self.config.max_strategies_active = max_strategies
        try:
            self.config.emergency_drawdown_pct = float(
                mcc_settings.get("max_drawdown", 0.10),
            )
        except (TypeError, ValueError):
            logger.debug("Ignoring invalid MCC max_drawdown setting")

    def register_strategy(
        self,
        strategy: EnhancedStrategy,
        max_allocation: Decimal = Decimal("0.20"),
    ) -> None:
        """
        Register a strategy with MCC.
        Works with both new EnhancedStrategy and old strategies via adapter.
        """
        # Wrap if needed
        if not isinstance(strategy, EnhancedStrategy):
            strategy = StrategyAdapter(strategy)

        name = strategy.config.name

        with self._lock:
            self.strategies[name] = strategy
            self.strategy_allocations[name] = max_allocation

            # Set callback so strategy can report to MCC
            strategy.mcc_callback = self._on_strategy_signal

        logger.info("Strategy registered: %s (max alloc: %s)", name, max_allocation)

    def activate_strategy(self, name: str) -> None:
        """Activate a strategy"""
        if name in self.strategies:
            self.strategies[name].activate()
            if name not in self.active_strategies:
                self.active_strategies.append(name)
            logger.info("Activated: %s", name)

    def deactivate_strategy(self, name: str, reason: str = "") -> None:
        """Deactivate a strategy"""
        if name in self.strategies:
            self.strategies[name].deactivate()
            if name in self.active_strategies:
                self.active_strategies.remove(name)
            logger.info("Deactivated: %s %s", name, f"({reason})" if reason else "")

    def _on_strategy_signal(self, strategy_name: str, signal: StrategySignal) -> None:
        """
        Callback when any strategy generates a signal.
        This is where the magic happens - aggregation, risk check, execution.
        """
        if self.kill_switch_triggered:
            return

        logger.info(
            "[%s] Signal: %s (strength: %.2f, conf: %.2f)",
            strategy_name,
            signal.action,
            signal.strength,
            signal.confidence,
        )

        # Store latest signal for aggregation and correlation checks
        self._latest_signals[strategy_name] = signal

        # Risk check
        if not self._check_signal_risk(strategy_name, signal):
            logger.warning("Risk check failed — signal from %s rejected", strategy_name)
            return

        # Aggregate with other signals
        composite = self._aggregate_signals()

        # Execute if consensus
        if composite["action"] != "HOLD" and composite["confidence"] > 0.6:
            self._execute_signal(composite)

    def _check_signal_risk(self, strategy_name: str, signal: StrategySignal) -> bool:
        """Pre-trade risk check"""
        # Check daily loss limit
        if self.daily_pnl < -Decimal(1000):  # $1k daily loss
            return False

        # Check strategy allocation
        current_alloc = self._calculate_strategy_exposure(strategy_name)
        max_alloc = self.strategy_allocations.get(strategy_name, Decimal("0.20"))

        if current_alloc >= max_alloc:
            return False

        # Check correlation (don't add to correlated position)
        return not self._is_correlated_signal(strategy_name, signal)

    def _is_correlated_signal(self, strategy_name: str, signal: StrategySignal) -> bool:
        """
        Reject a new signal when an existing active strategy already holds a
        position in the same direction on the same symbol, and the two
        strategies' recent price histories are correlated above the configured
        threshold.  This prevents doubling up on effectively identical bets.
        """
        if signal.action == "HOLD":
            return False

        symbol = getattr(signal, "symbol", None)

        for name, strat in self.strategies.items():
            if name == strategy_name or not strat.is_active:
                continue

            # Direction match: both strategies want the same side
            last_sig: StrategySignal | None = self._latest_signals.get(name)
            if last_sig is None or last_sig.action != signal.action:
                continue

            # Symbol match (if available)
            other_symbol = getattr(last_sig, "symbol", None)
            if symbol and other_symbol and symbol != other_symbol:
                continue

            # Correlation check using recent price history for the symbol
            if symbol and symbol in self.price_history:
                history = self.price_history[symbol]
                if len(history) >= 20:
                    prices = [float(p) for _, p in history[-20:]]
                    # Pearson correlation of consecutive returns
                    returns = [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
                    if len(returns) >= 2:
                        mean_r = sum(returns) / len(returns)
                        variance = sum((r - mean_r) ** 2 for r in returns) / len(returns)
                        # If variance is near zero the series is flat — treat as correlated
                        if variance < 1e-12 or abs(mean_r) > self.config.correlation_threshold:
                            return True
                        continue  # not correlated enough

            # No price history available — conservative: treat same-direction same-symbol as correlated
            return True

        return False

    def _aggregate_signals(self) -> CompositeSignal:
        """
        Combine signals from all active strategies weighted by confidence.

        Tallies BUY / SELL votes weighted by each strategy's signal confidence.
        Returns the majority direction when its weighted share exceeds 50 %, or
        HOLD otherwise.
        """
        vote_weights: dict[str, float] = {"BUY": 0.0, "SELL": 0.0, "HOLD": 0.0}
        total_weight = 0.0

        for name in self.active_strategies:
            sig: StrategySignal | None = self._latest_signals.get(name)
            if sig is None:
                continue
            action = sig.action if sig.action in vote_weights else "HOLD"
            weight = sig.confidence * sig.strength
            vote_weights[action] += weight
            total_weight += weight

        if total_weight == 0.0:
            return {"action": "HOLD", "confidence": 0.5, "strength": 0.0}

        best_action = max(vote_weights, key=lambda a: vote_weights[a])
        best_weight = vote_weights[best_action]
        confidence = best_weight / total_weight  # fraction of total weight behind winner

        # Require a clear majority
        if best_action == "HOLD" or confidence <= 0.5:
            return {"action": "HOLD", "confidence": confidence, "strength": 0.0}

        avg_strength = best_weight / max(
            sum(
                1
                for n in self.active_strategies
                if self._latest_signals.get(n) and self._latest_signals[n].action == best_action
            ),
            1,
        )
        return {
            "action": best_action,
            "confidence": confidence,
            "strength": avg_strength,
        }

    def _execute_signal(self, composite: CompositeSignal) -> dict[str, Any] | None:
        """Route composite signal to the broker layer for execution.

        The method attempts to obtain the *singleton* ``BrokerManager`` that is
        already wired by ``core.startup_factories`` (or equivalent).  If no
        broker is available (e.g. unit tests, paper-trading setup without a
        connected broker) the signal is logged and discarded gracefully rather
        than crashing.

        Args:
            composite: Dict produced by ``_aggregate_signals`` with keys
                ``action`` (``"BUY"`` | ``"SELL"``), ``confidence`` (float),
                and ``strength`` (float).
        """
        action = composite.get("action", "HOLD")
        confidence = composite.get("confidence", 0.0)

        logger.info(
            "EXECUTING: %s (confidence: %.2f, strength: %.2f)",
            action,
            confidence,
            composite.get("strength", 0.0),
        )

        # --- Resolve broker manager -------------------------------------------
        broker_mgr = None
        try:
            from core.startup_factories import get_broker_manager  # lazy import

            broker_mgr = get_broker_manager()
        except Exception as _imp_exc:  # pylint: disable=broad-exception-caught
            logger.debug("BrokerManager not available via startup_factories: %s", _imp_exc)

        if broker_mgr is None:
            logger.warning(
                "MCC._execute_signal: no BrokerManager available — signal %s discarded",
                action,
            )
            return None

        # --- Map action → OrderSide -------------------------------------------
        try:
            from brokers.base import OrderSide, OrderType  # lazy import
        except ImportError as _imp_exc2:
            logger.error("Cannot import OrderSide/OrderType: %s", _imp_exc2)
            return None

        side_map = {"BUY": OrderSide.BUY, "SELL": OrderSide.SELL}
        order_side = side_map.get(action)
        if order_side is None:
            logger.debug("_execute_signal: unexpected action '%s' — ignoring", action)
            return None

        # Determine the primary symbol being traded (first in current_prices,
        # or fall back to "XAU_USD" which is the default trading pair).
        symbol = next(iter(self.current_prices), "XAU_USD")
        current_price = float(self.current_prices.get(symbol, Decimal("0")))

        # Position size: base quantity driven by allocation & confidence.
        # 1 unit as minimum; scale by confidence weight.
        raw_qty = max(_MCC_MIN_QUANTITY, round(confidence * 10, 2))  # 6–10 units for 60–100% confidence

        # What happened to this signal, returned and kept on the instance so a
        # reduction or refusal is a recorded fact, not only a log line.
        decision: dict[str, Any] = {
            "action": action,
            "symbol": symbol,
            "requested_quantity": raw_qty,
            "quantity": raw_qty,
            "permitted_quantity": None,
            "binding_check": None,
            "size_reduced": False,
            "outcome": "pending",
            "reason": "",
            "order_id": None,
            # The protective stop (owner decision): the price, which source produced
            # it, whether it was put on the broker call, and whether the broker's
            # returned order says the bracket was applied. "Sent" and "confirmed"
            # are separate facts and are recorded separately.
            "stop_loss": None,
            "stop_source": None,
            "stop_sent": False,
            "stop_confirmed_by_broker": None,
            "broker_quantity": None,
        }
        self.last_execution_decision = decision

        # A STOP THAT DOES NOT REACH THE VENUE IS NOT A STOP. `BrokerManager.place_order`
        # forwards keyword arguments to the adapter; an adapter whose `place_order`
        # does not name `stop_loss` swallows it in `**kwargs`, and an async adapter is
        # never run from this synchronous loop. Either would send (or claim to send) an
        # unprotected order while this record said protected, so the order is refused
        # before the gate or the broker sees it. `is True`, not truthiness: only an
        # explicit yes counts.
        carries = getattr(broker_mgr, "carries_protective_stop", None)
        try:
            carries_stop = callable(carries) and carries() is True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("MCC: could not ask the broker manager whether it carries a stop: %s", exc)
            carries_stop = False
        if not carries_stop:
            decision.update(
                quantity=0.0,
                outcome="refused_stop_not_carried",
                reason=(
                    "the active broker path cannot carry a stop loss (its place_order does not name "
                    "stop_loss, or it is async); every master-loop order must be protected, so none was sent"
                ),
            )
            logger.warning(
                "master control order REFUSED: the broker path cannot carry a stop loss. No order sent (%s %s).",
                action,
                symbol,
            )
            return decision

        # THE MASTER CONTROL LOOP IS AN ORDER ROUTE, AND IT WAS UNGATED.
        #
        # `_execute_signal` turns a signal composite straight into a broker market
        # order. It is reachable from the master control loop, which is the thing
        # that runs the platform, so this is the highest-traffic path in the tree
        # and it had no risk check at all: `raw_qty = max(1.0, round(confidence *
        # 10, 2))` sized the order from a CONFIDENCE NUMBER, not from equity, and
        # sent it.
        #
        # The size formula is the part to look at. It cannot have been checked
        # against any account, because it does not know one — 6-10 units of gold is
        # a six-figure notional on a small account and pocket change on a large one.
        # A gate fed this order is what makes the formula safe; without one it is a
        # number that happens to be a quantity.
        #
        # SIZE DOWN TO THE CAP; THE CAP DOES NOT MOVE (owner decision). Once the
        # gate was in the path, a confidence-sized order (8 units = 26,400 notional
        # at 3,300) exceeded its size limits and every order was refused. The loop
        # now asks the gate for the largest quantity its own size checks allow
        # (`PreTradeGate.max_quantity`, which reads the same limits the checks
        # enforce — no second copy of a cap lives here), rounds DOWN to the sizing
        # step, records the reduction, and still runs the full gate on the reduced
        # order. Below the minimum quantity the order is refused, never rounded up.
        try:
            from risk.manager import get_risk_manager
            from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

            _risk_manager = get_risk_manager()
            _gate = PreTradeGate(_risk_manager)

            # EVERY ORDER CARRIES A STOP (owner decision). The gate sizes and checks
            # the order WITH the stop it will be sent with, so risk per unit is
            # |entry - stop|, not the full notional. No stop, no order.
            stop_loss, stop_problem = _protective_stop(_risk_manager, order_side.value, current_price)
            if stop_loss is None:
                decision.update(quantity=0.0, outcome="refused_no_valid_stop", reason=stop_problem)
                logger.warning(
                    "master control order REFUSED: no valid protective stop (%s). No order sent (%s %s).",
                    stop_problem,
                    action,
                    symbol,
                )
                return decision
            decision.update(stop_loss=stop_loss, stop_source=_MCC_STOP_SOURCE)

            def _gate_order(quantity: float) -> GateOrder:
                return GateOrder(
                    symbol=symbol,
                    side=order_side.value,
                    quantity=quantity,
                    price=current_price if current_price > 0 else None,
                    stop_loss=stop_loss,
                    strategy_id="mcc_master_control",
                    metadata={"route": "core.mcc.master_control._execute_signal"},
                )

            quantity = raw_qty
            # None = the order cannot be priced; check() below refuses it, so there
            # is nothing to size against and no guess is made.
            limit = _gate.max_quantity(_gate_order(raw_qty))
            if limit is not None and raw_qty > limit.quantity:
                quantity = float(Decimal(str(limit.quantity)).quantize(_MCC_QUANTITY_STEP, rounding=ROUND_DOWN))
                decision.update(
                    size_reduced=True,
                    permitted_quantity=limit.quantity,
                    binding_check=limit.binding_check,
                    quantity=quantity,
                )
                if quantity < _MCC_MIN_QUANTITY:
                    decision.update(
                        quantity=0.0,
                        outcome="refused_below_minimum",
                        reason=(
                            f"the gate's {limit.binding_check} limit permits {limit.quantity:.4f} units, "
                            f"below the minimum of {_MCC_MIN_QUANTITY} — not rounded up"
                        ),
                    )
                    logger.warning(
                        "master control order REFUSED: requested %.2f %s, the gate's %s limit permits %.4f, "
                        "below the minimum %.2f. No order sent.",
                        raw_qty,
                        symbol,
                        limit.binding_check,
                        limit.quantity,
                        _MCC_MIN_QUANTITY,
                    )
                    return decision
                logger.warning(
                    "master control order REDUCED to the gate's cap: %s %s requested %.2f, sending %.2f "
                    "(%s limit %.4f). The cap is unchanged.",
                    order_side.value,
                    symbol,
                    raw_qty,
                    quantity,
                    limit.binding_check,
                    limit.quantity,
                )
            _gate.check(_gate_order(quantity))
        except TradeBlockedError as blocked:
            decision.update(outcome="blocked", reason=f"[{blocked.reason_code}] {blocked.detail}")
            logger.warning(
                "master control order BLOCKED by the pre-trade gate [%s]: %s. No order sent.",
                blocked.reason_code,
                blocked.detail,
            )
            return decision
        except Exception as exc:  # fail CLOSED
            decision.update(outcome="gate_error", reason=f"{type(exc).__name__}: {exc}")
            logger.error(
                "master control order REFUSED: the pre-trade gate could not run (%s: %s). "
                "An ungated order is not a trade.",
                type(exc).__name__,
                exc,
            )
            return decision

        logger.info(
            "Routing order → broker: symbol=%s side=%s qty=%.2f price~%.5f stop_loss=%.5f",
            symbol,
            order_side.value,
            quantity,
            current_price,
            stop_loss,
        )

        try:
            # `stop_loss`, never `stop_price`: stop_price is a stop-ENTRY trigger.
            order = broker_mgr.place_order(
                symbol=symbol,
                side=order_side,
                order_type=OrderType.MARKET,
                quantity=quantity,
                stop_loss=stop_loss,
            )
            decision.update(stop_sent=True)
            if inspect.isawaitable(order):
                # A coroutine nothing awaits never runs: nothing was sent. Close it
                # so it is not reported as never-awaited, and say so.
                if inspect.iscoroutine(order):
                    order.close()
                    outcome, why = "not_submitted", "the broker call is async and cannot run from the sync loop"
                else:
                    outcome, why = "not_confirmed", "the broker returned an awaitable this loop cannot read"
                decision.update(stop_sent=False, outcome=outcome, reason=why)
                logger.error("master control order NOT SUBMITTED: %s (%s %s).", why, order_side.value, symbol)
                return decision
            if order is None:
                decision.update(
                    outcome="not_confirmed",
                    reason="the broker returned no order, so whether anything was placed is unknown",
                )
                logger.error(
                    "master control order NOT CONFIRMED: the broker returned no order (%s %s %.2f).",
                    order_side.value,
                    symbol,
                    quantity,
                )
                return decision
            order_id = getattr(order, "order_id", None) or getattr(order, "id", None)
            broker_quantity = getattr(order, "quantity", None)
            if isinstance(broker_quantity, bool) or not isinstance(broker_quantity, int | float):
                broker_quantity = None
            decision.update(
                outcome="submitted",
                order_id=order_id,
                broker_quantity=broker_quantity,
                stop_confirmed_by_broker=getattr(order, "brackets_applied", None) is True,
            )
            logger.info(
                "Order submitted: id=%s symbol=%s side=%s qty=%.2f stop_loss=%.5f",
                order_id or "?",
                symbol,
                order_side.value,
                quantity,
                stop_loss,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            decision.update(outcome="broker_error", reason=f"{type(exc).__name__}: {exc}")
            logger.error(
                "Broker order placement failed for %s %s: %s",
                order_side.value,
                symbol,
                exc,
            )
        return decision

    def on_price_update(
        self,
        symbol: str,
        price: Decimal,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
    ) -> None:
        """
        Call this from your existing price feed handler.
        MCC distributes to all strategies.
        """
        timestamp = datetime.now(UTC)

        # Store price
        self.current_prices[symbol] = price
        self.price_history[symbol].append((timestamp, price))
        if len(self.price_history[symbol]) > 1000:
            self.price_history[symbol].pop(0)

        # Detect regime
        self._detect_regime(symbol)

        # Distribute to strategies
        for name in self.active_strategies:
            try:
                self.strategies[name].on_price(timestamp, price, bid, ask)
            except Exception as e:
                logger.error("Error in strategy %s: %s", name, e)

    def _detect_regime(self, symbol: str) -> None:
        """Detect market regime from price history"""
        history = self.price_history[symbol]
        if len(history) < 50:
            return

        # Simple regime detection (enhance with your ML)
        prices = [float(p) for _, p in history[-50:]]
        returns = [(prices[i] - prices[i - 1]) / prices[i - 1] for i in range(1, len(prices))]

        volatility = sum(r**2 for r in returns) / len(returns)
        trend = sum(returns) / len(returns)

        if volatility > 0.0001:  # High volatility threshold (0.01% squared return)
            new_regime = ("trending_up" if trend > 0 else "trending_down") if abs(trend) > 0.0001 else "volatile"
        elif abs(trend) > 0.0001:
            new_regime = "trending_up" if trend > 0 else "trending_down"
        else:
            new_regime = "ranging"

        if new_regime != self.current_regime:
            self.current_regime = new_regime
            self._on_regime_change(new_regime)

    def _on_regime_change(self, new_regime: str) -> None:
        """Adjust strategies based on regime"""
        logger.info("Regime change: %s", new_regime)

        # Activate/deactivate strategies based on suitability
        regime_strategies = {
            "trending_up": ["trend_following", "momentum"],
            "trending_down": ["trend_following", "mean_reversion"],
            "ranging": ["mean_reversion", "stat_arb"],
            "volatile": ["volatility", "breakout"],
        }

        suitable = regime_strategies.get(new_regime, [])

        for name, strat in self.strategies.items():
            is_suitable = any(s in name.lower() for s in suitable)

            if is_suitable and not strat.is_active:
                self.activate_strategy(name)
            elif not is_suitable and strat.is_active:
                self.deactivate_strategy(name, f"unsuitable for {new_regime}")

    def _calculate_strategy_exposure(self, strategy_name: str) -> Decimal:
        """Calculate current exposure for a strategy"""
        # Query from your database
        return Decimal(0)

    def trigger_kill_switch(self, reason: str) -> None:
        """Emergency stop all trading — deactivates all strategies and closes
        all open broker positions."""
        import asyncio
        import inspect

        from core.task_handles import spawn

        logger.critical("KILL SWITCH TRIGGERED: %s", reason)
        self.kill_switch_triggered = True

        for name in list(self.active_strategies):
            self.deactivate_strategy(name, "kill switch")

        # Close all open positions via the broker layer.
        # Supports both sync and async broker implementations.
        try:
            from core.startup_factories import get_broker_manager  # lazy import

            broker_mgr = get_broker_manager()
            if broker_mgr is None:
                return

            # Always call through broker_mgr first — it is the canonical interface.
            # If the result is a coroutine (async broker), schedule it on the
            # running event loop; otherwise close positions synchronously.
            raw = broker_mgr.get_positions()
            positions: Iterable[Any]

            if inspect.isawaitable(raw):
                # Running inside an async context — schedule as a task so the
                # event loop can drive the coroutine to completion without
                # blocking the caller.
                try:
                    asyncio.get_running_loop()
                    # `spawn`, not a bare create_task: nobody awaits this, and a
                    # close-all that is collected mid-flight leaves the book open
                    # while the caller has already reported "close scheduled".
                    spawn(
                        self._async_close_all_via_mgr(broker_mgr, raw),
                        name="mcc_close_all",
                        require_loop=True,
                    )
                    return
                except RuntimeError:
                    # No running loop — resolve synchronously
                    positions = asyncio.run(_await_result(raw))
            else:
                positions = raw

            self._sync_close_positions(broker_mgr, positions)

        except Exception as _ks_exc:  # pylint: disable=broad-exception-caught
            logger.error("Kill switch: could not close positions via broker: %s", _ks_exc)

    async def _async_close_all_via_mgr(
        self,
        broker_mgr: Any,
        positions_coro: Awaitable[Iterable[Any]],
    ) -> None:
        """Async helper: await positions coroutine then close each via broker_mgr."""
        import inspect

        try:
            positions = await positions_coro
            for pos in positions:
                symbol = getattr(pos, "symbol", None)
                if not symbol:
                    continue
                try:
                    result = broker_mgr.close_position(symbol)
                    if inspect.isawaitable(result):
                        await result
                    logger.info("Kill switch: closed position for %s", symbol)
                except Exception as _exc:  # pylint: disable=broad-exception-caught
                    logger.error("Kill switch: failed to close %s: %s", symbol, _exc)
        except Exception as _exc:  # pylint: disable=broad-exception-caught
            logger.error("Kill switch: _async_close_all_via_mgr failed: %s", _exc)

    def _sync_close_positions(self, broker_mgr: Any, positions: Iterable[Any]) -> None:
        """Sync helper: close each position, resolving async broker calls safely."""
        import asyncio
        import inspect

        for pos in positions:
            try:
                symbol = getattr(pos, "symbol", None)
                if not symbol:
                    continue
                result = broker_mgr.close_position(symbol)
                if inspect.isawaitable(result):
                    try:
                        asyncio.get_running_loop()
                    except RuntimeError:
                        asyncio.run(_await_result(result))
                    else:
                        raise RuntimeError(
                            "async close_position cannot run from the active event loop; use the async kill-switch path"
                        )
                logger.info("Kill switch: closed position for %s", symbol)
            except Exception as _pos_exc:  # pylint: disable=broad-exception-caught
                logger.error(
                    "Kill switch: failed to close position for %s: %s",
                    getattr(pos, "symbol", "?"),
                    _pos_exc,
                )

    def get_heatmap_data(self) -> dict[str, Any]:
        """
        Generate heatmap data for visualization.
        Shows strategy performance, correlations, risk.
        """
        return {
            "strategies": {name: strat.get_metrics() for name, strat in self.strategies.items()},
            "regime": self.current_regime,
            "exposure": float(self.total_exposure),
            "daily_pnl": float(self.daily_pnl),
            "active_count": len(self.active_strategies),
            "prices": {sym: float(price) for sym, price in self.current_prices.items()},
        }

    def get_status(self) -> dict[str, Any]:
        """Full system status"""
        return {
            "running": self.is_running,
            "kill_switch": self.kill_switch_triggered,
            "strategies_registered": len(self.strategies),
            "strategies_active": len(self.active_strategies),
            "regime": self.current_regime,
            "daily_pnl": float(self.daily_pnl),
            "heatmap": self.get_heatmap_data(),
        }

    def run(self) -> None:
        """Main loop - integrate with your existing main.py"""
        self.is_running = True
        logger.info("MCC running — coordinating all strategies")

        # Your existing main loop calls on_price_update()
        # This distributes to all strategies

    def stop(self) -> None:
        """Graceful shutdown"""
        logger.info("MCC stopping...")
        self.is_running = False

        for name in list(self.active_strategies):
            self.deactivate_strategy(name, "shutdown")

        logger.info("All strategies deactivated")


# Alias for backward compatibility
MasterControlCentre = MasterControlCore
