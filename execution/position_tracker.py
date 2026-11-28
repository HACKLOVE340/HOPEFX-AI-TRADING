# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Position Tracker
Real-time position tracking with P&L calculation
"""

import asyncio
import logging
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """Trading position"""

    id: str
    symbol: str
    side: str  # 'long' or 'short'
    quantity: float
    # ``None`` only together with ``price_unknown=True``: a broker-confirmed fill
    # whose price was not reported. Owner policy 2026-11-20: such a fill is never
    # abandoned and never given a price nobody executed (not the order's
    # reference price, not a mark). Every P&L figure derived from it is None —
    # unmeasured — until `attach_confirmed_price` records the broker's price.
    entry_price: float | None
    current_price: float | None
    unrealized_pnl: float | None = 0.0
    realized_pnl: float | None = 0.0
    commission: float | None = 0.0
    opened_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    stop_loss: float | None = None
    take_profit: float | None = None
    commission_unconfirmed: bool = False
    price_unknown: bool = False

    def __post_init__(self) -> None:
        if self.price_unknown and self.entry_price is not None:
            raise ValueError("a position with an unknown price cannot carry an entry price")
        if not self.price_unknown and self.entry_price is None:
            raise ValueError("entry_price is None but price_unknown is not set; say the price is unknown")
        if self.price_unknown:
            self.unrealized_pnl = None

    @classmethod
    def with_unknown_price(cls, *, id: str, symbol: str, side: str, quantity: float, **kw: object) -> "Position":
        """A broker-confirmed fill whose price is not known: tracked, never priced."""
        return cls(
            id=id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            entry_price=None,
            current_price=None,
            price_unknown=True,
            **kw,  # type: ignore[arg-type]
        )

    @property
    def price_unconfirmed(self) -> bool:
        """Earlier name for `price_unknown` (S7-01); kept for readers of that flag."""
        return self.price_unknown

    def attach_confirmed_price(self, price: float) -> None:
        """Record the broker-confirmed fill price for an unknown-price position."""
        if price is None or isinstance(price, bool):
            raise ValueError("a confirmed price is required")
        price = float(price)
        if not math.isfinite(price) or price <= 0:
            raise ValueError(f"a confirmed price must be finite and positive, got {price!r}")
        self.entry_price = price
        self.price_unknown = False
        if self.current_price is None:
            self.current_price = price
        self.update_price(self.current_price)

    def update_price(self, new_price: float) -> None:
        """Update position with new price"""
        self.current_price = new_price
        self.updated_at = datetime.now(UTC)

        if self.price_unknown or self.entry_price is None:
            # Nothing is computed from an unknown entry price.
            self.unrealized_pnl = None
            return

        # Calculate unrealized P&L
        if self.side == "long":
            self.unrealized_pnl = (new_price - self.entry_price) * self.quantity
        else:
            self.unrealized_pnl = (self.entry_price - new_price) * self.quantity

    @property
    def market_value(self) -> float | None:
        """Current market value, or None before the first mark."""
        if self.current_price is None:
            return None
        return self.quantity * self.current_price

    @property
    def total_pnl(self) -> float | None:
        """Net P&L, or ``None`` when any broker commission or the entry price is unmeasured."""
        if self.commission_unconfirmed or self.commission is None:
            return None
        if self.unrealized_pnl is None or self.realized_pnl is None:
            return None
        return self.unrealized_pnl + self.realized_pnl - self.commission


class PositionTracker:
    """
    Track all positions with real-time P&L updates
    """

    def __init__(self) -> None:
        self.positions: dict[str, Position] = {}
        self._lock = asyncio.Lock()
        self._price_subscriptions: dict[str, list[str]] = defaultdict(list)

    async def add_position(self, position: Position) -> bool:
        """Add new position"""
        async with self._lock:
            self.positions[position.id] = position
            self._price_subscriptions[position.symbol].append(position.id)
            logger.info("Position added: %s (%s)", position.id, position.symbol)

            return True

    async def update_position(self, position_id: str, **updates: object) -> bool:
        """Update position fields"""
        async with self._lock:
            if position_id not in self.positions:
                return False

            pos = self.positions[position_id]
            for key, value in updates.items():
                if hasattr(pos, key):
                    setattr(pos, key, value)

            pos.updated_at = datetime.now(UTC)
            return True

    async def close_position(
        self,
        position_id: str,
        exit_price: float,
        commission: float | None = None,
        *,
        expected: tuple[Position, str, str, float, float] | None = None,
    ) -> Position | None:
        """Close a position, optionally requiring its measured exposure under the lock."""
        async with self._lock:
            if position_id not in self.positions:
                return None

            pos = self.positions[position_id]
            if expected is not None:
                original, symbol, side, quantity, entry_price = expected
                if (
                    pos is not original
                    or pos.symbol != symbol
                    or pos.side != side
                    or pos.quantity != quantity
                    or pos.entry_price != entry_price
                ):
                    return None
            pos.current_price = exit_price

            # Calculate realized P&L — never from an unknown entry price.
            if pos.price_unknown or pos.entry_price is None:
                pos.realized_pnl = None
            elif pos.side == "long":
                pos.realized_pnl = (exit_price - pos.entry_price) * pos.quantity
            else:
                pos.realized_pnl = (pos.entry_price - exit_price) * pos.quantity

            # ``commission`` is the measured exit fee, not the entry total.
            # Missing exit-fee evidence makes the position's cumulative fee and
            # net P&L unknown; never substitute zero or add the entry fee twice.
            if commission is None or pos.commission is None or pos.commission_unconfirmed:
                pos.commission = None
                pos.commission_unconfirmed = True
            else:
                pos.commission += commission
            pos.unrealized_pnl = None if pos.realized_pnl is None else 0

            # Remove from tracking
            del self.positions[position_id]
            if position_id in self._price_subscriptions[pos.symbol]:
                self._price_subscriptions[pos.symbol].remove(position_id)

            commission_label = f"${pos.commission}" if pos.commission is not None else "unconfirmed"
            logger.info(
                "Position closed: %s | Realized P&L: $%s | Commission: %s",
                position_id,
                pos.realized_pnl,
                commission_label,
            )

            return pos

    async def update_prices(self, symbol: str, price: float) -> None:
        """Update all positions for a symbol with new price"""
        async with self._lock:
            for pos_id in self._price_subscriptions.get(symbol, []):
                if pos_id in self.positions:
                    self.positions[pos_id].update_price(price)

    def get_position(self, position_id: str) -> Position | None:
        """Get position by ID"""
        return self.positions.get(position_id)

    def get_positions_by_symbol(self, symbol: str) -> list[Position]:
        """Get all positions for a symbol"""
        # Snapshot first: iterating the live dict while an async writer mutates
        # it (at an await point) raises "dict changed size during iteration".
        return [pos for pos in list(self.positions.values()) if pos.symbol == symbol]

    def get_all_positions(self) -> list[Position]:
        """Get all positions"""
        return list(self.positions.values())

    def get_exposure(self, symbol: str | None = None) -> dict[str, float]:
        """Get total exposure"""
        if symbol:
            positions = self.get_positions_by_symbol(symbol)
            return {
                "long": sum(p.quantity for p in positions if p.side == "long"),
                "short": sum(p.quantity for p in positions if p.side == "short"),
                "net": sum(p.quantity if p.side == "long" else -p.quantity for p in positions),
            }
        # Snapshot once so totals are computed over a consistent view.
        positions = list(self.positions.values())
        total_long = sum(p.quantity for p in positions if p.side == "long")
        total_short = sum(p.quantity for p in positions if p.side == "short")
        return {
            "long": total_long,
            "short": total_short,
            "net": total_long - total_short,
        }

    def get_total_pnl(self) -> dict[str, float | bool | list[str] | None]:
        """Get P&L across open positions; net totals are unknown if any fee is unknown."""
        # Snapshot once so all three sums see a consistent set of positions.
        positions = list(self.positions.values())
        unknown = sorted(p.id for p in positions if p.price_unknown)
        # One unknown entry price makes the portfolio P&L unmeasured, not smaller.
        unrealized = None if unknown else sum(p.unrealized_pnl or 0.0 for p in positions)
        realized = None if unknown else sum(p.realized_pnl or 0.0 for p in positions)
        commission_confirmed = all(p.commission is not None and not p.commission_unconfirmed for p in positions)
        commission = sum(p.commission for p in positions if p.commission is not None) if commission_confirmed else None
        total = (
            unrealized + realized - commission
            if commission is not None and unrealized is not None and realized is not None
            else None
        )

        return {
            "unrealized": unrealized,
            "realized": realized,
            "commission": commission,
            "total": total,
            "commission_unconfirmed": not commission_confirmed,
            "unknown_price_positions": unknown,
        }

    def unreconciled_fills(self) -> dict[str, list[str]]:
        """Symbol -> ids of tracked positions whose fill price is unknown."""
        out: dict[str, list[str]] = {}
        for pos in list(self.positions.values()):
            if pos.price_unknown:
                out.setdefault(pos.symbol, []).append(pos.id)
        return {sym: sorted(ids) for sym, ids in out.items()}
