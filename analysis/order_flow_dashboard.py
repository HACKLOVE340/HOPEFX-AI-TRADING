# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Order Flow Dashboard

Unified dashboard combining all order flow components:
- Time & Sales
- Institutional Flow Detection
- Advanced Order Flow Metrics
- Depth of Market (from existing data module)
- Base Order Flow Analysis (from existing analysis module)

Provides a single get_complete_analysis() method for a full snapshot.
"""

import logging
from datetime import datetime, timezone
from typing import TypeVar

UTC = timezone.utc

from analysis.advanced_order_flow import (
    AdvancedOrderFlowAnalyzer,
    get_advanced_order_flow_analyzer,
)
from analysis.institutional_flow import (
    InstitutionalFlowDetector,
    get_institutional_detector,
)
from analysis.order_flow import OrderFlowAnalyzer, get_order_flow_analyzer
from data.depth_of_market import DepthOfMarketService, get_dom_service
from data.time_and_sales import TimeAndSalesService, get_time_and_sales_service

logger = logging.getLogger(__name__)

T = TypeVar("T")


def _require_service(service: T | None, name: str) -> T:
    """Raise clearly when an optional dashboard service was not configured."""
    if service is None:
        raise RuntimeError(f"Order flow dashboard service is unavailable: {name}")
    return service


# OF-VOTER thresholds (ADR 0026). Pressure is a percentage of volume; the
# oscillator is -100..+100. Changing either is a decision, recorded in that ADR.
PRESSURE_LOOKBACK_MINUTES = 15
PRESSURE_BULLISH_PCT = 60.0
PRESSURE_BEARISH_PCT = 40.0
OSCILLATOR_THRESHOLD = 20.0


class OrderFlowDashboard:
    """
    Unified Order Flow Dashboard.

    Aggregates signals and metrics from all order flow subsystems into a
    single, coherent analysis snapshot per symbol.

    Usage:
        dashboard = OrderFlowDashboard()

        # (All underlying services must have trade/tick data fed into them)
        analysis = dashboard.get_complete_analysis('XAUUSD')
    """

    def __init__(
        self,
        order_flow_analyzer: OrderFlowAnalyzer | None = None,
        institutional_detector: InstitutionalFlowDetector | None = None,
        advanced_analyzer: AdvancedOrderFlowAnalyzer | None = None,
        time_and_sales: TimeAndSalesService | None = None,
        dom_service: DepthOfMarketService | None = None,
    ):
        """
        Initialize dashboard with optional pre-built service instances.

        When no arguments are provided all internal attributes default to None.
        Use :func:`create_dashboard` to build a fully-initialised instance.
        """
        self._ofa = order_flow_analyzer
        self._of = self._ofa  # backward-compat alias
        self._inst = institutional_detector
        self._adv = advanced_analyzer
        self._ts = time_and_sales
        self._dom = dom_service

        logger.info("Order Flow Dashboard initialized")

    # ================================================================
    # MAIN ANALYSIS
    # ================================================================

    def get_complete_analysis(
        self,
        symbol: str,
        lookback_minutes: int = 60,
    ) -> dict:
        """
        Get a complete order flow analysis snapshot for a symbol.

        Combines:
        - Base order flow analysis (volume profile, delta, key levels)
        - Institutional flow signals
        - Advanced metrics (aggression, clusters, divergence, oscillator)
        - Time & Sales statistics
        - DOM snapshot (if available)

        Args:
            symbol: Trading symbol
            lookback_minutes: Analysis window in minutes

        Returns:
            Dict with all analysis components
        """
        result: dict = {
            "symbol": symbol,
            "timestamp": datetime.now(UTC).isoformat(),
            "lookback_minutes": lookback_minutes,
            "order_flow": None,
            "institutional": None,
            "advanced": None,
            "time_and_sales": None,
            "dom": None,
            # New keys expected by tests
            "time_sales": None,
            "order_book": None,
            "institutional_flow": None,
            "volume_profile": None,
            "key_levels": None,
            "aggression": None,
            "large_orders": None,
        }

        # --- Base order flow ---
        try:
            ofa = _require_service(self._ofa, "base order flow")
            of_analysis = ofa.analyze(symbol, lookback_minutes=lookback_minutes)
            of_dict = of_analysis.to_dict() if of_analysis else None
            result["order_flow"] = of_dict
            if of_dict:
                result["volume_profile"] = of_dict.get("volume_profile")
                result["key_levels"] = of_dict.get("key_levels")
        except Exception as exc:
            logger.warning("Base order flow error for %s: %s", symbol, exc)

        # --- Institutional flow ---
        try:
            inst = _require_service(self._inst, "institutional flow")
            signals = inst.analyze_flow(symbol, lookback_minutes=lookback_minutes)
            smart = inst.get_smart_money_direction(symbol, lookback_minutes=lookback_minutes)
            inst_dict = {
                "signals": [s.to_dict() for s in signals],
                "smart_money_direction": smart.to_dict() if smart else None,
                "signal_count": len(signals),
            }
            result["institutional"] = inst_dict
            result["institutional_flow"] = inst_dict
        except Exception as exc:
            logger.warning("Institutional flow error for %s: %s", symbol, exc)

        # --- Advanced metrics ---
        try:
            adv = _require_service(self._adv, "advanced order flow")
            aggression = adv.get_aggression_metrics(symbol, lookback_minutes=lookback_minutes)
            clusters = adv.get_volume_clusters(symbol, lookback_minutes=lookback_minutes * 4)
            divergence = adv.detect_delta_divergence(symbol, lookback_minutes=lookback_minutes)
            oscillator = adv.get_order_flow_oscillator(symbol)
            stacked = adv.get_stacked_imbalances(symbol, lookback_minutes=lookback_minutes)
            pressure = adv.get_pressure_gauges(symbol)

            adv_dict = {
                "aggression_metrics": aggression.to_dict() if aggression else None,
                "volume_clusters": [c.to_dict() for c in clusters],
                "delta_divergence": divergence.to_dict() if divergence else None,
                "order_flow_oscillator": oscillator.to_dict() if oscillator else None,
                "stacked_imbalances": [s.to_dict() for s in stacked],
                "pressure_gauges": pressure,
            }
            result["advanced"] = adv_dict
            result["aggression"] = adv_dict.get("aggression_metrics")
            result["large_orders"] = adv_dict.get("stacked_imbalances")
        except Exception as exc:
            logger.warning("Advanced order flow error for %s: %s", symbol, exc)

        # --- Time & Sales ---
        try:
            ts = _require_service(self._ts, "time and sales")
            ts_stats = ts.get_trade_statistics(symbol, lookback_minutes=lookback_minutes)
            velocity = ts.get_trade_velocity(symbol)
            aggressor = ts.get_aggressor_stats(symbol, lookback_minutes=lookback_minutes)
            ts_dict = {
                "statistics": ts_stats,
                "velocity": velocity.to_dict() if velocity else None,
                "aggressor_stats": aggressor.to_dict() if aggressor else None,
            }
            result["time_and_sales"] = ts_dict
            result["time_sales"] = ts_dict
        except Exception as exc:
            logger.warning("Time & Sales error for %s: %s", symbol, exc)

        # --- Depth of Market ---
        try:
            dom = _require_service(self._dom, "depth of market")
            dom_analysis = dom.get_order_book_analysis(symbol)
            dom_dict = dom_analysis.to_dict() if dom_analysis else None
            result["dom"] = dom_dict
            result["order_book"] = dom_dict
        except Exception as exc:
            logger.warning("DOM error for %s: %s", symbol, exc)

        # Build a top-level summary
        result["summary"] = self._build_summary(result)

        return result

    def _build_summary(self, analysis: dict) -> dict:
        """Build a high-level summary from the full analysis."""
        signals: list[str] = []
        bias = "neutral"
        strength = "weak"

        # Order flow signal
        of = analysis.get("order_flow") or {}
        of_signal = of.get("order_flow_signal", "neutral")
        if of_signal in ("bullish", "bearish"):
            signals.append(f"order_flow:{of_signal}")

        # Institutional smart money
        inst = analysis.get("institutional") or {}
        smart = inst.get("smart_money_direction") or {}
        smart_dir = smart.get("direction", "neutral")
        if smart_dir in ("bullish", "bearish"):
            signals.append(f"smart_money:{smart_dir}")

        # Oscillator
        adv = analysis.get("advanced") or {}
        osc = adv.get("order_flow_oscillator") or {}
        osc_signal = osc.get("signal", "neutral")
        if osc_signal in ("bullish", "bearish"):
            signals.append(f"oscillator:{osc_signal}")

        # Tally
        bull = sum(1 for s in signals if "bullish" in s)
        bear = sum(1 for s in signals if "bearish" in s)

        if bull > bear:
            bias = "bullish"
            strength = "strong" if bull >= 2 else "moderate"
        elif bear > bull:
            bias = "bearish"
            strength = "strong" if bear >= 2 else "moderate"

        return {
            "bias": bias,
            "strength": strength,
            "supporting_signals": signals,
            "bullish_count": bull,
            "bearish_count": bear,
        }

    # ================================================================
    # CONVENIENCE METHODS
    # ================================================================

    def get_market_bias(self, symbol: str, lookback_minutes: int = 60) -> dict:
        """
        Get high-level market bias for a symbol.

        Args:
            symbol: Trading symbol
            lookback_minutes: Lookback window

        Returns:
            Dict with bias and strength
        """
        analysis = self.get_complete_analysis(symbol, lookback_minutes)
        return analysis.get("summary", {"bias": "neutral", "strength": "weak"})

    def has_data(self, symbol: str) -> bool:
        """Whether any tick has been ingested for *symbol*.

        Everything this dashboard reports is derived from the order-flow
        analyzer, so with no ticks the derivation still runs and still produces
        a shape. `get_market_bias` returned ``{"bias": "neutral", "strength":
        "weak"}`` from zero data — a defensible read of a real tape, and not
        the same statement as "nothing has been measured" (F147).
        """
        return bool(self._ofa is not None and self._ofa.has_data(symbol))

    def get_key_levels(self, symbol: str) -> dict:
        """
        Get key support/resistance levels from order flow.

        Args:
            symbol: Trading symbol

        Returns:
            Dict with support and resistance levels
        """
        ofa = _require_service(self._ofa, "base order flow")
        return ofa.get_key_levels(symbol)

    # ================================================================
    # NEW METHODS
    # ================================================================

    def add_trade(
        self,
        symbol: str,
        price: float,
        volume: float,
        side: str,
        timestamp: datetime | None = None,
        trade_id: str | None = None,
    ) -> None:
        """
        Add a trade tick to the dashboard components.

        Args:
            symbol: Trading symbol
            price: Trade price
            volume: Trade volume/size
            side: 'buy' or 'sell'
            timestamp: Trade timestamp (defaults to now)
            trade_id: Optional unique identifier for deduplication / audit trail
        """
        if self._ts is not None:
            try:
                self._ts.add_trade(symbol, price, volume, side, timestamp, trade_id=trade_id)
            except Exception as exc:
                logger.warning("Time & Sales add_trade error for %s: %s", symbol, exc)

        if self._ofa is not None:
            try:
                self._ofa.add_trade(symbol, price, volume, side, timestamp)
            except Exception as exc:
                logger.warning("Order flow add_trade error for %s: %s", symbol, exc)

        # The advanced analyzer is a separate instance, and the directional vote
        # reads it (OF-VOTER). Before this, nothing in the dashboard fed it, so
        # its pressure and oscillator reads were always empty.
        if self._adv is not None:
            try:
                self._adv.add_trade(symbol, price, volume, side, timestamp)
            except Exception as exc:
                logger.warning("Advanced order flow add_trade error for %s: %s", symbol, exc)

    # ----------------------------------------------------------------
    # `_summary_dom`, `_summary_order_flow`, `_summary_institutional` and
    # `_summary_advanced` lived here and had no callers. `get_summary` below
    # does the same four things inline, so they were a second copy that no test
    # could reach and no reader could tell was dead. Removed 2026-09-13 rather
    # than covered: writing tests for unreachable code to clear a coverage gate
    # makes the gate lie about what is protected.
    # ----------------------------------------------------------------

    def get_summary(self, symbol: str, lookback_minutes: int = 60) -> dict:
        """
        Get a concise summary of current order flow conditions.

        Args:
            symbol: Trading symbol
            lookback_minutes: Analysis window in minutes

        Returns:
            Dict with summary metrics and bias
        """
        result: dict = {
            "symbol": symbol,
            "timestamp": datetime.now(UTC).isoformat(),
            "bias": "neutral",
            "dom_imbalance": None,
            "buy_pressure": None,
            "sell_pressure": None,
            "smart_money_direction": None,
            "cumulative_delta": None,
            "spread": None,
            "large_order_count": None,
            "signals": [],
        }

        # DOM data
        if self._dom is not None:
            try:
                dom_analysis = self._dom.get_order_book_analysis(symbol)
                if dom_analysis:
                    dom_dict = dom_analysis.to_dict() if hasattr(dom_analysis, "to_dict") else {}
                    result["dom_imbalance"] = dom_dict.get("imbalance_ratio")
                    result["spread"] = dom_dict.get("spread")
            except Exception as exc:
                logger.warning("DOM summary error for %s: %s", symbol, exc)

        # Order flow data
        if self._ofa is not None:
            try:
                of_analysis = self._ofa.analyze(symbol, lookback_minutes=lookback_minutes)
                if of_analysis:
                    of_dict = of_analysis.to_dict() if hasattr(of_analysis, "to_dict") else {}
                    result["cumulative_delta"] = of_dict.get("cumulative_delta")
                    result["buy_pressure"] = of_dict.get("buy_volume")
                    result["sell_pressure"] = of_dict.get("sell_volume")
            except Exception as exc:
                logger.warning("Order flow summary error for %s: %s", symbol, exc)

        # Institutional data
        if self._inst is not None:
            try:
                smart = self._inst.get_smart_money_direction(symbol, lookback_minutes=lookback_minutes)
                if smart is not None:
                    if hasattr(smart, "to_dict"):
                        direction = smart.to_dict().get("direction")
                    elif hasattr(smart, "direction"):
                        direction = smart.direction
                    else:
                        direction = smart
                    result["smart_money_direction"] = direction
            except Exception as exc:
                logger.warning("Institutional summary error for %s: %s", symbol, exc)

        # Advanced data
        if self._adv is not None:
            try:
                stacked = self._adv.get_stacked_imbalances(symbol, lookback_minutes=lookback_minutes)
                result["large_order_count"] = len(stacked) if stacked else 0
            except Exception as exc:
                logger.warning("Advanced summary error for %s: %s", symbol, exc)

        bias, voted, declared = self.bias_with_quorum(symbol)
        result["bias"] = bias
        # Reported beside the bias, not only in a log line: a consumer must be
        # able to tell a full poll from a partial one without reading the source.
        result["bias_voters"] = voted
        result["bias_voters_total"] = declared
        return result

    # ----------------------------------------------------------------
    # Bias helpers
    # ----------------------------------------------------------------

    def _bias_vote_dom(self, symbol: str) -> str | None:
        """Return DOM bias vote or None."""
        if self._dom is None:
            return None
        try:
            analysis = self._dom.get_order_book_analysis(symbol)
            if analysis and analysis.market_bias in ("bullish", "bearish"):
                return analysis.market_bias
        except Exception as exc:
            logger.warning("DOM get_bias error for %s: %s", symbol, exc)
        return None

    #: Logged once per process rather than per call. The condition below is
    #: structural — it cannot change between invocations — so warning on every
    #: vote would flood a hot path with the same sentence.
    _advanced_vote_warned: bool = False

    def _bias_vote_advanced(self, symbol: str) -> str | None:
        """The advanced directional vote (OF-VOTER).

        Two reads of the same trade flow must agree before this votes:

        * **Pressure** — ``buy_pressure`` over the last 15 minutes. At or above
          :data:`PRESSURE_BULLISH_PCT` it reads bullish; at or below
          :data:`PRESSURE_BEARISH_PCT` (i.e. sellers at 60% or more) it reads
          bearish.
        * **Oscillator** — ``(buy - sell) / total`` over the last trades, in
          -100..+100. Above :data:`OSCILLATOR_THRESHOLD` it reads bullish, below
          its negative it reads bearish. The same ±20 the analyzer already uses
          for its own ``signal`` field.

        If either read is missing (no ticks) or they disagree, the voter abstains
        and returns None, so :meth:`bias_with_quorum` reports one fewer vote
        rather than a split decided by a single read. The thresholds are a
        modelling choice recorded in ADR 0026 and are reviewable there.
        """
        if self._adv is None:
            return None
        try:
            pressure = self._adv.get_pressure_gauges(symbol, lookback_minutes=PRESSURE_LOOKBACK_MINUTES)
            oscillator = self._adv.get_order_flow_oscillator(symbol)
        except Exception as exc:
            logger.warning("Advanced get_bias error for %s: %s", symbol, exc)
            return None
        if pressure is None or oscillator is None:
            return None

        buy_pct = float(pressure["buy_pressure"])
        if buy_pct >= PRESSURE_BULLISH_PCT:
            pressure_read = "bullish"
        elif buy_pct <= PRESSURE_BEARISH_PCT:
            pressure_read = "bearish"
        else:
            return None

        value = float(oscillator.value)
        if value > OSCILLATOR_THRESHOLD:
            oscillator_read = "bullish"
        elif value < -OSCILLATOR_THRESHOLD:
            oscillator_read = "bearish"
        else:
            return None

        return pressure_read if pressure_read == oscillator_read else None

    def _bias_vote_institutional(self, symbol: str) -> str | None:
        """Return institutional bias vote or None."""
        if self._inst is None:
            return None
        try:
            direction = self._inst.get_smart_money_direction(symbol)
            if direction is not None:
                dir_str = getattr(direction, "direction", direction)
                if isinstance(dir_str, str) and dir_str in ("bullish", "bearish"):
                    return dir_str
        except Exception as exc:
            logger.warning("Institutional get_bias error for %s: %s", symbol, exc)
        return None

    def bias_with_quorum(self, symbol: str) -> tuple[str, int, int]:
        """Aggregated bias, plus how many of the declared voters actually voted.

        The count is the point. ``get_bias`` consults three vote functions and
        tallies only the non-``None`` answers, so a voter that cannot answer
        disappears from the result rather than reducing confidence in it — and
        "bullish" decided by two voters is indistinguishable in the output from
        "bullish" decided by three. Any consumer weighting this signal is
        weighting a quorum it cannot see.

        Today that is exactly the situation: the advanced voter declines
        (OF-VOTER), so the honest reading of every bias this returns is
        two-of-three.

        Returns ``(bias, voted, declared)``.
        """
        voters = (
            self._bias_vote_dom,
            self._bias_vote_advanced,
            self._bias_vote_institutional,
        )
        votes = [v for v in (fn(symbol) for fn in voters) if v is not None]

        bull = votes.count("bullish")
        bear = votes.count("bearish")
        if bull > bear:
            bias = "bullish"
        elif bear > bull:
            bias = "bearish"
        else:
            bias = "neutral"
        return bias, len(votes), len(voters)

    def get_bias(self, symbol: str) -> str:
        """
        Get aggregated directional bias for a symbol via majority vote.

        Returns 'bullish', 'bearish', or 'neutral'. Use
        :meth:`bias_with_quorum` when the number of voters that answered
        matters — with the advanced voter unwired it is two of three.
        """
        bias, _voted, _declared = self.bias_with_quorum(symbol)
        return bias


# ================================================================
# FACTORY FUNCTION
# ================================================================


def create_dashboard(
    order_flow_config: dict | None = None,
    dom_config: dict | None = None,
    time_sales_config: dict | None = None,
    advanced_config: dict | None = None,
    institutional_config: dict | None = None,
) -> OrderFlowDashboard:
    """
    Factory function to create a fully-initialised OrderFlowDashboard.

    Args:
        order_flow_config: Optional config for OrderFlowAnalyzer
        dom_config: Optional config for DepthOfMarketService
        time_sales_config: Optional config for TimeAndSalesService
        advanced_config: Optional config for AdvancedOrderFlowAnalyzer
        institutional_config: Optional config for InstitutionalFlowDetector

    Returns:
        OrderFlowDashboard with all components initialised
    """
    return OrderFlowDashboard(
        order_flow_analyzer=get_order_flow_analyzer(),
        institutional_detector=get_institutional_detector(),
        advanced_analyzer=get_advanced_order_flow_analyzer(),
        time_and_sales=get_time_and_sales_service(),
        dom_service=get_dom_service(),
    )


# ================================================================
# FASTAPI INTEGRATION
# ================================================================


def create_dashboard_router(dashboard: OrderFlowDashboard):
    """
    Create FastAPI router for the order flow dashboard.

    Args:
        dashboard: OrderFlowDashboard instance

    Returns:
        FastAPI APIRouter
    """
    from fastapi import APIRouter, Depends, HTTPException

    from api.auth import get_current_user

    # T0-02 (owner decision 2026-11-27): market data and analysis require a token.
    router = APIRouter(prefix="/api/dashboard", tags=["Order Flow Dashboard"], dependencies=[Depends(get_current_user)])

    @router.get("/{symbol}/complete")
    async def get_complete_analysis(symbol: str, lookback_minutes: int = 60):
        """Get complete order flow analysis for a symbol."""
        return dashboard.get_complete_analysis(symbol, lookback_minutes)

    def _require_data(symbol: str) -> None:
        """Refuse to derive a read from a symbol with no ingested ticks."""
        if not dashboard.has_data(symbol):
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No order-flow data recorded for {symbol}. This is not a neutral "
                    "market read: no tick has been ingested for this symbol."
                ),
            )

    @router.get("/{symbol}/bias")
    async def get_market_bias(symbol: str, lookback_minutes: int = 60):
        """Get market bias summary."""
        _require_data(symbol)
        return dashboard.get_market_bias(symbol, lookback_minutes)

    @router.get("/{symbol}/levels")
    async def get_key_levels(symbol: str):
        """Get key S/R levels."""
        _require_data(symbol)
        return dashboard.get_key_levels(symbol)

    return router


# Global instance
_dashboard: OrderFlowDashboard | None = None


def get_order_flow_dashboard() -> OrderFlowDashboard:
    """Get the global Order Flow Dashboard instance."""
    global _dashboard
    if _dashboard is None:
        _dashboard = create_dashboard()
    return _dashboard


# Module-level router — imported by core.router_registry
router = create_dashboard_router(get_order_flow_dashboard())
