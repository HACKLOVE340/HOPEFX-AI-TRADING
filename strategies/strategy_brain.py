# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Strategy Brain - Multi-Strategy Joint Analysis Core

This module provides the central intelligence for combining signals from
multiple strategies into unified, high-confidence trading decisions.

Features:
- Multi-strategy signal aggregation
- Confidence weighting system
- Consensus-based decision making
- Signal correlation analysis
- Risk-adjusted signal combining
- Real-time strategy coordination
- Performance-weighted voting
"""

import logging
import os
from collections import deque
from datetime import datetime, timezone

UTC = timezone.utc
from typing import Any, cast

import numpy as np
import pandas as pd

from .base import BaseStrategy, Signal, SignalType, StrategyStatus
from .strategy_execution_boundary import ExecutionScope

logger = logging.getLogger(__name__)


class StrategyBrain:
    """
    Central intelligence for multi-strategy coordination and joint analysis.

    Combines signals from multiple strategies using:
    - Weighted voting based on historical performance
    - Confidence score aggregation
    - Correlation analysis between strategies
    - Risk-adjusted position sizing recommendations
    """

    def __init__(self, config: dict[str, Any] | None = None, skill_ledger: Any | None = None):
        """
        Initialize Strategy Brain.

        Args:
            config: Brain configuration
            skill_ledger: A :class:`ml.component_skill.SkillLedger`; defaults to
                the committed ledger. Every strategy's vote is weighted by its
                measured out-of-sample skill over the base rate — 0 until it
                passes the promotion rule. There is no other weighting: the
                win-rate prior (every strategy starting at 50%, floored at 0.1)
                it replaced was a weight by fiat.
        """
        self.config = config or {}
        if skill_ledger is None:
            from ml.component_skill import default_ledger

            skill_ledger = default_ledger()
        self.skill_ledger = skill_ledger
        #: Per-strategy ComponentWeight (skill-weighted brains only).
        self.skill_weights: dict[str, Any] = {}

        # Brain parameters
        self.min_strategies_required = self.config.get("min_strategies_required", 2)
        self.consensus_threshold = self.config.get("consensus_threshold", 0.6)  # 60%
        self.performance_weight = self.config.get(
            "performance_weight",
            0.4,
        )  # 40% weight to performance
        self.confidence_weight = self.config.get(
            "confidence_weight",
            0.6,
        )  # 60% weight to signal confidence

        # Strategy tracking
        self.strategies: dict[str, BaseStrategy] = {}
        self.strategy_performance: dict[str, dict[str, float]] = {}
        self.strategy_weights: dict[str, float] = {}

        # Signal history — bounded deques prevent unbounded memory growth.
        # Defaults: 1000 signal entries and 500 consensus signals.
        # Override via config keys "max_signal_history" / "max_consensus_signals".
        _max_sig = int(self.config.get("max_signal_history", 1000))
        _max_con = int(self.config.get("max_consensus_signals", 500))
        self.signal_history: deque[dict[str, Any]] = deque(maxlen=_max_sig)
        self.consensus_signals: deque[Signal] = deque(maxlen=_max_con)

        # Statistics
        self.stats = {
            "total_analyses": 0,
            "consensus_reached": 0,
            "bullish_consensus": 0,
            "bearish_consensus": 0,
            "neutral_count": 0,
            "average_confidence": 0.0,
        }

        logger.info("Strategy Brain initialized")

    def register_strategy(self, strategy: BaseStrategy) -> None:
        """
        Register a strategy with the brain.

        Args:
            strategy: Strategy instance to register
        """
        strategy_name = strategy.config.name
        self.strategies[strategy_name] = strategy

        # Initialize performance tracking
        if strategy_name not in self.strategy_performance:
            self.strategy_performance[strategy_name] = {
                "total_signals": 0,
                "correct_signals": 0,
                "win_rate": 0.5,  # Start at 50%
                "average_confidence": 0.5,
                "total_pnl": 0.0,
            }

        # Calculate initial weight (equal weight, updated by performance)
        self._recalculate_weights()

        logger.info("Strategy Brain: Registered %s", strategy_name)

    def unregister_strategy(self, strategy_name: str) -> None:
        """
        Unregister a strategy from the brain.

        Args:
            strategy_name: Name of strategy to remove
        """
        if strategy_name in self.strategies:
            del self.strategies[strategy_name]
            self._recalculate_weights()
            logger.info("Strategy Brain: Unregistered %s", strategy_name)

    def _signal_from_strategy(
        self,
        strategy: BaseStrategy,
        data: dict[str, Any],
    ) -> Signal | None:
        """Get one strategy view without inventing missing market structure.

        When the signal engine supplies the original OHLCV bar history, prefer
        each strategy's DataFrame path.  Five registered strategies were
        previously driven through `on_bar(dict)` even though their signal logic
        expects a DataFrame, producing attribute errors or silent None results.

        If full bars are unavailable, preserve the legacy dict contract and let
        the strategy's own `on_bar` decide whether it can operate.
        """
        bars = data.get("bars")
        if isinstance(bars, list) and bars:
            # Stateful one-bar strategies (currently MovingAverageCrossover)
            # must see exactly one chronological bar per live cycle.  Their
            # analyze() method owns the rolling history and generate_signal()
            # consumes that analysis; handing the full DataFrame directly to
            # generate_signal() bypasses the contract.
            if getattr(strategy, "input_contract", None) == "bar_dict":
                latest = dict(bars[-1])
                latest.setdefault("symbol", data.get("symbol", strategy.config.symbol))
                latest.setdefault("regime", data.get("regime"))
                latest.setdefault("timestamp", data.get("timestamp"))
                return strategy.on_bar(latest)

            # Some strategies (currently SMC/ICT and ITS8OS) deliberately
            # analyse a history dictionary whose "prices" member is the
            # original OHLCV bar list.  Do not coerce that contract into a
            # DataFrame: their analysis logic needs per-bar high/low/open
            # fields and session timestamps.
            if getattr(strategy, "input_contract", None) == "history_dict":
                history = dict(data)
                history["prices"] = [dict(bar) for bar in bars]
                analysis = strategy.analyze(history)
                raw_signal = strategy.generate_signal(analysis)
                if raw_signal is None:
                    return None
                if not isinstance(raw_signal, Signal):
                    logger.warning(
                        "%s history_dict generate_signal returned unsupported type %s",
                        strategy.config.name,
                        type(raw_signal).__name__,
                    )
                    return None
                if not np.isfinite(float(raw_signal.price)) or float(raw_signal.price) <= 0.0:
                    logger.error(
                        "%s history_dict strategy returned invalid price %r — refusing signal",
                        strategy.config.name,
                        raw_signal.price,
                    )
                    return None
                return raw_signal

            if getattr(strategy, "input_contract", None) == "candles_history":
                history = dict(data)
                history["candles"] = [dict(bar) for bar in bars]
                raw_signal = strategy.generate_signal(strategy.analyze(history))
                if raw_signal is None:
                    return None
                if isinstance(raw_signal, Signal):
                    return raw_signal
                if not isinstance(raw_signal, dict):
                    return None
                direction = raw_signal.get("type", raw_signal.get("signal_type"))
                text = str(getattr(direction, "value", direction) or "").upper()
                if text in {"BUY", "LONG", "STRONG_BUY"}:
                    signal_type = SignalType.BUY
                elif text in {"SELL", "SHORT", "STRONG_SELL"}:
                    signal_type = SignalType.SELL
                else:
                    return None
                try:
                    price = float(raw_signal.get("entry_price", raw_signal.get("price", bars[-1]["close"])))
                    confidence = float(raw_signal.get("confidence", 0.0))
                except (TypeError, ValueError):
                    return None
                if not np.isfinite(price) or price <= 0.0 or not np.isfinite(confidence) or confidence < 0.0:
                    return None
                return Signal(
                    signal_type=signal_type,
                    symbol=strategy.config.symbol,
                    price=price,
                    timestamp=datetime.now(UTC),
                    confidence=min(confidence, 1.0),
                    metadata=dict(raw_signal.get("metadata") or {}),
                )

            frame = pd.DataFrame(bars)
            frame.columns = [str(column).lower() for column in frame.columns]
            required = {"open", "high", "low", "close"}
            if required.issubset(frame.columns):
                # Legacy DataFrame strategies widen BaseStrategy's dict-only contract.
                # Runtime result-shape validation below is the boundary guard.
                raw = cast(Any, strategy).generate_signal(frame)
                if raw is None:
                    return None
                if isinstance(raw, Signal):
                    return raw
                if not isinstance(raw, dict):
                    logger.warning(
                        "%s.generate_signal returned unsupported type %s",
                        strategy.config.name,
                        type(raw).__name__,
                    )
                    return None

                direction = raw.get("type", raw.get("signal_type"))
                text = str(getattr(direction, "value", direction) or "").upper()
                if text in {"BUY", "LONG", "STRONG_BUY"}:
                    signal_type = SignalType.BUY
                elif text in {"SELL", "SHORT", "STRONG_SELL"}:
                    signal_type = SignalType.SELL
                else:
                    return None

                try:
                    confidence = float(raw.get("confidence", 0.0))
                except (TypeError, ValueError):
                    return None
                if not np.isfinite(confidence) or confidence < 0.0:
                    return None
                confidence = min(confidence, 1.0)

                price_raw = raw.get(
                    "entry_price",
                    raw.get("price", frame["close"].iloc[-1]),
                )
                try:
                    price = float(price_raw)
                except (TypeError, ValueError):
                    return None
                if not np.isfinite(price) or price <= 0.0:
                    return None

                metadata = dict(raw.get("metadata") or {})
                for key in ("reason", "stop_loss", "take_profit", "indicators"):
                    if key in raw and key not in metadata:
                        metadata[key] = raw[key]

                return Signal(
                    signal_type=signal_type,
                    symbol=strategy.config.symbol,
                    price=price,
                    timestamp=datetime.now(UTC),
                    confidence=confidence,
                    metadata=metadata,
                )

        return strategy.on_bar(data)

    def analyze_joint(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        Perform joint analysis using all registered strategies.

        Args:
            data: Market data to analyze

        Returns:
            Joint analysis results with consensus signal
        """
        self.stats["total_analyses"] += 1

        try:
            # Collect signals from all active strategies
            strategy_signals = {}

            for name, strategy in self.strategies.items():
                if strategy.status != StrategyStatus.RUNNING:
                    continue

                try:
                    # Prefer the full OHLCV DataFrame contract when real bar
                    # history is present; fall back to on_bar(dict) only when
                    # that is genuinely all the caller supplied.
                    signal = self._signal_from_strategy(strategy, data)
                    if signal:
                        strategy_signals[name] = signal
                except Exception as e:
                    logger.error("Error getting signal from %s: %s", name, e)

            skill = self._skill_aggregate(strategy_signals)

            # If not enough strategies provided signals, return neutral
            if len(strategy_signals) < self.min_strategies_required:
                self.stats["neutral_count"] += 1
                return {
                    "consensus_reached": False,
                    "reason": f"Insufficient strategies ({len(strategy_signals)} < {self.min_strategies_required})",
                    "signal": None,
                    "skill": skill,
                }

            # Analyze signals for consensus
            consensus_result = self._calculate_consensus(strategy_signals, data)
            consensus_result["skill"] = skill

            if consensus_result["consensus_reached"]:
                self.stats["consensus_reached"] += 1
                if consensus_result["consensus_signal"].signal_type == SignalType.BUY:
                    self.stats["bullish_consensus"] += 1
                elif consensus_result["consensus_signal"].signal_type == SignalType.SELL:
                    self.stats["bearish_consensus"] += 1

                # Update average confidence
                self.stats["average_confidence"] = (
                    self.stats["average_confidence"] * (self.stats["total_analyses"] - 1)
                    + consensus_result["consensus_signal"].confidence
                ) / self.stats["total_analyses"]

                # Record consensus signal
                self.consensus_signals.append(consensus_result["consensus_signal"])
            else:
                self.stats["neutral_count"] += 1

            # Record in history
            self.signal_history.append(
                {
                    "timestamp": datetime.now(UTC),
                    "strategy_signals": strategy_signals,
                    "consensus": consensus_result,
                    "data_snapshot": data.get("prices", [])[-1] if data.get("prices") else {},
                },
            )

            return consensus_result

        except Exception as e:
            logger.error("Error in joint analysis: %s", e)

            return {
                "consensus_reached": False,
                "reason": "Analysis error",
                "signal": None,
            }

    def _calculate_consensus(
        self,
        strategy_signals: dict[str, Signal],
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Calculate consensus from multiple strategy signals.

        Args:
            strategy_signals: Signals from different strategies
            data: Market data context

        Returns:
            Consensus analysis result
        """
        try:
            # Categorize signals by type
            buy_signals = []
            sell_signals = []

            for strategy_name, signal in strategy_signals.items():
                weight = self.strategy_weights.get(
                    strategy_name,
                    1.0 / len(self.strategies),
                )

                # Weight the signal by strategy performance and confidence
                weighted_confidence = (
                    signal.confidence * self.confidence_weight
                    + self.strategy_performance[strategy_name]["win_rate"] * self.performance_weight
                ) * weight

                if signal.signal_type == SignalType.BUY:
                    buy_signals.append(
                        {
                            "strategy": strategy_name,
                            "signal": signal,
                            "weight": weight,
                            "weighted_confidence": weighted_confidence,
                        },
                    )
                elif signal.signal_type == SignalType.SELL:
                    sell_signals.append(
                        {
                            "strategy": strategy_name,
                            "signal": signal,
                            "weight": weight,
                            "weighted_confidence": weighted_confidence,
                        },
                    )

            # Calculate total weighted confidence for each direction
            total_buy_confidence = sum(s["weighted_confidence"] for s in buy_signals)
            total_sell_confidence = sum(s["weighted_confidence"] for s in sell_signals)

            # Calculate consensus
            total_confidence = total_buy_confidence + total_sell_confidence

            if total_confidence == 0:
                if buy_signals or sell_signals:
                    reason = "No strategy that voted has measured out-of-sample skill over the base rate"
                else:
                    reason = "No directional signals"
                return {
                    "consensus_reached": False,
                    "reason": reason,
                    "signal": None,
                }

            # Determine if consensus is reached
            buy_ratio = total_buy_confidence / total_confidence
            sell_ratio = total_sell_confidence / total_confidence

            consensus_signal = None
            consensus_reached = False
            reason = ""

            # BULLISH CONSENSUS
            if buy_ratio >= self.consensus_threshold:
                consensus_reached = True

                # Create consensus signal
                avg_price = np.mean([s["signal"].price for s in buy_signals])
                consensus_confidence = total_buy_confidence / len(buy_signals) if buy_signals else 0

                consensus_signal = Signal(
                    signal_type=SignalType.BUY,
                    symbol=next(iter(strategy_signals.values())).symbol,
                    price=avg_price,
                    timestamp=datetime.now(UTC),
                    confidence=min(consensus_confidence, 1.0),
                    metadata={
                        "type": "consensus",
                        "agreeing_strategies": [s["strategy"] for s in buy_signals],
                        "total_strategies": len(strategy_signals),
                        "buy_ratio": buy_ratio,
                        "weighted_confidence": total_buy_confidence,
                        "strategy_details": {
                            s["strategy"]: {
                                "confidence": s["signal"].confidence,
                                "weight": s["weight"],
                                "metadata": s["signal"].metadata,
                            }
                            for s in buy_signals
                        },
                    },
                )
                reason = f"Bullish consensus: {len(buy_signals)}/{len(strategy_signals)} strategies agree"

            # BEARISH CONSENSUS
            elif sell_ratio >= self.consensus_threshold:
                consensus_reached = True

                # Create consensus signal
                avg_price = np.mean([s["signal"].price for s in sell_signals])
                consensus_confidence = total_sell_confidence / len(sell_signals) if sell_signals else 0

                consensus_signal = Signal(
                    signal_type=SignalType.SELL,
                    symbol=next(iter(strategy_signals.values())).symbol,
                    price=avg_price,
                    timestamp=datetime.now(UTC),
                    confidence=min(consensus_confidence, 1.0),
                    metadata={
                        "type": "consensus",
                        "agreeing_strategies": [s["strategy"] for s in sell_signals],
                        "total_strategies": len(strategy_signals),
                        "sell_ratio": sell_ratio,
                        "weighted_confidence": total_sell_confidence,
                        "strategy_details": {
                            s["strategy"]: {
                                "confidence": s["signal"].confidence,
                                "weight": s["weight"],
                                "metadata": s["signal"].metadata,
                            }
                            for s in sell_signals
                        },
                    },
                )
                reason = f"Bearish consensus: {len(sell_signals)}/{len(strategy_signals)} strategies agree"

            else:
                reason = f"No consensus: Buy {buy_ratio:.1%}, Sell {sell_ratio:.1%}"

            return {
                "consensus_reached": consensus_reached,
                "consensus_signal": consensus_signal,
                "buy_signals": len(buy_signals),
                "sell_signals": len(sell_signals),
                "total_signals": len(strategy_signals),
                "buy_ratio": buy_ratio,
                "sell_ratio": sell_ratio,
                "reason": reason,
                "analysis_details": {
                    "buy_confidence": total_buy_confidence,
                    "sell_confidence": total_sell_confidence,
                    "buy_strategies": [s["strategy"] for s in buy_signals],
                    "sell_strategies": [s["strategy"] for s in sell_signals],
                },
            }

        except Exception as e:
            logger.error("Error calculating consensus: %s", e)

            return {
                "consensus_reached": False,
                "reason": "Consensus calculation error",
                "signal": None,
            }

    def update_strategy_performance(
        self,
        strategy_name: str,
        signal_correct: bool,
        pnl: float,
    ) -> None:
        """
        Update performance metrics for a strategy.

        Args:
            strategy_name: Name of strategy
            signal_correct: Whether signal was correct
            pnl: Profit/loss from signal
        """
        if strategy_name not in self.strategy_performance:
            return

        perf = self.strategy_performance[strategy_name]

        # Update metrics
        perf["total_signals"] += 1
        if signal_correct:
            perf["correct_signals"] += 1
        perf["total_pnl"] += pnl

        # Recalculate win rate
        perf["win_rate"] = perf["correct_signals"] / perf["total_signals"]

        # Recalculate strategy weights
        self._recalculate_weights()

        logger.info(
            "Updated performance for %s: Win rate: %s, PnL: $%s", strategy_name, perf["win_rate"], perf["total_pnl"]
        )

    def _skill_aggregate(self, strategy_signals: dict[str, Signal]) -> dict[str, Any]:
        """Skill-weighted P(up) over the strategies that voted, with every weight and reason."""
        from ml.component_skill import aggregate, signal_to_probability

        votes = {name: signal_to_probability(strategy_signals.get(name)) for name in self.strategies}
        return aggregate(votes, self.skill_weights)

    def _recalculate_weights(self) -> None:
        """Strategy weights = measured out-of-sample skill over the base rate.

        Each weight comes from the skill ledger, bound to the strategy's source
        file: 0.0 until the strategy passes ``ml.oos_skill``'s promotion rule,
        never normalised up from zero and never floored. This used to combine a
        win rate that STARTED at 0.5 with P&L, floor every member at 0.1 and
        normalise — so a strategy with no measured skill always carried a vote,
        and on a window where gold rose on most days a raw win rate rewards
        nothing (docs/audit/2026-09-25-prediction-component-audit.md,
        docs/audit/2026-09-25-direction-research-2.md). ``strategy_performance``
        is still tracked and reported; it no longer sets a weight.
        """
        if not self.strategies:
            self.skill_weights = {}
            self.strategy_weights = {}
            return

        from dataclasses import replace

        self.skill_weights = {
            name: replace(self.skill_ledger.weight_for(strategy), name=name)
            for name, strategy in self.strategies.items()
        }
        self.strategy_weights = {name: cw.weight for name, cw in self.skill_weights.items()}

    def get_statistics(self) -> dict[str, Any]:
        """
        Get brain statistics.

        Returns:
            Statistics dictionary
        """
        consensus_rate = (
            self.stats["consensus_reached"] / self.stats["total_analyses"] if self.stats["total_analyses"] > 0 else 0
        )

        return {
            "total_analyses": self.stats["total_analyses"],
            "consensus_reached": self.stats["consensus_reached"],
            "consensus_rate": consensus_rate,
            "bullish_consensus": self.stats["bullish_consensus"],
            "bearish_consensus": self.stats["bearish_consensus"],
            "neutral_count": self.stats["neutral_count"],
            "average_confidence": self.stats["average_confidence"],
            "registered_strategies": len(self.strategies),
            "strategy_weights": self.strategy_weights.copy(),
            "strategy_performance": self.strategy_performance.copy(),
            # Skill-weighted brains: each strategy's weight, whether it passed
            # the base-rate rule and why — what a dashboard shows beside it.
            "skill_weighted": True,
            "skill_ledger": getattr(self.skill_ledger, "source", None),
            "skill_weights": [
                {"component": name, **{k: v for k, v in cw.to_dict().items() if k != "name"}}
                for name, cw in sorted(self.skill_weights.items())
            ],
        }

    def get_strategy_correlations(self) -> dict[str, dict[str, float]]:
        """
        Calculate correlation between strategies based on signal history.

        Returns:
            Correlation matrix
        """
        correlations: dict[str, dict[str, float]] = {}
        strategy_names = list(self.strategies.keys())

        # Build signal agreement matrix
        for strategy1 in strategy_names:
            correlations[strategy1] = {}
            for strategy2 in strategy_names:
                if strategy1 == strategy2:
                    correlations[strategy1][strategy2] = 1.0
                else:
                    # Calculate how often they agree
                    agreements = 0
                    total_comparisons = 0

                    for history_entry in self.signal_history:
                        signals = history_entry["strategy_signals"]
                        if strategy1 in signals and strategy2 in signals:
                            total_comparisons += 1
                            if signals[strategy1].signal_type == signals[strategy2].signal_type:
                                agreements += 1

                    correlation = agreements / total_comparisons if total_comparisons > 0 else 0.5
                    correlations[strategy1][strategy2] = correlation

        return correlations

    async def generate_signals(
        self,
        market_regime: dict[str, Any],
        price_engine: Any | None = None,
    ) -> list[dict[str, Any]]:
        """
        Bridge method called each HOPEFXBrain cycle.

        Iterates over symbols in *market_regime*, runs analyze_joint for each,
        and converts consensus Signal objects into the action-dict format that
        _execute_signal expects (keys: action, symbol, size, confidence, …).
        """
        import inspect

        try:
            from strategies.dynamic_registry import get_dynamic_registry

            dynamic_versions = get_dynamic_registry().get_active_strategies()
        except Exception as exc:
            logger.warning("Strategy Brain: dynamic registry unavailable: %s", exc)
            dynamic_versions = {}

        if not self.strategies and not dynamic_versions:
            return []

        result_signals: list[dict[str, Any]] = []

        for symbol, regime in (market_regime or {}).items():
            try:
                current_price = 0.0
                ohlcv: list[Any] = []
                bars: list[dict[str, Any]] = []

                if price_engine is not None:
                    try:
                        raw = price_engine.get_ohlcv(symbol, "1h", limit=50)
                        if inspect.iscoroutine(raw):
                            raw = await raw
                        ohlcv = list(raw or [])

                        # Normalize the feed boundary once. Price engines return
                        # either dicts or OHLCV dataclasses; strategy contracts
                        # must never depend on which provider supplied the bars.
                        for item in ohlcv:
                            if isinstance(item, dict):
                                bar = dict(item)
                            elif hasattr(item, "to_dict") and callable(item.to_dict):
                                bar = dict(item.to_dict())
                            else:
                                bar = {
                                    key: getattr(item, key)
                                    for key in ("timestamp", "open", "high", "low", "close", "volume")
                                    if hasattr(item, key)
                                }
                            if "close" in bar:
                                bars.append(bar)

                        if bars:
                            current_price = float(bars[-1]["close"])
                    except Exception:  # nosec B110  # noqa: S110
                        pass

                    if current_price == 0.0:
                        try:
                            tick = price_engine.get_last_price(symbol)
                            if tick is not None:
                                current_price = (tick.bid + tick.ask) / 2.0
                        except Exception:  # nosec B110  # noqa: S110
                            pass

                if current_price == 0.0:
                    continue

                regime_str = regime.value if hasattr(regime, "value") else str(regime)
                data = {
                    "symbol": symbol,
                    "price": current_price,
                    # Legacy indicator strategies consume a close series.
                    "prices": [float(bar["close"]) for bar in bars],
                    # Structure-aware strategies consume the complete OHLCV
                    # history.  This is the contract _signal_from_strategy()
                    # already knows how to route for SMC/ICT and ITS8OS.
                    "bars": bars,
                    "regime": regime_str,
                    "timestamp": __import__("time").time(),
                }

                if self.strategies:
                    consensus = self.analyze_joint(data)
                    if consensus.get("consensus_reached") and consensus.get("consensus_signal"):
                        sig = consensus["consensus_signal"]
                        action = "buy" if sig.signal_type is SignalType.BUY else "sell"
                        meta = sig.metadata or {}
                        agreeing = meta.get("agreeing_strategies") or ["strategy_brain"]
                        result_signals.append(
                            {
                                "action": action,
                                "symbol": symbol,
                                "size": float(meta.get("size", 0.01)),
                                "confidence": float(sig.confidence),
                                "price": float(sig.price),
                                "entry_price": float(sig.price),
                                "strategy": agreeing[0] if agreeing else "strategy_brain",
                                "regime": regime_str,
                            }
                        )

                if os.getenv("BROKER_TYPE", "paper").strip().lower() == "paper":
                    symbol_key = "".join(ch for ch in str(symbol).upper() if ch.isalnum())
                    for version in dynamic_versions.values():
                        if getattr(version, "activation_scope", None) is not ExecutionScope.PAPER:
                            continue
                        version_symbol = "".join(
                            ch for ch in str(getattr(version, "symbol", "")).upper() if ch.isalnum()
                        )
                        if version_symbol and version_symbol != symbol_key:
                            continue
                        strategy = getattr(version, "instance", None)
                        if strategy is None or getattr(strategy, "status", None) is not StrategyStatus.RUNNING:
                            continue
                        sig = self._signal_from_strategy(strategy, data)
                        if sig is None:
                            continue
                        meta = sig.metadata or {}
                        result_signals.append(
                            {
                                "action": "buy" if sig.signal_type is SignalType.BUY else "sell",
                                "symbol": symbol,
                                "size": float(meta.get("size", 0.01)),
                                "confidence": float(sig.confidence),
                                "price": float(sig.price),
                                "entry_price": float(sig.price),
                                "strategy": f"dynamic::{version.name}",
                                "dynamic_version_id": version.version_id,
                                "paper_experiment": True,
                                "regime": regime_str,
                            }
                        )

            except Exception as e:
                logger.error("generate_signals error for %s: %s", symbol, e)

        return result_signals

    def __repr__(self) -> str:
        return (
            f"StrategyBrain("
            f"strategies={len(self.strategies)}, "
            f"consensus_rate={self.stats['consensus_reached']}/{self.stats['total_analyses']})"
        )
