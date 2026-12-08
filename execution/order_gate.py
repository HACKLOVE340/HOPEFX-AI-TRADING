# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
execution/order_gate.py
=======================
The pre-trade gate the order routers call.

``FIXRouter._route`` had exactly one gate — ``if self._halted`` — and then went
straight to the broker (F142). No ``RiskManager``, no position sizing, no
stop-loss, no drawdown, exposure or correlation check; size was the constant
``PAPER_ORDER_UNITS``. That is the path ``run.py`` takes when
``PAPER_TRADING=true``, which ``CLAUDE.md`` describes as the platform's current
status — so it is the path with no risk layer that is actually running.

Risk policy does not belong in a router. The router takes an object with one
method: production injects :class:`RiskManagerGate`, tests inject a stub, and
neither has to know about the other. ``fix_router.py`` stays free of risk logic
and the gate stays independently testable.

**Everything here fails closed.** A gate that cannot reach its risk manager
refuses the order, and an approval carrying no size is refused too — an unsized
order is precisely the defect this module exists to stop, so passing one through
on the caller's constant would reinstate F142 one layer down.
"""

from __future__ import annotations

import logging
import math
from decimal import Decimal
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


def canonical_symbol(symbol: Any) -> str:
    """The one key a router and its gate use for an instrument.

    Upper case with ``/``, ``_``, ``-`` and spaces removed, so ``XAU/USD``,
    ``xau_usd`` and ``XAUUSD`` are one book. The router used to strip only
    ``/`` for the paper venue while the gate stripped ``/`` and ``_``: an order
    the gate booked as a reduce of XAUUSD opened a second position under
    ``xau_usd`` (independent review of #439, B1).
    """
    return "".join(ch for ch in str(symbol or "").upper() if ch not in "/_- ")


@dataclass(frozen=True)
class GateDecision:
    """The gate's answer about one order.

    Frozen: a decision a caller can edit after the fact is not a gate.
    """

    allowed: bool
    reason: str
    #: The size the gate authorises, in units. Always set when ``allowed`` is
    #: True — an approval without one is refused rather than returned.
    quantity: float | None = None


@runtime_checkable
class OrderGate(Protocol):
    """One method, so a router can hold a gate without importing risk policy."""

    async def check(self, order_request: dict[str, Any]) -> GateDecision: ...


class RiskManagerGate:
    """Routes an order_request through ``RiskManager.assess()``.

    ``assess()`` returns a ``RiskAssessment`` carrying ``approved``, ``reason``
    and an optional ``sizing`` with a ``quantity``. This adapts that to the one
    question a router needs answered, and refuses anything it cannot read as a
    clear approval with a usable size.
    """

    def __init__(self, risk_manager: Any) -> None:
        self._rm = risk_manager
        #: Net signed position per symbol, built from this gate's own confirmed
        #: fills (+ BUY, - SELL). The open-position count changes only when a
        #: symbol goes 0 -> non-zero (opened) or non-zero -> 0 (closed).
        self._net: dict[str, float] = {}
        #: ``(canonical_symbol) -> signed venue position, or None if unreadable``.
        #: The reduce-only shortcut needs the venue to confirm this gate's book.
        self._position_reader: Any = None

    def set_position_reader(self, reader: Any) -> None:
        """Give the gate a way to read the venue's signed position per symbol.

        Without one, every order is assessed: the gate's own book is built only
        from the fills it saw, and a stop-out, margin close-out or manual close
        at the venue leaves it stale.
        """
        self._position_reader = reader

    @staticmethod
    def _key(symbol: Any) -> str:
        return canonical_symbol(symbol)

    @staticmethod
    def _signed_units(direction: Any, units: Any) -> float:
        """``+units`` for a buy, ``-units`` for a sell; raises if either is unreadable."""
        from core.side import normalise_side

        side = normalise_side(direction)
        qty = float(units)
        if not math.isfinite(qty) or qty <= 0:
            raise ValueError(f"unusable fill quantity {units!r}")
        return qty if side == "BUY" else -qty

    def record_fill(self, fill: dict[str, Any]) -> None:
        """Feed a confirmed fill back to the risk manager (D5).

        The router's fills carry ``direction`` and ``units`` and never an
        ``is_unwind`` flag, so whether a fill opens, adds, reduces, closes or
        reverses is read from the NET position per symbol: 0 -> non-zero opens
        one position, non-zero -> 0 closes one, a sign flip is a close plus an
        open, and an add or a partial reduce changes no count. Counting every
        fill as an opening (the previous rule) exhausted the open-position
        limit after a few round trips and then refused unwinds too.

        A fill whose side or size cannot be read, or that the risk manager
        cannot record, marks its position state unknown, which refuses new
        entries until reconciled.
        """
        symbol = str(fill.get("symbol") or "")
        key = self._key(symbol)
        try:
            delta = self._signed_units(fill.get("direction", fill.get("side")), fill.get("units"))
        except (TypeError, ValueError) as exc:
            self._mark_unknown(f"fill for {symbol} has no readable side/size: {exc}")
            return
        before = self._net.get(key, 0.0)
        after = before + delta
        if math.isclose(after, 0.0, abs_tol=1e-9):
            after = 0.0
        if after == 0.0:
            self._net.pop(key, None)
        else:
            self._net[key] = after
        flipped = before != 0.0 and after != 0.0 and (before > 0) != (after > 0)
        try:
            if before != 0.0 and (after == 0.0 or flipped):
                self._rm.notify_position_closed(symbol)
            if after != 0.0 and (before == 0.0 or flipped):
                self._rm.notify_position_opened(symbol)
        except Exception as exc:
            logger.critical("Risk gate could not record fill for %s: %s", symbol, exc)
            self._mark_unknown(f"fill for {symbol} not recorded by the risk manager: {type(exc).__name__}")

    def _mark_unknown(self, reason: str) -> None:
        logger.critical("Risk gate: %s -- position state UNKNOWN", reason)
        mark = getattr(self._rm, "mark_position_state_unknown", None)
        if callable(mark):
            mark(reason)

    def _reduce_only_quantity(self, order_request: dict[str, Any]) -> float | None:
        """The size an order may unwind, when it only reduces this gate's net position.

        ``None`` when the order would open, add or reverse, when its side or
        size cannot be read, when the risk manager's position state is unknown,
        or when the venue's position cannot be read or does not match this
        gate's book -- none of those proves that the order reduces anything.
        """
        state = getattr(self._rm, "position_state_unknown", None)
        if callable(state):
            try:
                unknown, _ = state()
            except Exception:
                return None
            if unknown:
                return None
        key = self._key(order_request.get("symbol"))
        held = self._net.get(key, 0.0)
        if held == 0.0:
            return None
        # Skipping assess() is safe only if the venue still holds what this gate
        # thinks it holds. A stale book (flattened at the venue outside this
        # router) would otherwise approve a fresh, unassessed position.
        reader = self._position_reader
        if not callable(reader):
            return None
        try:
            venue = reader(key)
        except Exception as exc:
            logger.warning("Risk gate: venue position for %s unreadable (%s); assessing", key, exc)
            return None
        # Only a real number is a position: True, "1" or b"1" would otherwise
        # pass float() and be read as one unit held.
        if isinstance(venue, bool) or not isinstance(venue, (int, float, Decimal)):
            return None
        venue = float(venue)
        if not math.isfinite(venue) or not math.isclose(venue, held, rel_tol=1e-9, abs_tol=1e-9):
            logger.warning(
                "Risk gate: book for %s says %s but the venue holds %s; assessing, not reduce-only", key, held, venue
            )
            return None
        try:
            from core.side import normalise_side

            side = normalise_side(order_request.get("direction", order_request.get("side")))
        except (TypeError, ValueError):
            return None
        if (side == "BUY") == (held > 0):
            return None
        requested = order_request.get("units")
        try:
            requested_qty = abs(held) if requested is None else float(requested)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(requested_qty) or requested_qty <= 0:
            return None
        # The venue and the book agree only within a relative tolerance; at a
        # large size that gap is real units. Never unwind more than either holds.
        quantity = min(requested_qty, abs(held), abs(venue))
        # A "reduce" of nothing (a dust book against a flat venue) proves
        # nothing about the order: assess it.
        return quantity if quantity > 0 else None

    async def check(self, order_request: dict[str, Any]) -> GateDecision:
        symbol = order_request.get("symbol")
        reduce_qty = self._reduce_only_quantity(order_request)
        if reduce_qty is not None:
            # Unwinding a position this gate saw filled reduces risk: the
            # open-position limit does not apply to it, and the size is capped
            # at what is held so a "reduce" can never reverse into new exposure.
            # The router's halt latch and kill switch still run before this.
            logger.info("Pre-trade gate: %s reduce-only order approved for %s", symbol, reduce_qty)
            return GateDecision(True, "reduce_only", reduce_qty)
        try:
            assessment = self._rm.assess(order_request)
        except Exception:
            # Fail closed. An unsized trade is not a smaller problem than a
            # blocked one, and a risk manager that raises is telling you it
            # cannot vouch for this order.
            logger.exception("Pre-trade risk assessment failed for %s — REFUSING order (fail closed)", symbol)
            return GateDecision(False, "risk_assessment_error")

        if not getattr(assessment, "approved", False):
            reason = getattr(assessment, "reason", "rejected")
            logger.warning("Pre-trade gate REFUSED %s: %s", symbol, reason)
            return GateDecision(False, reason)

        sizing = getattr(assessment, "sizing", None)
        quantity = getattr(sizing, "quantity", None) if sizing is not None else None

        if quantity is None:
            logger.error(
                "Pre-trade gate REFUSED %s: approved but unsized. Falling back to a "
                "fixed order size is what F142 was; the risk manager owns sizing.",
                symbol,
            )
            return GateDecision(False, "approved_but_unsized")

        try:
            quantity = float(quantity)
        except (TypeError, ValueError):
            logger.error("Pre-trade gate REFUSED %s: unreadable size %r", symbol, quantity)
            return GateDecision(False, "approved_but_unsized")

        if not math.isfinite(quantity):
            logger.error("Pre-trade gate REFUSED %s: non-finite size %s", symbol, quantity)
            return GateDecision(False, "non_finite_size")

        if not quantity > 0:
            # Zero or negative is not a small trade; it is a broken one.
            logger.error("Pre-trade gate REFUSED %s: non-positive size %s", symbol, quantity)
            return GateDecision(False, f"non_positive_size:{quantity}")

        return GateDecision(True, str(getattr(assessment, "reason", "ok")), quantity)


class AlwaysAllowGate:
    """No risk layer at all — explicit, named, and loud.

    Used only when a caller passes it by name (tests, deliberate development
    use). It is no longer a default: ``FIXRouter(gate=None)`` raises
    ``MissingOrderGateError`` (OD-14, 2026-11-22), because the silent default
    is what the deployed ``trading`` service ran with. It warns on **every**
    order rather than passing silently, because a deployment trading with no
    risk layer and saying nothing is the exact shape of F142.
    """

    async def check(self, order_request: dict[str, Any]) -> GateDecision:
        logger.warning(
            "ORDER PLACED WITH NO RISK GATE: symbol=%s. No sizing, drawdown or "
            "exposure check was applied. Wire a RiskManager (see "
            "execution/order_gate.RiskManagerGate).",
            order_request.get("symbol"),
        )
        return GateDecision(True, "no_gate_configured")
