# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A labelled rule-based TEST SIGNAL that drives the paper broker end to end.

THIS IS A PLUMBING CHECK, NOT A STRATEGY.
-----------------------------------------
The ML model cannot serve paper trading at the moment: the feature check refuses
the previous model and the newer candidate stays in staging, unpromoted (owner
decision 2026-12-13). This module lets paper trading run its whole lifecycle on
a simple moving-average cross so the plumbing can be checked from start to end:

    bar in -> paper price update -> SMA-cross signal -> risk checks
    (RiskManager.assess_risk + calculate_position_size) -> paper market order
    -> fill -> position -> marks move unrealised P&L -> opposite cross closes
    -> balance/equity/history update

Nothing it produces is evidence of an edge. Every decision it records carries
:data:`TEST_SIGNAL_LABEL`, every order it places carries the model version
:data:`TEST_SIGNAL_SOURCE`, and no performance figure from it may be presented
as a result. The moving-average cross had no edge in the repository's own
pre-registered trend studies.

It lives in ``core`` (like ``core/strategy_dry_run.py``) because it composes a
strategy with the paper broker and the risk manager, and ``execution`` may not
import ``strategies`` (``package_register.toml``).

It reuses what already exists rather than adding a second execution path:
``strategies.ma_crossover.MovingAverageCrossover`` makes the signal,
``risk.manager.RiskManager`` approves and sizes it exactly as the signal
engine's auto-trade path does (``core/signal_engine.py::_assess_risk_and_size``),
and ``brokers.paper_trading.PaperTradingBroker`` fills it. It needs no external
broker and no credentials.

Paper only, refused otherwise
-----------------------------
:class:`PaperTestSignalRunner` refuses to start unless all of these hold:

* ``PAPER_TEST_SIGNAL_ENABLED=true`` (off by default);
* the broker is a ``PaperTradingBroker`` (any other adapter is refused, even
  one that calls itself paper);
* no live switch is set: ``TRADING_MODE=live``, ``LIVE_TRADING_ENABLED`` or
  ``FEATURE_LIVE_TRADING`` truthy each refuse.

It never touches the live order route, the authority ladder or the model
registry, and it promotes nothing.
"""

from __future__ import annotations

import logging
import math
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

UTC = timezone.utc

#: Carried on every decision this module records. Read it as the whole truth
#: about what this signal is.
TEST_SIGNAL_LABEL = (
    "TEST SIGNAL: paper plumbing check only. A moving-average cross with no "
    "measured edge; no result from it is evidence of performance."
)

#: The model version stamped on every paper order this module places, so the
#: paper book, the outcome feed and any analytics can tell these fills apart
#: from a real model's.
TEST_SIGNAL_SOURCE = "paper-test-signal:sma-cross"

#: The switch. Off unless set to true.
ENABLE_ENV = "PAPER_TEST_SIGNAL_ENABLED"

_TRUE = ("1", "true", "yes", "on")


class PaperTestSignalRefused(RuntimeError):
    """The test signal may not run here (not paper, not enabled, or live is on)."""


def live_trading_requested(env: Mapping[str, str] | None = None) -> str | None:
    """Return why the environment asks for live trading, or ``None``.

    Read fail-closed in the same names the FIX adapter treats as live
    (``execution/fix_adapter.py``): any one of them refuses the test signal.
    """
    env = os.environ if env is None else env
    if str(env.get("TRADING_MODE", "")).strip().lower() == "live":
        return "TRADING_MODE=live"
    for name in ("LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"):
        if str(env.get(name, "")).strip().lower() in _TRUE:
            return f"{name} is set"
    return None


def check_paper_only(broker: Any, env: Mapping[str, str] | None = None) -> None:
    """Raise :class:`PaperTestSignalRefused` unless the test signal may run."""
    env = os.environ if env is None else env
    if str(env.get(ENABLE_ENV, "")).strip().lower() not in _TRUE:
        raise PaperTestSignalRefused(f"{ENABLE_ENV} is not true; the paper test signal is off")
    reason = live_trading_requested(env)
    if reason is not None:
        raise PaperTestSignalRefused(f"live trading is requested ({reason}); the test signal is paper only")
    from brokers.paper_trading import PaperTradingBroker

    if not isinstance(broker, PaperTradingBroker):
        raise PaperTestSignalRefused(
            f"broker {type(broker).__name__} is not the paper broker; the test signal is paper only"
        )


@dataclass(frozen=True)
class Bar:
    """One closed price bar. The only market data the runner takes in."""

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float

    def problem(self) -> str | None:
        """What is wrong with this bar, or ``None`` when it can be used."""
        if not isinstance(self.timestamp, datetime) or self.timestamp.tzinfo is None:
            return "timestamp is not timezone-aware"
        prices = (self.open, self.high, self.low, self.close)
        if any(isinstance(p, bool) or not isinstance(p, (int, float)) for p in prices):
            return "price is not a number"
        if not all(math.isfinite(p) and p > 0 for p in prices):
            return "price is not finite and positive"
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close) or self.high < self.low:
            return "high/low do not contain open/close"
        return None


@dataclass
class Decision:
    """What the runner did with one bar. Every record carries the label."""

    bar_time: str
    symbol: str
    action: str  # none | hold | opened | closed | reversed | refused
    reason: str
    direction: str | None = None
    quantity: float | None = None
    fill_price: float | None = None
    order_id: str | None = None
    closed_trade_ids: list[str] = field(default_factory=list)
    label: str = TEST_SIGNAL_LABEL
    source: str = TEST_SIGNAL_SOURCE

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _side_of(position: Any) -> str:
    """``BUY`` or ``SELL`` for a broker position, through the one side vocabulary."""
    from core.side import normalise_side

    raw = getattr(position, "side", None)
    return normalise_side(getattr(raw, "value", raw))


class PaperTestSignalRunner:
    """Run the SMA-cross test signal through risk checks into the paper broker.

    One position at a time per symbol. A cross in the direction already held
    is a hold; an opposite cross closes the open position in full and then
    opens the new direction if risk approves it.
    """

    def __init__(
        self,
        broker: Any,
        risk_manager: Any,
        symbol: str,
        *,
        timeframe: str = "1d",
        fast_period: int = 10,
        slow_period: int = 30,
        max_quantity: float = 1.0,
        stop_loss_frac: float = 0.015,
        take_profit_frac: float = 0.030,
        env: Mapping[str, str] | None = None,
    ) -> None:
        check_paper_only(broker, env)
        if risk_manager is None:
            raise PaperTestSignalRefused("no risk manager; the test signal never trades without risk checks")
        if not (0 < fast_period < slow_period):
            raise ValueError("fast_period must be positive and below slow_period")
        for name, value in (
            ("max_quantity", max_quantity),
            ("stop_loss_frac", stop_loss_frac),
            ("take_profit_frac", take_profit_frac),
        ):
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{name} must be finite and positive")

        from strategies.base import StrategyConfig
        from strategies.ma_crossover import MovingAverageCrossover

        self.broker = broker
        self.risk_manager = risk_manager
        self.symbol = symbol.upper()
        self.max_quantity = float(max_quantity)
        self.stop_loss_frac = float(stop_loss_frac)
        self.take_profit_frac = float(take_profit_frac)
        # min_confidence=0: the strategy's "confidence" is only the MA gap, and
        # filtering a test signal on it would pretend it measures something.
        self.strategy = MovingAverageCrossover(
            StrategyConfig(
                name="paper-test-signal-sma-cross",
                symbol=self.symbol,
                timeframe=timeframe,
                parameters={"fast_period": fast_period, "slow_period": slow_period, "min_confidence": 0.0},
            )
        )
        self.decisions: list[Decision] = []
        logger.warning("%s symbol=%s fast=%d slow=%d", TEST_SIGNAL_LABEL, self.symbol, fast_period, slow_period)

    # ── market data in ──────────────────────────────────────────────────────

    def warm_up(self, bars: list[Bar]) -> int:
        """Feed bars to the moving averages without trading.

        Used after a restart: the paper book comes back from Redis, but the
        averages live in memory, so the bars before the restart are replayed
        into them. Returns how many bars were used.
        """
        used = 0
        for bar in bars:
            if bar.problem() is None:
                self.strategy.on_bar(self._bar_dict(bar))
                used += 1
        return used

    @staticmethod
    def _bar_dict(bar: Bar) -> dict[str, Any]:
        return {
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "timestamp": bar.timestamp,
        }

    def _record(self, decision: Decision) -> Decision:
        self.decisions.append(decision)
        logger.info(
            "paper test signal %s %s: %s (%s)",
            decision.symbol,
            decision.bar_time,
            decision.action,
            decision.reason,
        )
        return decision

    async def on_bar(self, bar: Bar) -> Decision:
        """Take one closed bar through the whole paper lifecycle."""
        stamp = bar.timestamp.isoformat() if isinstance(bar.timestamp, datetime) else str(bar.timestamp)
        if bar.symbol.upper() != self.symbol:
            return self._record(
                Decision(stamp, bar.symbol, "refused", f"bar for {bar.symbol}, runner is {self.symbol}")
            )
        problem = bar.problem()
        if problem is not None:
            return self._record(Decision(stamp, self.symbol, "refused", f"market data refused: {problem}"))

        # Market data in: the paper broker marks open positions and checks
        # their stop-loss / take-profit at this price.
        self.broker.update_market_price(self.symbol, bar.close)

        signal = self.strategy.on_bar(self._bar_dict(bar))
        if signal is None:
            return self._record(Decision(stamp, self.symbol, "none", "no moving-average cross"))
        direction = str(getattr(signal.signal_type, "value", signal.signal_type)).upper()
        if direction not in ("BUY", "SELL"):
            return self._record(Decision(stamp, self.symbol, "none", f"signal {direction} is not an entry"))

        held = self._open_position()
        closed_ids: list[str] = []
        if held is not None:
            if _side_of(held) == direction:
                return self._record(Decision(stamp, self.symbol, "hold", "already positioned this way", direction))
            closed_ids = self._close_open_position()
            if self._open_position() is not None:
                return self._record(
                    Decision(stamp, self.symbol, "refused", "opposite position did not close", direction)
                )

        decision = await self._open(stamp, direction, bar.close, float(signal.confidence))
        if closed_ids:
            decision.closed_trade_ids = closed_ids
            if decision.action == "opened":
                decision.action = "reversed"
            elif decision.action == "refused":
                decision.action = "closed"
                decision.reason = f"closed on opposite cross; new entry refused: {decision.reason}"
        return self._record(decision)

    # ── positions ───────────────────────────────────────────────────────────

    def _open_position(self) -> Any | None:
        return self.broker.positions.get(self.symbol)

    def _close_open_position(self) -> list[str]:
        before = {getattr(t, "trade_id", None) for t in self.broker.get_closed_trades()}
        self.broker.invoke_consistent("close_position", self.symbol)
        return [
            str(getattr(t, "trade_id", ""))
            for t in self.broker.get_closed_trades()
            if getattr(t, "trade_id", None) not in before
        ]

    async def partial_close(self, fraction: float) -> dict[str, Any]:
        """Close ``fraction`` (0 < fraction < 1) of the open position."""
        if not (math.isfinite(fraction) and 0 < fraction < 1):
            raise ValueError("fraction must be between 0 and 1, exclusive")
        held = self._open_position()
        if held is None:
            raise KeyError(f"no open {self.symbol} position")
        quantity = math.floor(float(held.quantity) * fraction * 100) / 100
        if quantity <= 0:
            raise ValueError("the open position is too small to close in part")
        return self.broker.invoke_consistent("partial_close_position", self.symbol, quantity)

    async def close(self) -> list[str]:
        """Close the open position in full, if there is one."""
        if self._open_position() is None:
            return []
        return self._close_open_position()

    # ── risk checks and the order ───────────────────────────────────────────

    async def _open(self, stamp: str, direction: str, price: float, confidence: float) -> Decision:
        info = await self.broker.get_account_info()
        raw_positions = await self.broker.get_positions()
        positions = [
            {"symbol": p.symbol, "quantity": p.quantity, "current_price": getattr(p, "current_price", 0)}
            for p in raw_positions
        ]
        equity = float(info.equity)
        assessment = self.risk_manager.assess_risk({"equity": equity, "balance": float(info.balance)}, positions)
        if not getattr(assessment, "can_trade", False):
            reason = getattr(assessment, "reason", None) or getattr(assessment, "messages", "refused")
            return Decision(stamp, self.symbol, "refused", f"risk check refused: {reason}", direction)

        long = direction == "BUY"
        stop_loss = price * (1 - self.stop_loss_frac) if long else price * (1 + self.stop_loss_frac)
        take_profit = price * (1 + self.take_profit_frac) if long else price * (1 - self.take_profit_frac)
        # data_quality is measured, not asserted: on_bar refused the bar unless
        # every price was finite, positive and inside its own high/low.
        sizing = self.risk_manager.calculate_position_size(
            symbol=self.symbol,
            entry_price=price,
            account_equity=equity,
            direction="long" if long else "short",
            confidence=confidence,
            stop_loss_price=stop_loss,
            take_profit_price=take_profit,
            data_quality=1.0,
            existing_positions=positions,
        )
        if not getattr(sizing, "approved", False):
            return Decision(
                stamp, self.symbol, "refused", f"risk sizing refused: {getattr(sizing, 'reason', '')}", direction
            )
        quantity = math.floor(min(float(sizing.recommended_size), self.max_quantity) * 100) / 100
        if not (math.isfinite(quantity) and quantity > 0):
            return Decision(stamp, self.symbol, "refused", "risk sizing approved no quantity", direction)

        # The platform's mandatory pre-trade gate (kill switch, halt, position
        # state, daily loss, drawdown, CVaR, size caps) runs on the exact order
        # about to be sent, after sizing and before the broker is asked.
        from risk.pre_trade_gate import PreTradeGate

        refusal = self._pre_trade_gate_refusal(
            PreTradeGate(self.risk_manager), direction, quantity, price, stop_loss, take_profit
        )
        if refusal is not None:
            return Decision(stamp, self.symbol, "refused", f"pre-trade gate refused: {refusal}", direction)

        order = self.broker.invoke_consistent(
            "place_order",
            self.symbol,
            _order_side(direction),
            _market(),
            quantity,
            stop_loss=round(stop_loss, 5),
            take_profit=round(take_profit, 5),
            model_version=TEST_SIGNAL_SOURCE,
        )
        status = str(getattr(getattr(order, "status", None), "value", getattr(order, "status", ""))).lower()
        if status not in ("filled", "partial", "partially_filled"):
            return Decision(stamp, self.symbol, "refused", f"paper order not filled: status={status}", direction)
        return Decision(
            stamp,
            self.symbol,
            "opened",
            "moving-average cross approved by risk checks",
            direction,
            quantity=float(order.filled_quantity),
            fill_price=float(order.average_price),
            order_id=str(order.id),
        )

    def _pre_trade_gate_refusal(
        self, gate: Any, direction: str, quantity: float, price: float, stop_loss: float, take_profit: float
    ) -> str | None:
        """None when ``gate.check`` (a ``PreTradeGate``) passes; otherwise why it refused."""
        from risk.pre_trade_gate import GateOrder, RiskManagerError, TradeBlockedError

        gate_order = GateOrder(
            symbol=self.symbol,
            side=direction,
            quantity=quantity,
            # The bar close the broker was just marked at: the gate sizes the
            # order's notional and loss-at-stop by it. The fill is the broker's.
            price=price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy_id=TEST_SIGNAL_SOURCE,
            metadata={"reference_price": price},
        )
        try:
            gate.check(gate_order)
        except TradeBlockedError as exc:
            return f"{exc.reason_code}: {exc.detail}"
        except RiskManagerError as exc:
            return f"risk manager error: {exc}"
        return None

    # ── reporting ───────────────────────────────────────────────────────────

    async def summary(self) -> dict[str, Any]:
        """The paper account as the broker holds it. Labelled; not a result."""
        info = await self.broker.get_account_info()
        closed = self.broker.get_closed_trades()
        realized = [float(t.realized_pnl) for t in closed]
        return {
            "label": TEST_SIGNAL_LABEL,
            "source": TEST_SIGNAL_SOURCE,
            "symbol": self.symbol,
            "initial_balance": float(self.broker.initial_balance),
            "balance": float(info.balance),
            "equity": float(info.equity),
            "unrealized_pnl": info.unrealized_pnl,
            "open_positions": int(info.positions_count),
            "closed_trades": len(closed),
            "realized_pnl_total": round(sum(realized), 8),
            "decisions": {
                action: sum(d.action == action for d in self.decisions)
                for action in ("none", "hold", "opened", "closed", "reversed", "refused")
            },
            "evidence_of_edge": False,
        }


def _order_side(direction: str) -> Any:
    from brokers.base import OrderSide

    return OrderSide.BUY if direction == "BUY" else OrderSide.SELL


def _market() -> Any:
    from brokers.base import OrderType

    return OrderType.MARKET


def bars_from_frame(frame: Any, symbol: str) -> list[Bar]:
    """Turn an OHLC DataFrame indexed by timestamp into :class:`Bar` objects."""
    bars: list[Bar] = []
    for stamp, row in frame.iterrows():
        ts = stamp.to_pydatetime() if hasattr(stamp, "to_pydatetime") else stamp
        if isinstance(ts, datetime) and ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        bars.append(
            Bar(symbol.upper(), ts, float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]))
        )
    return bars
