# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Performance Analytics Dashboard

Comprehensive performance analytics including:
- Equity curve analysis
- Strategy comparison
- Trade statistics
- Performance attribution
- Risk metrics visualization data
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from typing import Any

import numpy as np

from analytics.ratios import downside_deviation

logger = logging.getLogger(__name__)


class MetricPeriod(Enum):
    """Time periods for metric calculation."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"
    ALL_TIME = "all_time"


@dataclass
class TradeRecord:
    """Record of a completed trade."""

    id: str
    symbol: str
    strategy: str
    side: str
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    quantity: float
    pnl: float
    pnl_percent: float
    commission: float
    duration_minutes: int
    max_favorable_excursion: float
    max_adverse_excursion: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class EquityPoint:
    """Single point on equity curve."""

    timestamp: datetime
    equity: float
    cash: float
    open_pnl: float
    drawdown: float
    drawdown_pct: float
    high_water_mark: float


@dataclass
class StrategyPerformance:
    """Performance metrics for a single strategy."""

    strategy_name: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    total_pnl: float
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    profit_factor: float
    expectancy: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: float
    avg_trade_duration_minutes: float
    trades_per_day: float
    recovery_factor: float


@dataclass
class PerformanceReport:
    """Comprehensive performance report."""

    period: MetricPeriod
    start_date: datetime
    end_date: datetime
    starting_equity: float
    ending_equity: float
    total_return: float
    total_return_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    expectancy: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown: float
    max_drawdown_pct: float
    avg_daily_return: float
    volatility: float
    best_day: float
    worst_day: float
    longest_winning_streak: int
    longest_losing_streak: int
    trades_by_symbol: dict[str, int]
    trades_by_strategy: dict[str, int]
    pnl_by_symbol: dict[str, float]
    pnl_by_strategy: dict[str, float]
    equity_curve: list[EquityPoint]
    monthly_returns: dict[str, float]

    def to_dict(self) -> dict:
        return {
            "period": self.period.value,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "starting_equity": self.starting_equity,
            "ending_equity": self.ending_equity,
            "total_return": self.total_return,
            "total_return_pct": self.total_return_pct,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": self.win_rate,
            "avg_win": self.avg_win,
            "avg_loss": self.avg_loss,
            "profit_factor": self.profit_factor,
            "expectancy": self.expectancy,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "calmar_ratio": self.calmar_ratio,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_pct": self.max_drawdown_pct,
            "avg_daily_return": self.avg_daily_return,
            "volatility": self.volatility,
            "best_day": self.best_day,
            "worst_day": self.worst_day,
            "longest_winning_streak": self.longest_winning_streak,
            "longest_losing_streak": self.longest_losing_streak,
            "trades_by_symbol": self.trades_by_symbol,
            "trades_by_strategy": self.trades_by_strategy,
            "pnl_by_symbol": self.pnl_by_symbol,
            "pnl_by_strategy": self.pnl_by_strategy,
            "monthly_returns": self.monthly_returns,
        }


class PerformanceAnalytics:
    """
    Comprehensive performance analytics engine.

    Features:
    - Equity curve tracking
    - Trade-by-trade analysis
    - Strategy comparison
    - Risk-adjusted metrics
    - Performance attribution
    """

    def __init__(self, initial_equity: float = 10000.0, risk_free_rate: float = 0.05):
        """
        Initialize analytics engine.

        Args:
            initial_equity: Starting account balance
            risk_free_rate: Annual risk-free rate for Sharpe calculation
        """
        self.initial_equity = initial_equity
        self.current_equity = initial_equity
        self.risk_free_rate = risk_free_rate

        # Trade records
        self.trades: list[TradeRecord] = []

        # Equity curve
        self.equity_curve: list[EquityPoint] = []
        self.high_water_mark = initial_equity

        # Daily returns for metric calculations
        self.daily_returns: list[float] = []
        self.daily_equity: list[tuple[datetime, float]] = []

        # Initialize with starting point
        self._record_equity_point(initial_equity, 0, 0)

        logger.info("Performance Analytics initialized with equity: $%s", initial_equity)

    def record_trade(self, trade: TradeRecord):
        """Record a completed trade."""
        self.trades.append(trade)

        # Update equity
        self.current_equity += trade.pnl

        # Update high water mark
        self.high_water_mark = max(self.high_water_mark, self.current_equity)

        # Record equity point
        drawdown = self.high_water_mark - self.current_equity
        self._record_equity_point(
            self.current_equity,
            0,  # Open PnL would be tracked separately
            drawdown,
        )

        logger.debug("Trade recorded: %s - PnL: $%s", trade.id, trade.pnl)

    def _record_equity_point(self, equity: float, open_pnl: float, drawdown: float):
        """Record a point on the equity curve."""
        drawdown_pct = drawdown / self.high_water_mark if self.high_water_mark > 0 else 0

        point = EquityPoint(
            timestamp=datetime.now(UTC),
            equity=equity,
            cash=equity - open_pnl,
            open_pnl=open_pnl,
            drawdown=drawdown,
            drawdown_pct=drawdown_pct,
            high_water_mark=self.high_water_mark,
        )

        self.equity_curve.append(point)

        # Update daily equity for return calculations
        today = datetime.now(UTC).date()
        if not self.daily_equity or self.daily_equity[-1][0].date() != today:
            self.daily_equity.append((datetime.now(UTC), equity))

            # Calculate daily return
            if len(self.daily_equity) >= 2:
                prev_equity = self.daily_equity[-2][1]
                daily_return = (equity - prev_equity) / prev_equity if prev_equity > 0 else 0
                self.daily_returns.append(daily_return)

    def get_performance_report(self, period: MetricPeriod = MetricPeriod.ALL_TIME) -> PerformanceReport:
        """
        Generate comprehensive performance report.

        Args:
            period: Time period for analysis

        Returns:
            PerformanceReport object
        """
        # Filter trades by period
        now = datetime.now(UTC)
        start_date = self._get_period_start(period, now)
        filtered_trades = [t for t in self.trades if t.exit_time >= start_date]

        # Calculate basic metrics
        total_trades = len(filtered_trades)
        winning_trades = [t for t in filtered_trades if t.pnl > 0]
        losing_trades = [t for t in filtered_trades if t.pnl < 0]

        win_count = len(winning_trades)
        loss_count = len(losing_trades)
        win_rate = win_count / total_trades if total_trades > 0 else 0

        # PnL metrics
        sum(t.pnl for t in filtered_trades)
        gross_profit = sum(t.pnl for t in winning_trades)
        gross_loss = abs(sum(t.pnl for t in losing_trades))

        avg_win = gross_profit / win_count if win_count > 0 else 0
        avg_loss = gross_loss / loss_count if loss_count > 0 else 0

        # Use 999.0 instead of inf: JSON serialisers and DB columns reject inf.
        # A profit_factor of 999 is already "all wins, no losses" in practice.
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.0
        expectancy = (win_rate * avg_win) - ((1 - win_rate) * avg_loss)

        # Starting/ending equity for period
        start_equity = self.initial_equity
        if self.equity_curve:
            period_points = [p for p in self.equity_curve if p.timestamp >= start_date]
            if period_points:
                start_equity = period_points[0].equity
        end_equity = self.current_equity

        total_return = end_equity - start_equity
        total_return_pct = total_return / start_equity if start_equity > 0 else 0

        # Risk metrics
        sharpe = self._calculate_sharpe_ratio(filtered_trades)
        sortino = self._calculate_sortino_ratio(filtered_trades)
        max_dd, max_dd_pct = self._calculate_max_drawdown(period)
        # Guard: max_dd_pct could be nan (empty equity curve) or 0 (no drawdown).
        _calmar_dd = (
            max_dd_pct if (isinstance(max_dd_pct, float) and np.isfinite(max_dd_pct) and max_dd_pct > 0) else None
        )
        calmar = (total_return_pct * 365.0 / max(1, (now - start_date).days)) / _calmar_dd if _calmar_dd else 0.0

        # Daily metrics
        period_returns = self._get_period_returns(start_date)
        avg_daily = float(np.mean(period_returns)) if period_returns else 0.0
        volatility = float(np.std(np.nan_to_num(period_returns, nan=0.0)) * np.sqrt(252)) if period_returns else 0.0
        best_day = max(period_returns) if period_returns else 0
        worst_day = min(period_returns) if period_returns else 0

        # Streaks
        win_streak, loss_streak = self._calculate_streaks(filtered_trades)

        # Breakdown by symbol and strategy
        trades_by_symbol = self._group_count_by(filtered_trades, "symbol")
        trades_by_strategy = self._group_count_by(filtered_trades, "strategy")
        pnl_by_symbol = self._group_pnl_by(filtered_trades, "symbol")
        pnl_by_strategy = self._group_pnl_by(filtered_trades, "strategy")

        # Monthly returns
        monthly_returns = self._calculate_monthly_returns(filtered_trades)

        # Filter equity curve for period
        period_equity = [p for p in self.equity_curve if p.timestamp >= start_date]

        return PerformanceReport(
            period=period,
            start_date=start_date,
            end_date=now,
            starting_equity=start_equity,
            ending_equity=end_equity,
            total_return=total_return,
            total_return_pct=total_return_pct,
            total_trades=total_trades,
            winning_trades=win_count,
            losing_trades=loss_count,
            win_rate=win_rate,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            expectancy=expectancy,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            calmar_ratio=calmar,
            max_drawdown=max_dd,
            max_drawdown_pct=max_dd_pct,
            avg_daily_return=avg_daily,
            volatility=volatility,
            best_day=best_day,
            worst_day=worst_day,
            longest_winning_streak=win_streak,
            longest_losing_streak=loss_streak,
            trades_by_symbol=trades_by_symbol,
            trades_by_strategy=trades_by_strategy,
            pnl_by_symbol=pnl_by_symbol,
            pnl_by_strategy=pnl_by_strategy,
            equity_curve=period_equity,
            monthly_returns=monthly_returns,
        )

    def compare_strategies(self, strategies: list[str] | None = None) -> dict[str, StrategyPerformance]:
        """
        Compare performance across strategies.

        Args:
            strategies: List of strategy names to compare (None = all)

        Returns:
            Dict of strategy name to StrategyPerformance
        """
        if strategies is None:
            strategies = list({t.strategy for t in self.trades})

        results = {}

        for strategy in strategies:
            strategy_trades = [t for t in self.trades if t.strategy == strategy]

            if not strategy_trades:
                continue

            total = len(strategy_trades)
            winners = [t for t in strategy_trades if t.pnl > 0]
            losers = [t for t in strategy_trades if t.pnl < 0]

            win_count = len(winners)
            loss_count = len(losers)

            gross_profit = sum(t.pnl for t in winners)
            gross_loss = abs(sum(t.pnl for t in losers))
            total_pnl = sum(t.pnl for t in strategy_trades)

            avg_win = gross_profit / win_count if win_count > 0 else 0
            avg_loss = gross_loss / loss_count if loss_count > 0 else 0

            # Durations
            durations = [t.duration_minutes for t in strategy_trades]
            avg_duration = float(np.mean(durations)) if durations else 0.0

            # Days trading
            unique_days = {t.exit_time.date() for t in strategy_trades}
            trades_per_day = total / len(unique_days) if unique_days else 0

            results[strategy] = StrategyPerformance(
                strategy_name=strategy,
                total_trades=total,
                winning_trades=win_count,
                losing_trades=loss_count,
                win_rate=win_count / total if total > 0 else 0,
                total_pnl=total_pnl,
                avg_win=avg_win,
                avg_loss=avg_loss,
                largest_win=max((t.pnl for t in winners), default=0),
                largest_loss=min((t.pnl for t in losers), default=0),
                profit_factor=gross_profit / gross_loss if gross_loss > 0 else 999.0,
                expectancy=(win_count / total * avg_win) - (loss_count / total * avg_loss) if total > 0 else 0,
                sharpe_ratio=self._calculate_sharpe_ratio(strategy_trades),
                sortino_ratio=self._calculate_sortino_ratio(strategy_trades),
                max_drawdown=self._calculate_strategy_max_drawdown(strategy_trades),
                avg_trade_duration_minutes=avg_duration,
                trades_per_day=trades_per_day,
                recovery_factor=total_pnl / self._calculate_strategy_max_drawdown(strategy_trades)
                if self._calculate_strategy_max_drawdown(strategy_trades) > 0
                else 0,
            )

        return results

    def get_equity_curve_data(self, interval: str = "trade") -> list[dict]:
        """
        Get equity curve data for charting.

        Args:
            interval: 'trade', 'hourly', 'daily'

        Returns:
            List of data points for charting
        """
        if interval == "trade":
            return [
                {
                    "timestamp": p.timestamp.isoformat(),
                    "equity": p.equity,
                    "drawdown": p.drawdown,
                    "drawdown_pct": p.drawdown_pct,
                    "high_water_mark": p.high_water_mark,
                }
                for p in self.equity_curve
            ]
        if interval == "daily":
            return [{"timestamp": dt.isoformat(), "equity": eq} for dt, eq in self.daily_equity]
        return []

    def get_trade_distribution(self) -> dict[str, Any]:
        """Get trade distribution data for charting."""
        pnls = [t.pnl for t in self.trades]

        if not pnls:
            return {"histogram": [], "stats": {}}

        # Create histogram bins
        min_pnl = min(pnls)
        max_pnl = max(pnls)
        num_bins = min(20, len(pnls) // 5 + 1)

        num_bins = max(num_bins, 2)

        bin_width = (max_pnl - min_pnl) / num_bins if max_pnl != min_pnl else 1

        histogram = []
        for i in range(num_bins):
            bin_start = min_pnl + (i * bin_width)
            bin_end = bin_start + bin_width
            count = len([p for p in pnls if bin_start <= p < bin_end])
            histogram.append(
                {
                    "range": f"${bin_start:.0f} - ${bin_end:.0f}",
                    "count": count,
                    "bin_start": bin_start,
                    "bin_end": bin_end,
                }
            )

        return {
            "histogram": histogram,
            "stats": {
                "mean": np.mean(pnls),
                "median": np.median(pnls),
                "std": np.std(pnls),
                "skewness": self._calculate_skewness(pnls),
                "kurtosis": self._calculate_kurtosis(pnls),
                "min": min_pnl,
                "max": max_pnl,
                "total": sum(pnls),
            },
        }

    def get_time_analysis(self) -> dict[str, Any]:
        """Analyze performance by time (hour, day of week, etc.)."""
        if not self.trades:
            return {}

        # By hour
        hourly_pnl = {str(h): 0.0 for h in range(24)}
        hourly_count = {str(h): 0 for h in range(24)}

        # By day of week
        daily_pnl = {str(d): 0.0 for d in range(7)}  # 0=Monday
        daily_count = {str(d): 0 for d in range(7)}

        for trade in self.trades:
            hour = str(trade.entry_time.hour)
            day = str(trade.entry_time.weekday())

            hourly_pnl[hour] += trade.pnl
            hourly_count[hour] += 1
            daily_pnl[day] += trade.pnl
            daily_count[day] += 1

        return {
            "hourly": {
                "pnl": hourly_pnl,
                "count": hourly_count,
                "avg_pnl": {h: hourly_pnl[h] / hourly_count[h] if hourly_count[h] > 0 else 0 for h in hourly_pnl},
            },
            "daily": {
                "pnl": daily_pnl,
                "count": daily_count,
                "avg_pnl": {d: daily_pnl[d] / daily_count[d] if daily_count[d] > 0 else 0 for d in daily_pnl},
                "labels": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            },
        }

    # ============================================================
    # HELPER METHODS
    # ============================================================

    def _get_period_start(self, period: MetricPeriod, now: datetime) -> datetime:
        """Get start datetime for a period."""
        if period == MetricPeriod.DAY:
            return now - timedelta(days=1)
        if period == MetricPeriod.WEEK:
            return now - timedelta(weeks=1)
        if period == MetricPeriod.MONTH:
            return now - timedelta(days=30)
        if period == MetricPeriod.QUARTER:
            return now - timedelta(days=90)
        if period == MetricPeriod.YEAR:
            return now - timedelta(days=365)
        # ALL_TIME — return tz-aware minimum so comparisons with UTC timestamps work
        return datetime.min.replace(tzinfo=UTC)

    def _get_period_returns(self, start_date: datetime) -> list[float]:
        """Get daily returns for a period."""
        return [r for (dt, _), r in zip(self.daily_equity[:-1], self.daily_returns, strict=False) if dt >= start_date]

    def _calculate_sharpe_ratio(self, trades: list[TradeRecord]) -> float:
        """
        Annualised Sharpe ratio (√252 scaling, trade-frequency returns).

        Returns 0.0 when there are fewer than 2 trades or all returns are
        identical (zero variance).  Never returns NaN or ±inf.
        """
        if len(trades) < 2:
            return 0.0

        ret_arr = np.nan_to_num(
            np.array([t.pnl_percent for t in trades], dtype=float),
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )
        if len(ret_arr) == 0:
            return 0.0

        mean_return = float(np.mean(ret_arr))
        std_return = float(np.std(ret_arr, ddof=0))

        # Zero variance → all trades returned the same amount; ratio undefined.
        if std_return < 1e-12:
            return 0.0

        daily_rf = self.risk_free_rate / 252.0
        ratio = float(np.sqrt(252.0) * (mean_return - daily_rf) / std_return)  # healer: ignore — isfinite guard below

        # Guard against any residual NaN/inf from extreme inputs
        if not np.isfinite(ratio):
            return 0.0
        return ratio

    def _calculate_sortino_ratio(self, trades: list[TradeRecord]) -> float:
        """
        Annualised Sortino ratio over the RMS shortfall below the target.

        Returns 0.0 when there are fewer than 2 trades.
        Returns 0.0 (not ±inf) when there are no negative returns — callers
        and JSON serialisers cannot handle inf reliably.
        Never returns NaN or ±inf.
        """
        if len(trades) < 2:
            return 0.0

        returns = np.nan_to_num(
            np.array([t.pnl_percent for t in trades], dtype=float),
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )
        daily_rf = self.risk_free_rate / 252.0
        mean_return = float(np.mean(returns))

        # Downside deviation: RMS shortfall below the target over ALL trades.
        # This was `np.std(negative_returns, ddof=0)` — the dispersion among the
        # losses about the mean loss, over the losing trades only. F120 named
        # that defect and fixed it in the backtesting engines; this call site
        # kept its own copy. A run of identical losses has zero dispersion, so
        # the old denominator vanished and the ratio was reported as +inf for
        # exactly the series a downside measure exists to penalise.
        downside_std = downside_deviation(returns, target=daily_rf)

        if downside_std < 1e-12:
            # No shortfall below the target at all — the ratio is undefined.
            # Return 0.0 rather than inf: callers serialise this to JSON and
            # write it to a numeric column, and neither survives inf.
            return 0.0

        ratio = float(np.sqrt(252.0) * (mean_return - daily_rf) / downside_std)  # healer: ignore — isfinite guard below

        if not np.isfinite(ratio):
            return 0.0
        return ratio

    def _calculate_max_drawdown(self, period: MetricPeriod) -> tuple[float, float]:
        """Calculate max drawdown for period."""
        start_date = self._get_period_start(period, datetime.now(UTC))
        period_points = [p for p in self.equity_curve if p.timestamp >= start_date]

        if not period_points:
            return 0.0, 0.0

        max_dd = max(p.drawdown for p in period_points)
        max_dd_pct = max(p.drawdown_pct for p in period_points)

        return max_dd, max_dd_pct

    def _calculate_strategy_max_drawdown(self, trades: list[TradeRecord]) -> float:
        """Calculate max drawdown for strategy trades."""
        if not trades:
            return 0.0

        equity = self.initial_equity
        peak = equity
        max_dd = 0.0

        for trade in sorted(trades, key=lambda t: t.exit_time):
            equity += trade.pnl
            peak = max(peak, equity)
            dd = peak - equity
            max_dd = max(max_dd, dd)

        return max_dd

    def _calculate_streaks(self, trades: list[TradeRecord]) -> tuple[int, int]:
        """Calculate winning and losing streaks."""
        if not trades:
            return 0, 0

        sorted_trades = sorted(trades, key=lambda t: t.exit_time)

        max_win_streak = current_win_streak = 0
        max_loss_streak = current_loss_streak = 0

        for trade in sorted_trades:
            if trade.pnl > 0:
                current_win_streak += 1
                current_loss_streak = 0
                max_win_streak = max(max_win_streak, current_win_streak)
            elif trade.pnl < 0:
                current_loss_streak += 1
                current_win_streak = 0
                max_loss_streak = max(max_loss_streak, current_loss_streak)

        return max_win_streak, max_loss_streak

    def _group_count_by(self, trades: list[TradeRecord], field: str) -> dict[str, int]:
        """Group and count trades by field."""
        result: dict[str, int] = {}
        for trade in trades:
            key = str(getattr(trade, field, "unknown"))
            result[key] = result.get(key, 0) + 1
        return result

    def _group_pnl_by(self, trades: list[TradeRecord], field: str) -> dict[str, float]:
        """Group and sum PnL by field."""
        result: dict[str, float] = {}
        for trade in trades:
            key = str(getattr(trade, field, "unknown"))
            result[key] = result.get(key, 0.0) + trade.pnl
        return result

    def _calculate_monthly_returns(self, trades: list[TradeRecord]) -> dict[str, float]:
        """Calculate monthly returns."""
        monthly: dict[str, float] = {}
        for trade in trades:
            key = trade.exit_time.strftime("%Y-%m")
            monthly[key] = monthly.get(key, 0.0) + trade.pnl
        return monthly

    def _calculate_skewness(self, values: list[float]) -> float:
        """Fisher-Pearson skewness. Returns 0.0 for n<3 or zero-variance input."""
        if len(values) < 3:
            return 0.0
        arr = np.nan_to_num(np.array(values, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
        n = len(arr)
        mean = float(np.mean(arr))
        std = float(np.std(arr, ddof=0))
        if std < 1e-12:
            return 0.0
        result = float((n / ((n - 1) * (n - 2))) * np.sum(((arr - mean) / std) ** 3))
        return result if np.isfinite(result) else 0.0

    def _calculate_kurtosis(self, values: list[float]) -> float:
        """Excess kurtosis (Fisher). Returns 0.0 for n<4 or zero-variance input."""
        if len(values) < 4:
            return 0.0
        arr = np.nan_to_num(np.array(values, dtype=float), nan=0.0, posinf=0.0, neginf=0.0)
        n = len(arr)
        mean = float(np.mean(arr))
        std = float(np.std(arr, ddof=0))
        if std < 1e-12:
            return 0.0
        result = float(
            ((n * (n + 1)) / ((n - 1) * (n - 2) * (n - 3))) * np.sum(((arr - mean) / std) ** 4)
            - (3 * (n - 1) ** 2) / ((n - 2) * (n - 3))
        )
        return result if np.isfinite(result) else 0.0

    def get_summary(self) -> dict[str, Any]:
        """Get quick performance summary."""
        total_trades = len(self.trades)
        winners = len([t for t in self.trades if t.pnl > 0])
        total_pnl = sum(t.pnl for t in self.trades)

        return {
            "current_equity": self.current_equity,
            "total_return": self.current_equity - self.initial_equity,
            "total_return_pct": (self.current_equity - self.initial_equity) / self.initial_equity,
            "total_trades": total_trades,
            "win_rate": winners / total_trades if total_trades > 0 else 0,
            "total_pnl": total_pnl,
            "high_water_mark": self.high_water_mark,
            "current_drawdown": self.high_water_mark - self.current_equity,
            "current_drawdown_pct": (self.high_water_mark - self.current_equity) / self.high_water_mark
            if self.high_water_mark > 0
            else 0,
        }
