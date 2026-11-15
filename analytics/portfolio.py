# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Portfolio Analytics Module
Multi-asset backtesting, portfolio optimization, correlation analysis, risk metrics
"""

import json
import logging
import warnings
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

# Visualization
import matplotlib.pyplot as plt

try:
    import seaborn as sns  # type: ignore[import-untyped]

    SEABORN_AVAILABLE = True
except ImportError:
    sns = None
    SEABORN_AVAILABLE = False

# Optimization
try:
    from scipy.optimize import minimize

    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False


class PortfolioAnalytics:
    """
    Comprehensive portfolio analytics for multi-asset strategies
    """

    def __init__(self, risk_free_rate: float = 0.02):
        self.risk_free_rate = risk_free_rate
        self.returns_data: pd.DataFrame | None = None
        self.weights: np.ndarray | None = None
        self.assets: list[str] = []

    def load_returns_data(self, returns_df: pd.DataFrame):
        """Load historical returns data for analysis"""
        self.returns_data = returns_df.dropna()
        self.assets = list(returns_df.columns)
        logger.info("Loaded returns data: %d periods, %d assets", len(self.returns_data), len(self.assets))

    def calculate_correlation_matrix(self, save_path: str | None = None) -> pd.DataFrame:
        """Calculate and visualize correlation matrix"""
        if self.returns_data is None:
            raise ValueError("No returns data loaded")

        corr_matrix = self.returns_data.corr()

        # Plot
        plt.figure(figsize=(12, 10))
        mask = np.triu(np.ones_like(corr_matrix, dtype=bool))
        if SEABORN_AVAILABLE and sns is not None:
            sns.heatmap(
                corr_matrix,
                mask=mask,
                annot=True,
                fmt=".2f",
                cmap="RdYlBu_r",
                center=0,
                square=True,
                linewidths=0.5,
                cbar_kws={"shrink": 0.8},
            )
        else:
            plt.imshow(corr_matrix, cmap="RdYlBu_r", aspect="auto")
            plt.colorbar(shrink=0.8)
        plt.title("Asset Correlation Matrix", fontsize=14, fontweight="bold")
        plt.tight_layout()

        if save_path:
            Path(save_path).parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(save_path, dpi=300, bbox_inches="tight")
            logger.info("Correlation matrix saved: %s", save_path)

        plt.show()
        return corr_matrix

    def calculate_covariance_matrix(self) -> pd.DataFrame:
        """Calculate covariance matrix"""
        if self.returns_data is None:
            raise ValueError("No returns data loaded")
        return self.returns_data.cov()

    def portfolio_performance(self, weights: np.ndarray) -> tuple[float, float, float]:
        """
        Calculate portfolio return, volatility, and Sharpe ratio

        Returns:
            (expected_return, volatility, sharpe_ratio)
        """
        if self.returns_data is None:
            raise ValueError("No returns data loaded")

        returns = self.returns_data.dropna().mean() * 252  # Annualized
        cov_matrix = self.returns_data.dropna().cov() * 252  # Annualized

        portfolio_return = np.dot(weights, returns)
        port_var = float(np.dot(weights.T, np.dot(cov_matrix, weights)))
        portfolio_volatility = np.sqrt(max(port_var, 1e-12))
        sharpe_ratio = (portfolio_return - self.risk_free_rate) / portfolio_volatility

        return portfolio_return, portfolio_volatility, sharpe_ratio

    def negative_sharpe(self, weights: np.ndarray) -> float:
        """Negative Sharpe ratio for optimization"""
        return -self.portfolio_performance(weights)[2]

    def portfolio_volatility(self, weights: np.ndarray) -> float:
        """Portfolio volatility for optimization"""
        return self.portfolio_performance(weights)[1]

    def optimize_portfolio(
        self,
        target_return: float | None = None,
        target_risk: float | None = None,
        max_sharpe: bool = True,
        allow_short: bool = False,
        max_position_size: float = 0.5,
    ) -> dict[str, Any]:
        """
        Optimize portfolio weights using mean-variance optimization

        Args:
            target_return: Target annualized return (optional)
            target_risk: Target annualized volatility (optional)
            max_sharpe: Maximize Sharpe ratio (default True)
            allow_short: Allow short positions
            max_position_size: Maximum weight for any single asset

        Returns:
            Dictionary with optimal weights and performance metrics
        """
        if not SCIPY_AVAILABLE:
            raise ImportError("scipy not installed. Run: pip install scipy")

        if self.returns_data is None:
            raise ValueError("No returns data loaded")

        n_assets = len(self.assets)

        # Constraints
        constraints = [{"type": "eq", "fun": lambda x: np.sum(x) - 1}]  # Sum of weights = 1

        if target_return is not None:
            constraints.append(
                {
                    "type": "eq",
                    "fun": lambda x: self.portfolio_performance(x)[0] - target_return,
                }
            )

        # Bounds
        if allow_short:
            bounds = [(-max_position_size, max_position_size) for _ in range(n_assets)]
        else:
            bounds = [(0, max_position_size) for _ in range(n_assets)]

        # Initial guess
        x0 = np.array([1 / n_assets] * n_assets)

        # Optimization
        if max_sharpe and target_return is None and target_risk is None:
            # Maximize Sharpe ratio
            result = minimize(  # type: ignore[call-overload]
                self.negative_sharpe,
                x0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
            )
        elif target_risk is not None:
            # Minimize risk for target return
            result = minimize(  # type: ignore[call-overload]
                self.portfolio_volatility,
                x0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
            )
        else:
            # Minimize volatility
            result = minimize(  # type: ignore[call-overload]
                self.portfolio_volatility,
                x0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
            )

        if result.success:
            optimal_weights = result.x
            ret, vol, sharpe = self.portfolio_performance(optimal_weights)

            return {
                "success": True,
                "weights": dict(zip(self.assets, optimal_weights.round(4), strict=False)),
                "expected_return": ret,
                "volatility": vol,
                "sharpe_ratio": sharpe,
                "allocation": pd.Series(optimal_weights, index=self.assets).sort_values(ascending=False),
            }
        return {"success": False, "message": result.message}

    def generate_efficient_frontier(self, n_portfolios: int = 100, save_path: str | None = None) -> pd.DataFrame:
        """
        Generate efficient frontier by simulating random portfolios

        Returns:
            DataFrame with portfolio returns, volatility, and Sharpe ratios
        """
        if self.returns_data is None:
            raise ValueError("No returns data loaded")

        n_assets = len(self.assets)

        # Build the true efficient frontier via SLSQP:
        # sweep target returns from min to max and solve min-variance at each.
        cov = self.returns_data.dropna().cov().values * 252
        mu = self.returns_data.dropna().mean().values * 252  # type: ignore[operator]
        mu_min, mu_max = float(mu.min()), float(mu.max())  # type: ignore[union-attr]
        target_returns = np.linspace(mu_min, mu_max, n_portfolios)

        results = []
        for target_ret in target_returns:
            constraints = [
                {"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
                {"type": "eq", "fun": lambda w, tr=target_ret: float(np.dot(w, mu)) - tr},
            ]
            bounds = [(0.0, 1.0)] * n_assets
            w0 = np.full(n_assets, 1.0 / n_assets)
            res = minimize(  # type: ignore[call-overload]
                lambda w: float(w @ cov @ w),
                w0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
                options={"ftol": 1e-9, "maxiter": 500},
            )
            weights = res.x if res.success else w0
            weights = np.maximum(weights, 0.0)
            s = weights.sum()
            weights = weights / s if s > 0 else w0

            ret, vol, sharpe = self.portfolio_performance(weights)

            results.append(
                {
                    "return": ret,
                    "volatility": vol,
                    "sharpe": sharpe,
                    **dict(zip(self.assets, weights, strict=False)),
                }
            )

        df = pd.DataFrame(results)

        # Plot efficient frontier
        plt.figure(figsize=(12, 8))
        scatter = plt.scatter(
            df["volatility"],
            df["return"],
            c=df["sharpe"],
            cmap="viridis",
            alpha=0.6,
            s=30,
        )
        plt.colorbar(scatter, label="Sharpe Ratio")

        # Highlight max Sharpe portfolio
        max_sharpe_idx = df["sharpe"].idxmax()
        plt.scatter(
            df.loc[max_sharpe_idx, "volatility"],  # type: ignore[index]
            df.loc[max_sharpe_idx, "return"],  # type: ignore[index]
            c="red",
            s=200,
            marker="*",
            label="Max Sharpe",
            edgecolors="black",
        )

        # Highlight min volatility portfolio
        min_vol_idx = df["volatility"].idxmin()
        plt.scatter(
            df.loc[min_vol_idx, "volatility"],  # type: ignore[index]
            df.loc[min_vol_idx, "return"],  # type: ignore[index]
            c="blue",
            s=200,
            marker="*",
            label="Min Volatility",
            edgecolors="black",
        )

        plt.xlabel("Annualized Volatility")
        plt.ylabel("Annualized Return")
        plt.title("Efficient Frontier")
        plt.legend()
        plt.grid(True, alpha=0.3)

        if save_path:
            Path(save_path).parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(save_path, dpi=300, bbox_inches="tight")
            logger.info("Efficient frontier saved: %s", save_path)

        plt.show()
        return df

    def calculate_risk_metrics(self, weights: np.ndarray) -> dict[str, float]:
        """
        Calculate comprehensive risk metrics for portfolio
        """
        if self.returns_data is None:
            raise ValueError("No returns data loaded")

        # Portfolio returns series — drop NaN before any calculation
        portfolio_returns = (self.returns_data * weights).sum(axis=1).dropna()

        # Basic metrics
        total_return = (1 + portfolio_returns).prod() - 1  # type: ignore[operator]
        annualized_return = portfolio_returns.mean() * 252
        volatility = portfolio_returns.std() * np.sqrt(252)

        # Sharpe ratio
        sharpe = (annualized_return - self.risk_free_rate) / volatility if volatility > 0 else 0

        # Sortino ratio (downside deviation)
        downside_returns = portfolio_returns[portfolio_returns < 0]
        downside_std = (
            float(np.nan_to_num(downside_returns.std(), nan=0.0)) * np.sqrt(252) if len(downside_returns) > 1 else 0.0
        )
        sortino = (annualized_return - self.risk_free_rate) / downside_std if downside_std > 0 else 0

        # Maximum drawdown
        cumulative = (1 + portfolio_returns).cumprod()
        rolling_max = cumulative.expanding().max()
        drawdown = (cumulative - rolling_max) / rolling_max.replace(0, np.nan)
        max_drawdown = drawdown.min()

        # Calmar ratio
        calmar = annualized_return / abs(max_drawdown) if max_drawdown != 0 else 0

        # VaR (Value at Risk) - 95% confidence
        var_95 = np.percentile(portfolio_returns, 5) if len(portfolio_returns) > 0 else 0.0

        # CVaR (Conditional VaR)
        tail = portfolio_returns[portfolio_returns <= var_95]
        cvar_95 = float(tail.mean()) if len(tail) > 0 else float(var_95)

        # Beta (market correlation) - assumes first asset is market
        if len(self.assets) > 1:
            market_returns = self.returns_data.iloc[:, 0].dropna()
            aligned = portfolio_returns.align(market_returns, join="inner")[0]
            market_aligned = portfolio_returns.align(market_returns, join="inner")[1]
            market_variance = float(market_aligned.var())
            if market_variance > 0 and len(aligned) > 1:
                covariance = float(np.cov(aligned.values, market_aligned.values)[0][1])  # type: ignore[arg-type]
                beta = covariance / market_variance
            else:
                beta = 1.0
        else:
            beta = 1.0

        # Treynor ratio
        treynor = (annualized_return - self.risk_free_rate) / beta if beta != 0 else 0

        # Information ratio (vs equal weight benchmark)
        benchmark_returns = self.returns_data.mean(axis=1).dropna()
        active_returns = (portfolio_returns - benchmark_returns).dropna()
        tracking_error = active_returns.std() * np.sqrt(252)
        information_ratio = active_returns.mean() * 252 / tracking_error if tracking_error > 0 else 0

        return {
            "total_return": total_return,
            "annualized_return": annualized_return,
            "volatility": volatility,
            "sharpe_ratio": sharpe,
            "sortino_ratio": sortino,
            "max_drawdown": max_drawdown,
            "calmar_ratio": calmar,
            "var_95": var_95,
            "cvar_95": cvar_95,
            "beta": beta,
            "treynor_ratio": treynor,
            "information_ratio": information_ratio,
            "skewness": portfolio_returns.skew(),
            "kurtosis": portfolio_returns.kurtosis(),
            "downside_deviation": downside_std,
        }

    def generate_report(self, weights: np.ndarray, output_dir: str = "analytics/outputs") -> str:
        """Generate comprehensive portfolio report"""
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")

        # Calculate metrics
        metrics = self.calculate_risk_metrics(weights)

        # Performance
        perf = self.portfolio_performance(weights)

        # Create report
        report = {
            "timestamp": datetime.now(UTC).isoformat(),
            "assets": self.assets,
            "weights": dict(zip(self.assets, weights.round(4), strict=False)),
            "performance": {
                "expected_return": perf[0],
                "volatility": perf[1],
                "sharpe_ratio": perf[2],
            },
            "risk_metrics": metrics,
            "correlation_matrix": self.calculate_correlation_matrix().to_dict(),
        }

        # Save JSON report
        report_path = Path(output_dir) / f"portfolio_report_{timestamp}.json"
        with Path(report_path).open("w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, default=str)

        # Save metrics CSV
        metrics_df = pd.DataFrame([metrics])
        metrics_path = Path(output_dir) / f"risk_metrics_{timestamp}.csv"
        metrics_df.to_csv(metrics_path, index=False)

        # Save weights CSV
        weights_df = pd.DataFrame(
            {
                "asset": self.assets,
                "weight": weights,
                "percentage": (weights * 100).round(2),
            }
        ).sort_values("weight", ascending=False)
        weights_path = Path(output_dir) / f"portfolio_weights_{timestamp}.csv"
        weights_df.to_csv(weights_path, index=False)

        logger.info("Portfolio report saved to %s/", output_dir)
        return str(report_path)


class MultiAssetBacktester:
    """
    Event-driven backtester for multi-asset portfolios
    """

    def __init__(self, initial_capital: float = 100000.0, commission_rate: float = 0.001):
        self.initial_capital = initial_capital
        self.commission_rate = commission_rate

        self.positions: dict[str, float] = {}
        self.cash = initial_capital
        self.equity_history: list[dict] = []
        self.trades: list[dict] = []

    def run_backtest(
        self,
        prices_df: pd.DataFrame,
        weights_df: pd.DataFrame,
        rebalance_freq: str = "M",  # 'D' daily, 'W' weekly, 'M' monthly
    ) -> pd.DataFrame:
        """
        Run multi-asset backtest with periodic rebalancing

        Args:
            prices_df: DataFrame with price data for each asset
            weights_df: DataFrame with target weights over time
            rebalance_freq: Rebalancing frequency
        """
        logger.info("Starting multi-asset backtest: $%.2f", self.initial_capital)
        logger.info("Assets: %s", list(prices_df.columns))
        logger.info("Rebalancing: %s", rebalance_freq)

        # Initialize positions
        for asset in prices_df.columns:
            self.positions[asset] = 0.0

        # Resample weights to rebalancing frequency
        if rebalance_freq == "M":
            rebalance_dates = weights_df.resample("M").last().index
        elif rebalance_freq == "W":
            rebalance_dates = weights_df.resample("W").last().index
        else:
            rebalance_dates = weights_df.index

        # Iterate through dates
        for date in prices_df.index:
            current_prices = prices_df.loc[date]

            # Check if rebalancing needed
            if date in rebalance_dates or date == prices_df.index[0]:
                # Get target weights for this date
                # Forward fill last known weights if date not in index
                target_weights = weights_df.loc[date] if date in weights_df.index else weights_df.loc[:date].iloc[-1]

                self._rebalance(date, current_prices, target_weights)

            # Calculate portfolio value
            portfolio_value = self._calculate_portfolio_value(current_prices)

            self.equity_history.append(
                {
                    "timestamp": date,
                    "equity": portfolio_value,
                    "cash": self.cash,
                    "positions": self.positions.copy(),
                }
            )

        # Convert to DataFrame
        equity_df = pd.DataFrame(self.equity_history)
        equity_df.set_index("timestamp", inplace=True)

        # Calculate performance metrics
        returns = equity_df["equity"].pct_change(fill_method=None).dropna()

        logger.info("Backtest complete:")
        logger.info("Final equity: $%.2f", equity_df["equity"].iloc[-1])
        logger.info("Total return: %.2f%%", (equity_df["equity"].iloc[-1] / self.initial_capital - 1) * 100)
        logger.info("Sharpe ratio: %.2f", (returns.mean() * 252) / (returns.std() * np.sqrt(252)))

        return equity_df

    def _rebalance(self, date: datetime, prices: pd.Series, target_weights: pd.Series):
        """Rebalance portfolio to target weights"""
        # Calculate current portfolio value
        current_value = self._calculate_portfolio_value(prices)

        # Calculate target dollar values
        target_values = current_value * target_weights

        # Calculate current dollar values
        current_values = pd.Series({asset: self.positions.get(asset, 0) * prices[asset] for asset in prices.index})

        # Calculate trades needed
        trades = target_values - current_values

        # Execute trades
        for asset, trade_value in trades.items():
            if abs(trade_value) > 0.01:  # Minimum trade size
                trade_quantity = trade_value / prices[asset]  # type: ignore[call-overload]
                commission = abs(trade_value) * self.commission_rate

                # Update positions
                self.positions[asset] = self.positions.get(asset, 0) + trade_quantity  # type: ignore[index, call-overload]

                # Update cash
                self.cash -= trade_value + commission

                # Record trade
                self.trades.append(
                    {
                        "timestamp": date,
                        "asset": asset,
                        "quantity": trade_quantity,
                        "price": prices[asset],  # type: ignore[call-overload]
                        "value": trade_value,
                        "commission": commission,
                        "action": "buy" if trade_quantity > 0 else "sell",
                    }
                )

    def _calculate_portfolio_value(self, prices: pd.Series) -> float:
        """Calculate total portfolio value"""
        position_value = sum(self.positions.get(asset, 0) * price for asset, price in prices.items())  # type: ignore[call-overload]
        return self.cash + position_value

    def save_results(self, output_dir: str = "analytics/outputs"):
        """Save backtest results"""
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")

        # Save equity curve
        equity_df = pd.DataFrame(self.equity_history)
        equity_path = Path(output_dir) / f"multi_asset_equity_{timestamp}.csv"
        equity_df.to_csv(equity_path, index=False)

        # Save trades
        trades_df = pd.DataFrame(self.trades)
        trades_path = Path(output_dir) / f"multi_asset_trades_{timestamp}.csv"
        trades_df.to_csv(trades_path, index=False)

        logger.info("Backtest results saved to %s/", output_dir)


class RiskAnalyzer:
    """
    Advanced risk analysis for portfolios
    """

    def __init__(self, returns_data: pd.DataFrame):
        self.returns_data = returns_data

    def calculate_drawdown_series(self) -> pd.DataFrame:
        """Calculate drawdown series for each asset"""
        cumulative = (1 + self.returns_data.fillna(0.0)).cumprod()
        rolling_max = cumulative.expanding().max()
        drawdown = (cumulative - rolling_max) / rolling_max.replace(0, np.nan)
        return drawdown.fillna(0.0)

    def plot_drawdowns(self, save_path: str | None = None):
        """Plot drawdown chart"""
        drawdown = self.calculate_drawdown_series()

        plt.figure(figsize=(14, 8))
        for col in drawdown.columns:
            plt.plot(drawdown.index, drawdown[col], label=col, alpha=0.7)

        plt.fill_between(drawdown.index, drawdown.min(axis=1), 0, alpha=0.3, color="red")
        plt.axhline(y=0, color="black", linestyle="-", linewidth=0.5)

        plt.title("Portfolio Drawdowns", fontsize=14, fontweight="bold")
        plt.xlabel("Date")
        plt.ylabel("Drawdown")
        plt.legend()
        plt.grid(True, alpha=0.3)

        if save_path:
            Path(save_path).parent.mkdir(parents=True, exist_ok=True)
            plt.savefig(save_path, dpi=300, bbox_inches="tight")

        plt.show()

    def calculate_rolling_metrics(
        self,
        window: int = 63,  # 3 months
        metric: str = "sharpe",
    ) -> pd.DataFrame:
        """Calculate rolling risk metrics"""
        if metric == "sharpe":
            rolling_returns = self.returns_data.rolling(window, min_periods=2).mean() * 252
            rolling_std = self.returns_data.rolling(window, min_periods=2).std() * np.sqrt(252)
            result = (rolling_returns / rolling_std.replace(0, np.nan)).fillna(0.0)
        elif metric == "volatility":
            result = self.returns_data.rolling(window, min_periods=2).std() * np.sqrt(252)
        elif metric == "var":
            result = self.returns_data.rolling(window).quantile(0.05)
        else:
            raise ValueError(f"Unknown metric: {metric}")

        return result

    def stress_test(self, scenarios: dict[str, float]) -> pd.DataFrame:
        """
        Run stress tests on portfolio

        Args:
            scenarios: Dict of scenario name -> market shock percentage

        Returns:
            DataFrame with stress test results
        """
        results = []

        for scenario_name, shock in scenarios.items():
            # Apply shock to all assets
            shocked_returns = self.returns_data.fillna(0.0) + shock

            # Calculate metrics under stress
            total_return = (1 + shocked_returns).prod() - 1
            volatility = shocked_returns.std() * np.sqrt(252)
            cum = (1 + shocked_returns).cumprod()
            max_dd = ((cum - cum.expanding().max()) / cum.expanding().max().replace(0, np.nan)).min()

            results.append(
                {
                    "scenario": scenario_name,
                    "shock": shock,
                    "total_return": float(total_return.mean()),
                    "volatility": float(volatility.mean()),
                    "max_drawdown": float(max_dd.mean()),
                }
            )

        return pd.DataFrame(results)


# Convenience functions
def create_portfolio_report(
    returns_df: pd.DataFrame,
    weights: np.ndarray | None = None,
    output_dir: str = "analytics/outputs",
) -> str:
    """
    Generate complete portfolio analysis report

    Args:
        returns_df: DataFrame of asset returns
        weights: Portfolio weights (optional, will optimize if not provided)
        output_dir: Output directory

    Returns:
        Path to report file
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    # Initialize analytics
    analytics = PortfolioAnalytics()
    analytics.load_returns_data(returns_df)

    # Optimize if no weights provided
    if weights is None:
        opt_result = analytics.optimize_portfolio(max_sharpe=True)
        weights = np.array(list(opt_result["weights"].values()))
        logger.info("Optimized portfolio — Sharpe: %.2f", opt_result["sharpe_ratio"])

    # Generate correlation matrix
    corr_path = Path(output_dir) / "correlation_matrix.png"
    analytics.calculate_correlation_matrix(save_path=str(corr_path))

    # Generate efficient frontier
    ef_path = Path(output_dir) / "efficient_frontier.png"
    analytics.generate_efficient_frontier(save_path=str(ef_path))

    # Calculate risk metrics
    metrics = analytics.calculate_risk_metrics(weights)

    # Generate report
    report_path = analytics.generate_report(weights, output_dir)

    # Risk analysis
    risk_analyzer = RiskAnalyzer(returns_df)
    dd_path = Path(output_dir) / "drawdown_analysis.png"
    risk_analyzer.plot_drawdowns(save_path=str(dd_path))

    logger.info("Portfolio report complete: %s", report_path)
    logger.info(
        "Key metrics — Sharpe: %.2f | Sortino: %.2f | MaxDD: %.2f%% | Calmar: %.2f",
        metrics["sharpe_ratio"],
        metrics["sortino_ratio"],
        metrics["max_drawdown"] * 100,
        metrics["calmar_ratio"],
    )

    return report_path


if __name__ == "__main__":
    logger.info("HOPEFX Portfolio Analytics Module")
    logger.info("Features:")
    logger.info("  - Multi-asset portfolio optimization")
    logger.info("  - Efficient frontier generation")
    logger.info("  - Correlation analysis")
    logger.info("  - Risk metrics (Sharpe, Sortino, Calmar, Max DD, VaR, CVaR)")
    logger.info("  - Multi-asset backtesting with rebalancing")
    logger.info("  - Stress testing")
    logger.info("  - Rolling performance metrics")
    logger.info("\nUsage:")
    logger.info("  from analytics.portfolio import PortfolioAnalytics, create_portfolio_report")
    logger.info("  report = create_portfolio_report(returns_df)")


class PortfolioOptimizer:
    """
    Test-friendly portfolio optimizer.
    Accepts (assets, returns_matrix) calling convention.
    """

    def __init__(self, risk_free_rate: float = 0.02):
        self.risk_free_rate = risk_free_rate
        self._analytics = PortfolioAnalytics(risk_free_rate=risk_free_rate)

    def optimize_portfolio(self, assets, returns, method: str = "max_sharpe") -> dict:
        """
        Optimize portfolio weights.

        Parameters
        ----------
        assets  : list of str
        returns : np.ndarray shape (T, N)
        method  : "max_sharpe" | "min_variance" | "equal_weight"
        """
        returns = np.asarray(returns)
        n = returns.shape[1] if returns.ndim == 2 else len(assets)

        if method == "equal_weight" or returns.shape[0] < 10:
            w = np.ones(n) / n
        else:
            # Maximise Sharpe via SLSQP (deterministic, no random search)
            mu = np.mean(returns, axis=0) * 252
            cov = np.cov(returns.T) * 252 if n > 1 else np.array([[np.var(returns) * 252]])
            rf_annual = self.risk_free_rate

            def neg_sharpe(weights: np.ndarray) -> float:
                port_ret = float(np.dot(np.nan_to_num(weights, nan=0.0), np.nan_to_num(mu, nan=0.0)))
                port_var = float(
                    np.nan_to_num(weights, nan=0.0) @ np.nan_to_num(cov, nan=0.0) @ np.nan_to_num(weights, nan=0.0)
                )
                port_vol = np.sqrt(max(port_var, 1e-12))
                return -(port_ret - rf_annual) / max(port_vol, 1e-9)

            constraints = [{"type": "eq", "fun": lambda ww: np.sum(ww) - 1.0}]
            bounds = [(0.0, 1.0)] * n
            w0 = np.full(n, 1.0 / n)
            from scipy.optimize import minimize as _minimize

            res = _minimize(  # type: ignore[call-overload]
                neg_sharpe,
                w0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
                options={"ftol": 1e-9, "maxiter": 1000},
            )
            if res.success:
                w = np.maximum(res.x, 0.0)
                w_sum = w.sum()
                w = w / w_sum if w_sum > 0 else w0
            else:
                w = w0

        w = np.nan_to_num(w, nan=1.0 / len(w))
        port_ret = float(np.mean(returns @ w) * 252)
        port_vol = float(np.std(returns @ w) * (252**0.5))
        sharpe = (port_ret - self.risk_free_rate) / (port_vol + 1e-9)

        return {
            "weights": {a: float(w[i]) for i, a in enumerate(assets)},
            "expected_return": port_ret,
            "risk": port_vol,
            "sharpe_ratio": sharpe,
            "method": method,
        }

    def efficient_frontier(self, assets, returns, num_portfolios: int = 50) -> list:
        """
        Return a list of dicts with 'risk' and 'return' for the true efficient frontier.

        Sweeps target returns from min to max and solves min-variance at each
        target via SLSQP — deterministic, no random sampling.
        """
        from scipy.optimize import minimize as _minimize

        returns = np.asarray(returns)
        n = returns.shape[1] if returns.ndim == 2 else len(assets)
        if returns.shape[0] < 5 or n < 2:
            # Insufficient data — return equal-weight single point
            w = np.full(n, 1.0 / n)
            port_ret = float(np.mean(returns @ w) * 252)
            port_vol = float(np.std(returns @ w) * (252**0.5))
            return [{"risk": port_vol, "return": port_ret, "weights": {a: float(w[i]) for i, a in enumerate(assets)}}]

        mu = np.mean(returns, axis=0) * 252
        cov = np.cov(returns.T) * 252
        mu_min, mu_max = float(mu.min()), float(mu.max())
        target_returns = np.linspace(mu_min, mu_max, num_portfolios)

        frontier = []
        w0 = np.full(n, 1.0 / n)
        for target_ret in target_returns:
            constraints = [
                {"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
                {"type": "eq", "fun": lambda w, tr=target_ret: float(np.dot(w, mu)) - tr},
            ]
            bounds = [(0.0, 1.0)] * n
            res = _minimize(  # type: ignore[call-overload]
                lambda w: float(w @ cov @ w),
                w0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
                options={"ftol": 1e-9, "maxiter": 500},
            )
            w = res.x if res.success else w0
            w = np.nan_to_num(np.maximum(w, 0.0), nan=0.0)
            s = w.sum()
            w = w / s if s > 0 else w0
            port_ret = float(np.mean(returns @ w) * 252)
            port_vol = float(np.std(returns @ w) * (252**0.5))
            frontier.append(
                {
                    "risk": port_vol,
                    "return": port_ret,
                    "weights": {a: float(w[i]) for i, a in enumerate(assets)},
                }
            )
        return frontier


# ── PortfolioAnalytics aliases expected by tests ──────────────────────────────


def _pa_calculate_correlation(self, returns):
    """Calculate correlation matrix from a returns dict or DataFrame."""
    if isinstance(returns, dict):
        df = pd.DataFrame(returns)
    elif isinstance(returns, pd.DataFrame):
        df = returns
    else:
        df = pd.DataFrame(returns)
    return df.corr()


def _pa_optimize(
    self,
    assets,
    expected_returns,
    cov_matrix,
    method="max_sharpe",
    risk_free_rate=0.02,
    **kwargs,
):
    """
    Optimize portfolio weights via SLSQP (deterministic, no random search).

    Supports max_sharpe (default), min_variance, and equal_weight methods.
    """
    from scipy.optimize import minimize as _minimize

    n = len(assets)
    mu = np.asarray(expected_returns, dtype=float)
    C = np.asarray(cov_matrix, dtype=float)
    w0 = np.full(n, 1.0 / n)
    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(0.0, 1.0)] * n

    if method == "equal_weight" or n < 2:
        w = w0
    elif method == "min_variance":
        res = _minimize(
            lambda w: float(w @ C @ w),
            w0,
            method="SLSQP",
            bounds=bounds,
            constraints=constraints,
            options={"ftol": 1e-10, "maxiter": 1000},
        )
        w = np.nan_to_num(np.maximum(res.x, 0.0), nan=0.0) if res.success else w0
        s = w.sum()
        w = w / s if s > 0 else w0
    else:  # max_sharpe

        def neg_sharpe(ww: np.ndarray) -> float:
            ww_safe = np.nan_to_num(ww, nan=0.0)
            port_ret = float(np.dot(ww_safe, np.nan_to_num(mu, nan=0.0)))
            port_var = float(ww_safe @ np.nan_to_num(C, nan=0.0) @ ww_safe)
            port_vol = np.sqrt(max(port_var, 1e-12))
            return -(port_ret - risk_free_rate) / max(port_vol, 1e-9)

        res = _minimize(
            neg_sharpe,
            w0,
            method="SLSQP",
            bounds=bounds,
            constraints=constraints,
            options={"ftol": 1e-10, "maxiter": 1000},
        )
        w = np.nan_to_num(np.maximum(res.x, 0.0), nan=0.0) if res.success else w0
        s = w.sum()
        w = w / s if s > 0 else w0

    ret = float(np.dot(w, mu))
    vol = float(np.sqrt(max(float(w @ C @ w), 0.0)))
    sharpe = (ret - risk_free_rate) / vol if vol > 0 else 0.0
    return {
        "sharpe": sharpe,
        "weights": {a: float(w[i]) for i, a in enumerate(assets)},
        "expected_return": ret,
        "risk": vol,
    }


def _pa_calculate_risk_contribution(self, weights, cov_matrix):
    """Return per-asset marginal risk contribution."""
    w = np.asarray(list(weights.values()) if isinstance(weights, dict) else weights)
    C = np.asarray(cov_matrix)
    port_var = float(w @ C @ w)
    marginal = C @ w
    contrib = w * marginal / port_var if port_var > 0 else np.zeros_like(w)
    assets = list(weights.keys()) if isinstance(weights, dict) else list(range(len(w)))
    return {a: float(contrib[i]) for i, a in enumerate(assets)}


PortfolioAnalytics.calculate_correlation = _pa_calculate_correlation  # type: ignore[attr-defined]
PortfolioAnalytics.optimize = _pa_optimize  # type: ignore[attr-defined]
PortfolioAnalytics.calculate_risk_contribution = _pa_calculate_risk_contribution  # type: ignore[attr-defined]
