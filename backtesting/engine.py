# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Backtesting Engine - Event-Driven Architecture
Production-grade backtesting with transaction cost modeling
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


import logging

logger = logging.getLogger(__name__)


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass
class TickData:
    """Represents a single tick/price update"""

    timestamp: datetime
    symbol: str
    bid: float
    ask: float
    volume: float = 0.0

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass
class BarData:
    """OHLCV bar data"""

    timestamp: datetime
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float

    @classmethod
    def from_ticks(cls, ticks: list[TickData], symbol: str, timestamp: datetime) -> "BarData":
        if not ticks:
            raise ValueError("Cannot create bar from empty ticks")
        prices = [t.mid for t in ticks]
        volumes = [t.volume for t in ticks]
        return cls(
            timestamp=timestamp,
            symbol=symbol,
            open=prices[0],
            high=max(prices),
            low=min(prices),
            close=prices[-1],
            volume=sum(volumes),
        )


@dataclass
class Order:
    """Represents a trading order"""

    order_id: str
    timestamp: datetime
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    price: float | None = None
    stop_price: float | None = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    filled_price: float | None = None
    commission: float = 0.0
    slippage: float = 0.0

    def __post_init__(self):
        if self.order_id is None:
            self.order_id = f"ORD_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S_%f')}"


@dataclass
class Position:
    """Tracks open position for a symbol"""

    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    entry_time: datetime
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0

    @property  # type: ignore[misc]
    def market_value(self, current_price: float) -> float:
        return self.quantity * current_price

    def update_unrealized_pnl(self, current_price: float) -> float:
        if self.side == OrderSide.BUY:
            self.unrealized_pnl = (current_price - self.entry_price) * self.quantity
        else:
            self.unrealized_pnl = (self.entry_price - current_price) * self.quantity
        return self.unrealized_pnl


@dataclass
class Trade:
    """Completed trade record"""

    trade_id: str
    entry_order: Order
    exit_order: Order
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    exit_price: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    commission: float
    slippage: float
    duration: timedelta = field(init=False)

    def __post_init__(self):
        self.duration = self.exit_time - self.entry_time


@dataclass
class PerformanceMetrics:
    """Comprehensive backtest performance metrics"""

    # Returns
    total_return: float
    annualized_return: float
    volatility: float

    # Risk-adjusted
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float

    # Drawdowns
    max_drawdown: float
    max_drawdown_duration: int
    avg_drawdown: float

    # Trade stats
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    avg_trade_return: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    expectancy: float

    # Time
    start_date: datetime
    end_date: datetime
    trading_days: int

    # Equity curve data
    equity_curve: pd.DataFrame = field(default_factory=pd.DataFrame)
    drawdown_series: pd.Series = field(default_factory=pd.Series)
    returns_series: pd.Series = field(default_factory=pd.Series)

    def to_dict(self) -> dict:
        return {
            "total_return": self.total_return,
            "annualized_return": self.annualized_return,
            "volatility": self.volatility,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "calmar_ratio": self.calmar_ratio,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_duration": self.max_drawdown_duration,
            "avg_drawdown": self.avg_drawdown,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": self.win_rate,
            "avg_trade_return": self.avg_trade_return,
            "avg_win": self.avg_win,
            "avg_loss": self.avg_loss,
            "profit_factor": self.profit_factor,
            "expectancy": self.expectancy,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "trading_days": self.trading_days,
        }

    def save(self, filepath: str):
        """Save metrics to JSON"""
        with Path(filepath).open("w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)


# ── Instrument conventions ────────────────────────────────────────────────────
# Gold is quoted to 2 decimals and trades in 100 oz contracts; FX is quoted to
# 4 decimals in 100,000-unit lots. Applying the FX convention to gold — as this
# module did unconditionally — understates slippage by 1000x and commission by
# the same factor. See docs/HARDENING_BACKLOG.md S3-03/S3-04 and the matching
# (correct) logic in backtesting/engine_config.py:433,474.
_GOLD_PIP = 0.10
_FX_PIP = 0.0001
_GOLD_CONTRACT_UNITS = 100.0  # 1 lot of XAUUSD = 100 troy ounces
_FX_CONTRACT_UNITS = 100_000.0  # 1 standard FX lot

# Default costs for XAUUSD. A backtest with no declared costs previously ran
# frictionless; these are deliberately conservative retail-broker figures so the
# default is pessimistic rather than free. Override explicitly per venue.
_DEFAULT_SPREAD_PIPS = 3.0  # ≈ $0.30 on gold
_DEFAULT_SLIPPAGE_PIPS = 1.0  # ≈ $0.10 on gold


def _is_gold(symbol: str) -> bool:
    """True when *symbol* is a gold instrument (XAU/USD, XAUUSD, GOLD…)."""
    s = (symbol or "").upper().replace("/", "").replace("_", "")
    return s.startswith("XAU") or s.startswith("GOLD")


def pip_size(symbol: str) -> float:
    """Return the pip size for *symbol* — $0.10 for gold, 0.0001 for FX."""
    return _GOLD_PIP if _is_gold(symbol) else _FX_PIP


def contract_units(symbol: str) -> float:
    """Return the units in one lot — 100 oz for gold, 100,000 for FX."""
    return _GOLD_CONTRACT_UNITS if _is_gold(symbol) else _FX_CONTRACT_UNITS


class TransactionCostModel:
    """Models trading costs: commission, spread, slippage.

    Pip size and contract size are resolved **per symbol** rather than assumed
    to be FX. Defaults are non-zero: a backtest that charges nothing makes any
    strategy whose edge is smaller than the spread look profitable, which is
    the single largest source of optimism in a reported equity curve.
    """

    def __init__(
        self,
        commission_per_lot: float = 0.0,
        commission_rate: float = 0.0,
        spread_pips: float = _DEFAULT_SPREAD_PIPS,
        slippage_model: str = "fixed",
        slippage_pips: float = _DEFAULT_SLIPPAGE_PIPS,
        slippage_std: float = 0.0,
        seed: int = 42,
    ):
        self.commission_per_lot = commission_per_lot
        self.commission_rate = commission_rate
        self.spread_pips = spread_pips
        self.slippage_model = slippage_model
        self.slippage_pips = slippage_pips
        self.slippage_std = slippage_std
        # Seeded RNG ensures reproducible backtest results across runs.
        # Pass a different seed per strategy/run to get independent samples
        # while still being reproducible.
        self._rng = np.random.default_rng(seed)

    def calculate_costs(self, order: Order, tick: TickData, quantity: float) -> tuple[float, float, float]:
        """Returns (fill_price, commission, slippage).

        Slippage is always applied *against* the order — a buy fills above the
        ask, a sell below the bid — so it can never flatter a result.
        """
        pip = pip_size(order.symbol)

        # Base price with spread
        base_price = tick.ask if order.side == OrderSide.BUY else tick.bid

        # Add slippage (pips → price, using this instrument's pip)
        if self.slippage_model == "fixed":
            slippage = self.slippage_pips * pip
        elif self.slippage_model == "gaussian":
            slippage = self._rng.normal(self.slippage_pips * pip, self.slippage_std * pip)
            # A negative draw would mean price improvement; never model a cost
            # as a benefit — clamp at zero.
            slippage = max(0.0, float(slippage))
        else:
            slippage = 0.0

        fill_price = base_price + slippage if order.side == OrderSide.BUY else base_price - slippage

        # Commission — per-lot uses this instrument's contract size (gold is
        # 100 oz, not the 100,000-unit FX standard lot).
        if self.commission_per_lot > 0:
            commission = self.commission_per_lot * (quantity / contract_units(order.symbol))
        elif self.commission_rate > 0:
            commission = fill_price * quantity * self.commission_rate
        else:
            commission = 0.0

        return fill_price, commission, slippage


class BacktestEngine:
    """
    Event-driven backtesting engine
    Processes ticks/bars sequentially, executes orders, tracks performance
    """

    # Bars per day for common timeframes — used to scale the annual swap rate
    _BARS_PER_DAY: dict[str, float] = {
        "tick": 86400.0,
        "1m": 1440.0,
        "5m": 288.0,
        "15m": 96.0,
        "1h": 24.0,
        "4h": 6.0,
        "1d": 1.0,
    }

    def __init__(
        self,
        initial_capital: float = 10000.0,
        transaction_costs: TransactionCostModel | None = None,
        data_frequency: str = "tick",  # tick, 1m, 5m, 1h, 1d
        enable_fractional: bool = False,
        leverage: float = 1.0,
        overnight_rate_annual: float = 0.004,  # ~0.4% p.a. XAUUSD long swap
        seed: int = 42,
    ):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        # When no TransactionCostModel is supplied, create one with the same
        # seed so the engine is reproducible end-to-end.
        self.transaction_costs = transaction_costs or TransactionCostModel(seed=seed)
        self.data_frequency = data_frequency
        self.enable_fractional = enable_fractional
        self.leverage = leverage
        self.overnight_rate_annual = overnight_rate_annual
        self.total_overnight_cost: float = 0.0

        # Per-bar financing rate
        bars_per_day = self._BARS_PER_DAY.get(data_frequency, 24.0)
        self._overnight_rate_per_bar = overnight_rate_annual / 365.0 / bars_per_day

        # State
        self.positions: dict[str, Position] = {}
        self.pending_orders: list[Order] = []
        self.closed_trades: list[Trade] = []
        self.equity_history: list[dict] = []
        self.current_time: datetime | None = None

        # Performance tracking
        self.peak_equity = initial_capital
        self.current_drawdown = 0.0
        self.max_drawdown = 0.0
        self.drawdown_start: datetime | None = None
        self.max_drawdown_duration = 0

        # Strategy
        self.strategy: Callable | None = None
        self.symbols: list[str] = []

        # Data
        self.data_handler: Any | None = None
        # A constructible feature guard is not proof it has been consulted.
        self.feature_guard: Any | None = None
        self.lookahead_protection = "not_run"

    def set_strategy(self, strategy: Callable, symbols: list[str]):
        """Set a strategy returning an eager list or tuple of signals, or None.

        Lazy iterables are refused: strategy evaluation must finish under the
        look-ahead guard before any signal is executed.
        """
        self.strategy = strategy
        self.symbols = symbols

    def set_data_handler(self, data_handler: Any):
        """Set data source (CSV, database, API)"""
        self.data_handler = data_handler

    def run(self, start_date: datetime, end_date: datetime) -> PerformanceMetrics:
        """
        Run backtest over date range.

        The strategy is wrapped in the negative-shift guard. This is not a
        complete future-data boundary; feature timestamp validation is
        available to strategies but is not automatically invoked here.
        """
        self.lookahead_protection = "not_run"
        self.feature_guard = None
        if self.strategy is None:
            raise ValueError("Strategy not set. Call set_strategy() first.")
        if self.data_handler is None:
            raise ValueError("Data handler not set. Call set_data_handler() first.")

        # Fail before consuming data or resetting state if the guard is absent.
        # Running with nullcontext made an unprotected run look protected.
        try:
            from risk.lookahead_guard import LookAheadBiasError, ShiftGuardObservation, no_lookahead_context
        except ImportError as exc:
            raise RuntimeError("Backtest refused: look-ahead guard unavailable") from exc
        if not callable(no_lookahead_context):
            raise RuntimeError("Backtest refused: look-ahead guard unavailable")

        logger.info(f"Starting backtest from {start_date} to {end_date}")
        logger.info(f"Initial capital: ${self.initial_capital:,.2f}")

        # Reset state
        self.capital = self.initial_capital
        self.positions = {}
        self.pending_orders = []
        self.closed_trades = []
        self.equity_history = []
        self.peak_equity = self.initial_capital
        self.max_drawdown = 0.0
        self.max_drawdown_duration = 0

        # Look-ahead protection for this run.
        #
        # This engine's live defence is the `no_lookahead_context` wrapping the
        # strategy call below, which blocks shift(-N) inside feature
        # computation. The FeatureTimestampGuard was constructed here into a
        # local that nothing read — a control that existed and never ran.
        #
        # It is kept and made reachable rather than deleted: a strategy or
        # feature builder that wants per-feature timestamp validation can now
        # call `engine.feature_guard.validate(...)`. Its presence is not proof
        # that a strategy consulted it, so do not report it as active protection.
        try:
            from risk.lookahead_guard import FeatureTimestampGuard

            self.feature_guard = FeatureTimestampGuard(strict=True)
        except ImportError as _fg_exc:
            logger.warning(
                "FeatureTimestampGuard unavailable (%s) — this run is protected by no_lookahead_context only",
                _fg_exc,
            )

        # Get data iterator
        data_iterator = self.data_handler.get_data(start_date, end_date, self.symbols)

        # Event loop
        for timestamp, symbol, tick in data_iterator:
            self.current_time = timestamp

            # Process pending orders
            self._process_orders(tick)

            # Update positions
            self._update_positions(tick)

            # Record equity
            self._record_equity(timestamp)

            # Report the guard only after its context actually enters.
            with no_lookahead_context(f"backtest:{symbol}") as guard_observation:
                if not isinstance(guard_observation, ShiftGuardObservation):
                    raise RuntimeError("Backtest refused: look-ahead guard did not report its status")
                self.lookahead_protection = "no_lookahead_context"
                signals = self.strategy(
                    timestamp=timestamp,
                    symbol=symbol,
                    tick=tick,
                    positions=self.positions,
                    capital=self.capital,
                    history=self.equity_history,
                )
                # Do not accept generators or custom lazy iterables: their
                # strategy code would otherwise run after this guard exits,
                # potentially after earlier yielded signals were executed.
                if signals is None:
                    signals = ()
                elif type(signals) not in (list, tuple):
                    raise TypeError("Backtest strategy must return a list, tuple, or None; lazy signals are refused")
                else:
                    signals = tuple(signals)

            # A nested model/feature handler may catch RuntimeError and return a
            # neutral result. It must not turn a guard violation into valid metrics.
            if guard_observation.violation is not None:
                raise LookAheadBiasError(
                    f"Backtest refused after caught guard violation: {guard_observation.violation}"
                )

            # Execute signals
            if signals:
                for signal in signals:
                    self._execute_signal(signal, tick)

        # Close all positions at end
        self._close_all_positions()

        # Calculate metrics
        metrics = self._calculate_metrics(start_date, end_date)

        logger.info(f"Backtest complete. Final equity: ${self.capital:,.2f}")
        logger.info(f"Total return: {metrics.total_return:.2%}")
        logger.info(f"Max drawdown: {metrics.max_drawdown:.2%}")
        logger.info(f"Sharpe ratio: {metrics.sharpe_ratio:.2f}")

        return metrics

    def _process_orders(self, tick: TickData):
        """Process pending orders against current tick"""
        filled_orders = []

        for order in self.pending_orders:
            if order.symbol != tick.symbol:
                continue

            fill_price = None

            # Check fill conditions
            if order.order_type == OrderType.MARKET:
                fill_price = tick.ask if order.side == OrderSide.BUY else tick.bid

            elif order.order_type == OrderType.LIMIT:
                if (order.side == OrderSide.BUY and tick.ask <= order.price) or (  # type: ignore[operator]
                    order.side == OrderSide.SELL and tick.bid >= order.price  # type: ignore[operator]
                ):
                    fill_price = order.price

            elif order.order_type == OrderType.STOP:
                if order.side == OrderSide.BUY and tick.ask >= order.stop_price:  # type: ignore[operator]
                    fill_price = tick.ask
                elif order.side == OrderSide.SELL and tick.bid <= order.stop_price:  # type: ignore[operator]
                    fill_price = tick.bid

            if fill_price:
                # Apply transaction costs
                fill_price, commission, slippage = self.transaction_costs.calculate_costs(order, tick, order.quantity)

                order.filled_price = fill_price
                order.filled_quantity = order.quantity
                order.commission = commission
                order.slippage = slippage
                order.status = OrderStatus.FILLED

                self._update_position_from_fill(order)
                filled_orders.append(order)

        # Remove filled orders
        for order in filled_orders:
            self.pending_orders.remove(order)

    def _update_positions(self, tick: TickData):
        """Update unrealized PnL for open positions and apply overnight financing."""
        if tick.symbol in self.positions:
            position = self.positions[tick.symbol]
            position.update_unrealized_pnl(tick.mid)

            # Overnight financing (swap): charged every bar on open notional.
            # notional = price × quantity; long positions pay, short positions
            # receive (simplified: both pay the same rate here).
            if self._overnight_rate_per_bar > 0:
                notional = abs(tick.mid * position.quantity)
                cost = notional * self._overnight_rate_per_bar
                self.capital -= cost
                self.total_overnight_cost += cost

    def _record_equity(self, timestamp: datetime):
        """Record current equity state"""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        total_equity = self.capital + unrealized

        # Update drawdown
        if total_equity > self.peak_equity:
            self.peak_equity = total_equity
            self.drawdown_start = None
        else:
            drawdown = (self.peak_equity - total_equity) / self.peak_equity
            self.max_drawdown = max(self.max_drawdown, drawdown)

            if self.drawdown_start is None:
                self.drawdown_start = timestamp
            else:
                duration = (timestamp - self.drawdown_start).days
                self.max_drawdown_duration = max(self.max_drawdown_duration, duration)

        self.equity_history.append(
            {
                "timestamp": timestamp,
                "capital": self.capital,
                "unrealized_pnl": unrealized,
                "total_equity": total_equity,
                "drawdown": (self.peak_equity - total_equity) / self.peak_equity if self.peak_equity > 0 else 0,
                "positions": len(self.positions),
            }
        )

    def _execute_signal(self, signal: dict, tick: TickData):
        """Convert strategy signal to order"""
        side = OrderSide.BUY if signal["action"] == "buy" else OrderSide.SELL
        quantity = signal.get("quantity", 0.0)

        if quantity <= 0:
            return

        # Check for position close
        if tick.symbol in self.positions:
            current_pos = self.positions[tick.symbol]
            if current_pos.side != side:
                # Close existing position
                close_order = Order(
                    order_id=None,  # type: ignore[arg-type]
                    timestamp=self.current_time,  # type: ignore[arg-type]
                    symbol=tick.symbol,
                    side=OrderSide.SELL if current_pos.side == OrderSide.BUY else OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    quantity=current_pos.quantity,
                )
                self.pending_orders.append(close_order)

        # Open new position
        order = Order(
            order_id=None,  # type: ignore[arg-type]
            timestamp=self.current_time,  # type: ignore[arg-type]
            symbol=tick.symbol,
            side=side,
            order_type=signal.get("order_type", OrderType.MARKET),
            quantity=quantity,
            price=signal.get("price"),
            stop_price=signal.get("stop_price"),
        )

        self.pending_orders.append(order)

    def _update_position_from_fill(self, order: Order):
        """Update or create position from filled order"""
        symbol = order.symbol

        if symbol in self.positions:
            position = self.positions[symbol]

            if position.side == order.side:
                # Adding to position
                total_qty = position.quantity + order.filled_quantity
                position.entry_price = (
                    position.entry_price * position.quantity + order.filled_price * order.filled_quantity  # type: ignore[operator]
                ) / total_qty
                position.quantity = total_qty
            # Reducing/closing position
            elif order.filled_quantity >= position.quantity:
                # Close position
                pnl = position.realized_pnl + (order.filled_price - position.entry_price) * position.quantity  # type: ignore[operator]
                if position.side == OrderSide.SELL:
                    pnl = -pnl

                trade = Trade(
                    trade_id=f"TRADE_{len(self.closed_trades)}",
                    entry_order=order,  # Simplified - should track original entry
                    exit_order=order,
                    symbol=symbol,
                    side=position.side,
                    quantity=position.quantity,
                    entry_price=position.entry_price,
                    exit_price=order.filled_price,  # type: ignore[arg-type]
                    entry_time=position.entry_time,
                    exit_time=self.current_time,  # type: ignore[arg-type]
                    pnl=pnl,
                    commission=order.commission,
                    slippage=order.slippage,
                )

                self.closed_trades.append(trade)
                self.capital += pnl - order.commission
                del self.positions[symbol]
            else:
                # Partial close
                position.quantity -= order.filled_quantity
                self.capital -= order.commission
        else:
            # New position
            self.positions[symbol] = Position(
                symbol=symbol,
                side=order.side,
                quantity=order.filled_quantity,
                entry_price=order.filled_price,  # type: ignore[arg-type]
                entry_time=self.current_time,  # type: ignore[arg-type]
            )
            self.capital -= order.commission

    def _close_all_positions(self):
        """Close all open positions at end of backtest"""
        for symbol, position in list(self.positions.items()):
            # Create closing order at last known price
            close_order = Order(
                order_id=f"CLOSE_{symbol}",
                timestamp=self.current_time,
                symbol=symbol,
                side=OrderSide.SELL if position.side == OrderSide.BUY else OrderSide.BUY,
                order_type=OrderType.MARKET,
                quantity=position.quantity,
                filled_quantity=position.quantity,
                filled_price=position.entry_price,  # Simplified - should use last tick
                status=OrderStatus.FILLED,
            )

            pnl = (close_order.filled_price - position.entry_price) * position.quantity
            if position.side == OrderSide.SELL:
                pnl = -pnl

            trade = Trade(
                trade_id=f"TRADE_{len(self.closed_trades)}",
                entry_order=close_order,
                exit_order=close_order,
                symbol=symbol,
                side=position.side,
                quantity=position.quantity,
                entry_price=position.entry_price,
                exit_price=close_order.filled_price,
                entry_time=position.entry_time,
                exit_time=self.current_time,
                pnl=pnl,
                commission=0.0,
                slippage=0.0,
            )

            self.closed_trades.append(trade)
            self.capital += pnl

        self.positions = {}

    def _calculate_metrics(self, start_date: datetime, end_date: datetime) -> PerformanceMetrics:
        """Calculate comprehensive performance metrics"""

        # Convert equity history to DataFrame
        equity_df = pd.DataFrame(self.equity_history)
        if len(equity_df) == 0:
            raise ValueError("No equity history recorded")

        equity_df.set_index("timestamp", inplace=True)

        # Calculate returns
        total_return = (self.capital - self.initial_capital) / self.initial_capital

        # Annualized metrics
        days = (end_date - start_date).days
        years = days / 365.25
        annualized_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0

        # Daily returns for volatility
        equity_df["daily_return"] = equity_df["total_equity"].pct_change().fillna(0.0)
        volatility = float(np.nan_to_num(equity_df["daily_return"].std(), nan=0.0)) * np.sqrt(252)  # Annualized

        # Risk-adjusted metrics
        risk_free_rate = 0.02  # Assume 2%
        excess_return = annualized_return - risk_free_rate
        sharpe_ratio = excess_return / volatility if volatility > 0 else 0

        # Sortino: RMS shortfall below zero over ALL bars, annualised. This was
        # `equity_df["daily_return"][... < 0].std()` — the dispersion among the
        # losing days about the mean losing day, over the losing days only, and
        # via pandas' ddof=1 rather than the ddof=0 the Sharpe above it uses.
        # F120 named that defect and fixed it in engine_config.py; this engine
        # kept a copy, so a run of identical daily losses gave a zero
        # denominator and a Sortino of 0 for a steadily-losing strategy.
        from analytics.ratios import downside_deviation

        downside_dev = downside_deviation(equity_df["daily_return"].to_numpy()) * np.sqrt(252)
        sortino_ratio = excess_return / downside_dev if downside_dev > 0 else 0

        # Calmar (return / max drawdown)
        calmar_ratio = annualized_return / self.max_drawdown if self.max_drawdown > 0 else 0

        # Trade statistics
        total_trades = len(self.closed_trades)
        if total_trades > 0:
            winning_trades = sum(1 for t in self.closed_trades if t.pnl > 0)
            losing_trades = total_trades - winning_trades
            win_rate = winning_trades / total_trades

            avg_trade_return = sum(t.pnl for t in self.closed_trades) / total_trades

            wins = [t.pnl for t in self.closed_trades if t.pnl > 0]
            losses = [t.pnl for t in self.closed_trades if t.pnl <= 0]

            avg_win = sum(wins) / len(wins) if wins else 0
            avg_loss = sum(losses) / len(losses) if losses else 0

            gross_profit = sum(wins)
            gross_loss = abs(sum(losses))
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

            expectancy = (win_rate * avg_win) - ((1 - win_rate) * abs(avg_loss))
        else:
            winning_trades = losing_trades = 0
            win_rate = avg_trade_return = avg_win = avg_loss = profit_factor = expectancy = 0

        # Drawdown calculations
        equity_curve = equity_df["total_equity"]
        rolling_max = equity_curve.expanding().max()
        drawdown_series = (equity_curve - rolling_max) / rolling_max
        neg_dd = drawdown_series[drawdown_series < 0]
        avg_drawdown = float(np.nan_to_num(neg_dd.mean(), nan=0.0)) if len(neg_dd) > 0 else 0

        return PerformanceMetrics(
            total_return=total_return,
            annualized_return=annualized_return,
            volatility=volatility,
            sharpe_ratio=sharpe_ratio,
            sortino_ratio=sortino_ratio,
            calmar_ratio=calmar_ratio,
            max_drawdown=self.max_drawdown,
            max_drawdown_duration=self.max_drawdown_duration,
            avg_drawdown=avg_drawdown,
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            win_rate=win_rate,
            avg_trade_return=avg_trade_return,
            avg_win=avg_win,
            avg_loss=avg_loss,
            profit_factor=profit_factor,
            expectancy=expectancy,
            start_date=start_date,
            end_date=end_date,
            trading_days=days,
            equity_curve=equity_df,
            drawdown_series=drawdown_series,
            returns_series=equity_df["daily_return"],
        )

    def save_results(self, filepath_prefix: str):
        """Save backtest results to disk"""
        Path(filepath_prefix).parent.mkdir(parents=True, exist_ok=True)

        # Save equity history
        equity_df = pd.DataFrame(self.equity_history)
        equity_df.to_csv(f"{filepath_prefix}_equity.csv", index=False)

        # Save trades
        trades_data = []
        for trade in self.closed_trades:
            trades_data.append(
                {
                    "trade_id": trade.trade_id,
                    "symbol": trade.symbol,
                    "side": trade.side.value,
                    "quantity": trade.quantity,
                    "entry_price": trade.entry_price,
                    "exit_price": trade.exit_price,
                    "entry_time": trade.entry_time.isoformat(),
                    "exit_time": trade.exit_time.isoformat(),
                    "pnl": trade.pnl,
                    "commission": trade.commission,
                    "slippage": trade.slippage,
                    "duration_seconds": trade.duration.total_seconds(),
                }
            )

        trades_df = pd.DataFrame(trades_data)
        trades_df.to_csv(f"{filepath_prefix}_trades.csv", index=False)

        # Save state
        state = {
            "initial_capital": self.initial_capital,
            "final_capital": self.capital,
            "total_trades": len(self.closed_trades),
            "symbols": self.symbols,
            "data_frequency": self.data_frequency,
        }

        with Path(f"{filepath_prefix}_state.json").open("w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

        logger.info(f"Results saved to {filepath_prefix}*")


# Simple data handler for CSV files
class CSVDataHandler:
    """Loads and iterates tick/bar data from CSV"""

    def __init__(self, filepath: str, date_format: str = "%Y-%m-%d %H:%M:%S"):
        self.filepath = filepath
        self.date_format = date_format
        self.data: pd.DataFrame | None = None

    def load(self):
        """Load CSV data"""
        self.data = pd.read_csv(self.filepath)
        self.data["timestamp"] = pd.to_datetime(self.data["timestamp"], format=self.date_format)
        self.data.sort_values("timestamp", inplace=True)
        logger.info(f"Loaded {len(self.data)} rows from {self.filepath}")

    def get_data(self, start_date: datetime, end_date: datetime, _symbols: list[str]):
        """Generator yielding (timestamp, symbol, tick)"""
        if self.data is None:
            self.load()

        mask = (self.data["timestamp"] >= start_date) & (self.data["timestamp"] <= end_date)  # type: ignore[index]
        filtered = self.data[mask]  # type: ignore[index]

        for _, row in filtered.iterrows():
            tick = TickData(
                timestamp=row["timestamp"],
                symbol=row["symbol"],
                bid=row["bid"],
                ask=row["ask"],
                volume=row.get("volume", 0.0),
            )
            yield row["timestamp"], row["symbol"], tick


class DataFrameDataHandler:
    """Adapts a pre-loaded OHLCV DataFrame for use with BacktestEngine.

    The DataFrame must have a DatetimeIndex and columns:
    open, high, low, close, volume.  Each bar is converted to a synthetic
    ``TickData`` whose **mid** is the bar close, with a half-spread applied to
    each side.

    This previously emitted ``bid = ask = close``, giving every synthetic tick a
    spread of exactly zero. Combined with the (then) all-zero cost defaults,
    every backtest filled at the bar close for free — see
    docs/HARDENING_BACKLOG.md S3-01. ``spread_pips=0`` still reproduces the old
    behaviour for callers that model the spread elsewhere, but it now has to be
    asked for.
    """

    def __init__(
        self,
        df: "pd.DataFrame",
        symbol: str,
        spread_pips: float = _DEFAULT_SPREAD_PIPS,
    ) -> None:
        self._df = df
        self._symbol = symbol
        self._half_spread = (spread_pips * pip_size(symbol)) / 2.0

    def get_data(
        self,
        start_date: "datetime",
        end_date: "datetime",
        _symbols: "list[str]",  # symbol is fixed at construction time
    ):
        """Yield (timestamp, symbol, TickData) for each bar in the date range."""
        mask = (self._df.index >= start_date) & (self._df.index <= end_date)
        for ts, row in self._df[mask].iterrows():
            close = float(row["close"])
            tick = TickData(
                timestamp=ts,  # type: ignore[arg-type]
                symbol=self._symbol,
                bid=close - self._half_spread,
                ask=close + self._half_spread,
                volume=float(row.get("volume", 0.0)),
            )
            yield ts, self._symbol, tick


if __name__ == "__main__":
    # Example usage
    logger.info("HOPEFX Backtesting Engine")
    logger.info("Import this module and create your strategy")
