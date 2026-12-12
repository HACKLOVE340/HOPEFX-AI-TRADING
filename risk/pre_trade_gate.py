# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
risk/pre_trade_gate.py

Pre-trade risk gate — the single mandatory checkpoint between signal generation
and order submission.

Design invariants (non-negotiable):
1. Any exception inside the gate BLOCKS the trade.  There is no "allow anyway"
   fallback.  If the risk manager is broken, we do not trade.
2. Every block is logged at WARNING with a structured reason code.
3. Sentry is notified on unexpected exceptions (not on normal blocks).
4. The gate is synchronous and re-entrant-safe (no shared mutable state).
5. All checks are additive — a trade must pass ALL checks to proceed.

Usage:
    from risk.pre_trade_gate import PreTradeGate, TradeBlockedError

    gate = PreTradeGate(risk_manager)
    try:
        gate.check(order)          # raises TradeBlockedError if any check fails
    except TradeBlockedError as e:
        logger.warning("Order blocked: %s", e)
        return  # do NOT submit order
"""

from __future__ import annotations

import logging
import math
import os
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from collections.abc import Mapping
from numbers import Real
from typing import TYPE_CHECKING, Any

from risk.currency_exposure import check_new_entry

if TYPE_CHECKING:
    from risk.manager import RiskManager

logger = logging.getLogger(__name__)

# Optional Sentry — non-fatal if absent
try:
    import sentry_sdk

    _SENTRY = True
except ImportError:
    _SENTRY = False

# ── Risk-per-trade hard cap (env-configurable) ────────────────────────────────
# Maximum fraction of equity that can be lost on a single trade (full SL hit).
# Default: 1%.  Set MAX_RISK_PCT_PER_TRADE=0.005 for 0.5%, etc.
_MAX_RISK_PCT_PER_TRADE: float = float(os.getenv("MAX_RISK_PCT_PER_TRADE", "0.01"))

# ── The gate's published check sequence ───────────────────────────────────────
# This tuple is the *contract*: ``GET /api/trading/risk-limits`` reports exactly
# this sequence, so the order ticket can name what would refuse an order before
# the order is placed.  ``PreTradeGate.check()`` verifies the names it actually
# ran against this tuple before it returns anything — if a check is added,
# removed or reordered without updating this list, the gate raises
# RiskManagerError and the order is blocked.  A published sequence that the code
# no longer runs would be a description of a gate that does not exist; blocking
# is the fail-closed answer to that.
#
# Checks inserted after the original numbered sequence are listed at their actual
# execution position below; consumers use this tuple as the published contract.
GATE_CHECKS: tuple[str, ...] = (
    "kill_switch",
    "trading_halted",
    "unreconciled_fill",
    "position_state",
    "daily_loss_limit",
    "max_drawdown",
    "cvar_pre_trade",
    "position_size",
    "currency_exposure",
    "max_open_positions",
    "validate_trade",
    "risk_per_trade_cap",
    "loss_streak",
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class TradeBlockedError(Exception):
    """
    Raised by PreTradeGate.check() when a trade must not proceed.

    Attributes:
        reason_code: Machine-readable code (e.g. "KILL_SWITCH_ACTIVE").
        detail: Human-readable explanation.
        checks_failed: List of individual check names that failed.
    """

    def __init__(
        self,
        reason_code: str,
        detail: str,
        checks_failed: list[str] | None = None,
    ) -> None:
        self.reason_code = reason_code
        self.detail = detail
        self.checks_failed = checks_failed or []
        super().__init__(f"[{reason_code}] {detail}")


class RiskManagerError(RuntimeError):
    """
    Raised when the risk manager itself throws an unexpected exception.
    The trade is blocked and this exception propagates to the caller.
    """


# ---------------------------------------------------------------------------
# Order representation (minimal — gate is broker-agnostic)
# ---------------------------------------------------------------------------


def _canonical_symbol(symbol: object) -> str:
    """The symbol with separators removed and upper-cased: ``XAU_USD`` -> ``XAUUSD``.

    The same rule as ``data_layer.quotes.canonical_symbol`` (a test holds the two
    equal). It is restated here rather than imported because importing
    ``data_layer.quotes`` executes ``data_layer/__init__``, which constructs the
    market-data orchestrator — too much to load into the pre-trade gate.
    """
    return str(symbol).replace("/", "").replace("_", "").replace("-", "").upper()


# The instrument ``RiskManager.get_current_gold_price()`` answers for. That
# accessor takes no symbol, so its price may size a gold order and nothing else.
_GOLD_SYMBOL = "XAUUSD"


def _measured(value: object) -> float | None:
    """*value* as a float if it is a real, finite number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _positive_price(value: object) -> float | None:
    """A finite, positive price from a number or a quote dict, else None."""
    if isinstance(value, Mapping):
        for key in ("mid", "price", "last"):
            price = _measured(value.get(key))
            if price is not None and price > 0:
                return price
        return None
    price = _measured(value)
    return price if price is not None and price > 0 else None


def _position_attr(position: Any, name: str) -> Any:
    if isinstance(position, Mapping):
        return position.get(name)
    return getattr(position, name, None)


def _normalise_position(position: Any) -> dict[str, Any]:
    """Map a PositionTracker or PositionManager position to the exposure-check fields."""
    ident = _position_attr(position, "id")
    if ident is None:
        ident = _position_attr(position, "position_id")
    price = _position_attr(position, "current_price")
    if price is None:
        price = _position_attr(position, "last_price")
    return {
        "id": ident,
        "symbol": _position_attr(position, "symbol"),
        "quantity": _position_attr(position, "quantity"),
        "current_price": price,
    }


@dataclass
class GateOrder:
    """
    Minimal order representation consumed by the pre-trade gate.
    Callers convert their broker-specific order to this before calling check().
    """

    symbol: str
    side: str  # "BUY" | "SELL"
    quantity: float
    price: float | None = None  # None = market order
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy_id: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.side not in ("BUY", "SELL"):
            raise ValueError(f"GateOrder.side must be 'BUY' or 'SELL', got {self.side!r}")
        # NaN compares False with everything, so a NaN quantity, price or stop
        # passed every size and risk comparison below it. Reject it here.
        if _measured(self.quantity) is None or self.quantity <= 0:
            raise ValueError(f"GateOrder.quantity must be a finite number > 0, got {self.quantity}")
        for name in ("price", "stop_loss", "take_profit"):
            value = getattr(self, name)
            if value is not None and _measured(value) is None:
                raise ValueError(f"GateOrder.{name} must be a finite number or None, got {value!r}")


# ---------------------------------------------------------------------------
# Gate result (for audit logging — gate.check() still raises on failure)
# ---------------------------------------------------------------------------


@dataclass
class GateResult:
    """Returned by gate.check() only when ALL checks pass."""

    order: GateOrder
    checks_passed: list[str]
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    cvar: float | None = None
    drawdown_pct: float | None = None


@dataclass(frozen=True)
class QuantityLimit:
    """The largest quantity the gate's size-bounding checks allow for an order.

    Read-only: computing it changes nothing and authorizes nothing. A caller that
    sizes down to ``quantity`` must still pass the reduced order through
    ``PreTradeGate.check()``, which also runs every check this does not model.

    ``quantity`` is ``math.inf`` only when no size-bounding limit is configured;
    ``binding_check`` names the check whose limit is the smallest, or is None in
    that case. An unmeasured balance is not "no limit": ``max_quantity`` returns
    None for it, because ``check()`` refuses such an order.
    """

    quantity: float
    binding_check: str | None
    price: float


# ---------------------------------------------------------------------------
# Pre-trade gate
# ---------------------------------------------------------------------------


class PreTradeGate:
    """
    Mandatory pre-trade risk gate.

    All checks run in sequence.  The first failure raises TradeBlockedError
    immediately — subsequent checks are skipped (fail-fast).

    If the risk manager raises an unexpected exception during any check,
    RiskManagerError is raised (which also blocks the trade).
    """

    def __init__(self, risk_manager: RiskManager, position_source: Any = None) -> None:
        self._rm = risk_manager
        # Where open positions are read for the currency-exposure check. A
        # PositionTracker (anything with get_all_positions()). None falls back to
        # the risk manager's list, which production does not populate.
        self._position_source = position_source

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def check(self, order: GateOrder) -> GateResult:
        """
        Run all pre-trade checks against *order*.

        Returns:
            GateResult — only if ALL checks pass.

        Raises:
            TradeBlockedError — if any check fails (normal risk block).
            RiskManagerError — if the risk manager itself throws unexpectedly.
            ValueError — if order fields are invalid (caller bug).
        """
        checks_passed: list[str] = []
        cvar: float | None = None
        drawdown_pct: float | None = None

        # ── 1. Kill-switch ────────────────────────────────────────────────────
        self._run_check(
            name="kill_switch",
            fn=self._check_kill_switch,
            checks_passed=checks_passed,
        )

        # ── 2. Trading-halted flag ────────────────────────────────────────────
        self._run_check(
            name="trading_halted",
            fn=self._check_trading_halted,
            checks_passed=checks_passed,
        )
        # A broker-confirmed fill with unknown price is a durable account-wide
        # entry barrier, independent of this RiskManager instance's memory.
        self._run_check(
            name="unreconciled_fill",
            fn=lambda: self._check_unreconciled_fill(order.symbol),
            checks_passed=checks_passed,
        )
        # A confirmed fill whose risk bookkeeping failed makes exposure
        # unknown. Only authoritative broker reconciliation may clear it.
        self._run_check(
            name="position_state",
            fn=self._check_position_state,
            checks_passed=checks_passed,
        )

        # ── 3. Daily loss limit ───────────────────────────────────────────────
        self._run_check(
            name="daily_loss_limit",
            fn=self._check_daily_loss,
            checks_passed=checks_passed,
        )

        # ── 4. Max drawdown ───────────────────────────────────────────────────
        drawdown_pct = self._run_check_with_value(
            name="max_drawdown",
            fn=self._check_drawdown,
            checks_passed=checks_passed,
        )

        # ── 5. CVaR pre-trade gate ────────────────────────────────────────────
        cvar = self._run_check_with_value(
            name="cvar_pre_trade",
            fn=self._check_cvar,
            checks_passed=checks_passed,
        )

        # ── 6. Position size ──────────────────────────────────────────────────
        self._run_check(
            name="position_size",
            fn=lambda: self._check_position_size(order),
            checks_passed=checks_passed,
        )

        # ── 6b. Per-currency gross exposure (owner decision: 40% of equity per base currency)
        self._run_check(
            name="currency_exposure",
            fn=lambda: self._check_currency_exposure(order),
            checks_passed=checks_passed,
        )

        # ── 7. Max open positions ─────────────────────────────────────────────
        self._run_check(
            name="max_open_positions",
            fn=self._check_open_positions,
            checks_passed=checks_passed,
        )

        # ── 8. Validate trade (symbol/side/size) ──────────────────────────────
        self._run_check(
            name="validate_trade",
            fn=lambda: self._check_validate_trade(order),
            checks_passed=checks_passed,
        )

        # ── 9. Hard <1% risk-per-trade cap ────────────────────────────────────
        # Blocks the order if the notional risk (entry → SL) exceeds
        # _MAX_RISK_PCT_PER_TRADE of account equity.  This is a second-layer
        # check — TradeExecutor._clamp_size_to_risk_cap() should have already
        # reduced the size, but the gate enforces the hard limit independently.
        self._run_check(
            name="risk_per_trade_cap",
            fn=lambda: self._check_risk_per_trade(order),
            checks_passed=checks_passed,
        )

        # ── 10. Loss-streak circuit breaker ───────────────────────────────────
        # Blocks new entries when the executor has flagged a streak halt.
        # The executor sets risk_manager._streak_halted=True; the gate reads it.
        self._run_check(
            name="loss_streak",
            fn=self._check_loss_streak,
            checks_passed=checks_passed,
        )

        # The published sequence and the executed sequence must be the same list.
        # Drift here means `GET /api/trading/risk-limits` (and anything else that
        # reads GATE_CHECKS) would describe a gate that is not the one running.
        if tuple(checks_passed) != GATE_CHECKS:
            raise RiskManagerError(
                "PreTradeGate check sequence drifted from GATE_CHECKS: "
                f"ran={tuple(checks_passed)} published={GATE_CHECKS}. "
                "Update GATE_CHECKS in risk/pre_trade_gate.py; the order is blocked until then."
            )

        logger.info(
            "PRE-TRADE GATE PASSED | symbol=%s side=%s qty=%.4f strategy=%s checks=%s cvar=%s dd=%.4f",
            order.symbol,
            order.side,
            order.quantity,
            order.strategy_id,
            checks_passed,
            f"{cvar:.4f}" if cvar is not None else "n/a",
            drawdown_pct or 0.0,
        )

        return GateResult(
            order=order,
            checks_passed=checks_passed,
            cvar=cvar,
            drawdown_pct=drawdown_pct,
        )

    # ------------------------------------------------------------------
    # Internal check runners
    # ------------------------------------------------------------------

    def _run_check(
        self,
        name: str,
        fn,
        checks_passed: list[str],
    ) -> None:
        """
        Execute a check function.  On TradeBlockedError, re-raise.
        On any other exception, wrap in RiskManagerError and raise
        (which also blocks the trade — no fallback).
        """
        try:
            fn()
            checks_passed.append(name)
        except TradeBlockedError:
            raise
        except Exception as exc:
            tb = traceback.format_exc()
            msg = f"Risk manager raised unexpected exception in check '{name}': {type(exc).__name__}: {exc}"
            logger.error("%s\n%s", msg, tb)
            if _SENTRY:
                try:
                    sentry_sdk.capture_exception(exc)
                except Exception as _sentry_exc:
                    logger.debug("Sentry capture failed (non-fatal): %s", _sentry_exc)
            # BLOCK the trade — a broken risk check is not a pass
            raise RiskManagerError(msg) from exc

    def _run_check_with_value(
        self,
        name: str,
        fn,
        checks_passed: list[str],
    ) -> float | None:
        """Like _run_check but fn() returns an Optional[float] metric."""
        try:
            value = fn()
            checks_passed.append(name)
            return value
        except TradeBlockedError:
            raise
        except Exception as exc:
            tb = traceback.format_exc()
            msg = f"Risk manager raised unexpected exception in check '{name}': {type(exc).__name__}: {exc}"
            logger.error("%s\n%s", msg, tb)
            if _SENTRY:
                try:
                    sentry_sdk.capture_exception(exc)
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
            raise RiskManagerError(msg) from exc

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------

    def _check_kill_switch(self) -> None:
        """Block unless every kill switch the gate can see answers an explicit ``False``.

        The process-wide switch (``kill_switch.get_kill_switch()``) is always
        read; a switch wired onto the risk manager as ``_kill_switch`` is read as
        well, never instead. A switch that cannot be imported, is missing,
        raises, or answers anything but a bool refuses the order — the same rule
        as ``execution.fix_router.FIXRouter._kill_switch_refusal`` and
        ``api.trading._check_kill_switch``. This used to pass when the module
        could not be imported, which made the first check of the gate the one
        that failed open.
        """

        def _refuse(code: str, detail: str) -> None:
            logger.warning("PRE-TRADE BLOCKED [%s] %s", code, detail)
            raise TradeBlockedError(reason_code=code, detail=detail, checks_failed=["kill_switch"])

        switches: list[Any] = []
        wired = getattr(self._rm, "_kill_switch", None)
        if wired is not None:
            switches.append(wired)
        try:
            from kill_switch import get_kill_switch

            process_switch = get_kill_switch()
        except Exception as exc:
            _refuse(
                "KILL_SWITCH_UNAVAILABLE",
                f"the kill switch could not be loaded ({type(exc).__name__}); trading is refused until it can be read",
            )
        if process_switch is None:
            _refuse("KILL_SWITCH_UNAVAILABLE", "no kill switch is available; trading is refused until one can be read")
        if process_switch is not wired:
            switches.append(process_switch)

        for ks in switches:
            try:
                active = ks.is_active()
            except Exception as exc:
                _refuse(
                    "KILL_SWITCH_UNREADABLE",
                    f"the kill switch state could not be read ({type(exc).__name__}); trading is refused",
                )
            if not isinstance(active, bool):
                _refuse(
                    "KILL_SWITCH_UNREADABLE",
                    f"the kill switch answered a {type(active).__name__}, not a bool; trading is refused",
                )
            if active:
                reason = getattr(ks, "_reason", "kill switch active")
                _refuse("KILL_SWITCH_ACTIVE", f"System kill switch is active: {reason}")

    def _check_trading_halted(self) -> None:
        """Block if the risk manager has halted trading."""
        halted = getattr(self._rm, "_trading_halted", False)
        if halted:
            halt_reason = getattr(self._rm, "_halt_reason", "unknown")
            halt_until = getattr(self._rm, "_halt_until", None)
            detail = f"Trading halted: {halt_reason}"
            if halt_until:
                detail += f" (until {halt_until.isoformat()})"
            logger.warning("PRE-TRADE BLOCKED [TRADING_HALTED] %s", detail)
            raise TradeBlockedError(
                reason_code="TRADING_HALTED",
                detail=detail,
                checks_failed=["trading_halted"],
            )

    def _check_unreconciled_fill(self, symbol: str) -> None:
        """Refuse new exposure when the shared durable fill barrier is set."""
        try:
            from execution.unreconciled_fills import ensure_symbol_unblocked

            ensure_symbol_unblocked(symbol)
        except Exception as exc:
            detail = f"durable unreconciled-fill check refused {symbol}: {exc}"
            logger.critical("PRE-TRADE BLOCKED [UNRECONCILED_FILL] %s", detail)
            raise TradeBlockedError(
                reason_code="UNRECONCILED_FILL",
                detail=detail,
                checks_failed=["unreconciled_fill"],
            ) from exc

    def _check_position_state(self) -> None:
        """Refuse entries while broker exposure cannot be trusted."""
        # Resolve the contract on the class rather than through ``getattr`` on
        # arbitrary mocks: MagicMock manufactures every missing attribute and
        # would otherwise turn unrelated tests/callers into a type error.
        status = getattr(type(self._rm), "position_state_unknown", None)
        if not callable(status):
            # Unmeasured is not passed (RISK-GATE-001): a risk manager that cannot
            # report broker position state cannot authorise new exposure.
            detail = f"{type(self._rm).__name__} does not implement position_state_unknown"
            logger.warning("PRE-TRADE BLOCKED [POSITION_STATE_UNMEASURED] %s", detail)
            raise TradeBlockedError(
                reason_code="POSITION_STATE_UNMEASURED",
                detail=detail,
                checks_failed=["position_state"],
            )
        unknown, reason = status(self._rm)
        if unknown:
            detail = reason or "authoritative broker position reconciliation is required"
            logger.warning("PRE-TRADE BLOCKED [POSITION_STATE_UNKNOWN] %s", detail)
            raise TradeBlockedError(
                reason_code="POSITION_STATE_UNKNOWN",
                detail=detail,
                checks_failed=["position_state"],
            )

    def _check_daily_loss(self) -> None:
        """Block if daily loss limit is breached."""
        rm = self._rm
        config = getattr(rm, "config", None)
        if config is None:
            return  # no limits configured — reported for the owner, unchanged
        # An unmeasured day-open equity or P&L used to pass ("cannot check"); a
        # NaN P&L also passed, because ``NaN < 0`` is False. The loss limit that
        # cannot be measured is not met.
        daily_pnl = _measured(getattr(rm, "daily_pnl", 0.0))
        daily_start = _measured(getattr(rm, "daily_starting_equity", None))
        if daily_pnl is None or daily_start is None or daily_start <= 0:
            detail = (
                f"daily loss cannot be measured (daily_pnl={getattr(rm, 'daily_pnl', None)!r}, "
                f"day-open equity={getattr(rm, 'daily_starting_equity', None)!r})"
            )
            logger.warning("PRE-TRADE BLOCKED [DAILY_LOSS_UNMEASURED] %s", detail)
            raise TradeBlockedError(
                reason_code="DAILY_LOSS_UNMEASURED",
                detail=detail,
                checks_failed=["daily_loss_limit"],
            )

        daily_loss_pct = abs(daily_pnl) / daily_start if daily_pnl < 0 else 0.0
        limit = getattr(config, "daily_loss_limit_pct", 0.05)

        if daily_loss_pct >= limit:
            detail = f"Daily loss {daily_loss_pct:.2%} >= limit {limit:.2%} (pnl={daily_pnl:.2f})"
            logger.warning("PRE-TRADE BLOCKED [DAILY_LOSS_LIMIT] %s", detail)
            raise TradeBlockedError(
                reason_code="DAILY_LOSS_LIMIT",
                detail=detail,
                checks_failed=["daily_loss_limit"],
            )

    def _check_drawdown(self) -> float:
        """Block if max drawdown is breached. Returns current drawdown."""
        rm = self._rm
        raw_dd = getattr(rm, "current_drawdown", 0.0)
        current_dd = _measured(raw_dd)
        config = getattr(rm, "config", None)
        limit = getattr(config, "max_drawdown_pct", 0.10) if config else 0.10

        # ``NaN >= limit`` is False, so an unmeasured drawdown used to pass.
        if current_dd is None:
            detail = f"drawdown cannot be measured (current_drawdown={raw_dd!r})"
            logger.warning("PRE-TRADE BLOCKED [DRAWDOWN_UNMEASURED] %s", detail)
            raise TradeBlockedError(
                reason_code="DRAWDOWN_UNMEASURED",
                detail=detail,
                checks_failed=["max_drawdown"],
            )
        if current_dd >= limit:
            detail = f"Drawdown {current_dd:.2%} >= limit {limit:.2%}"
            logger.warning("PRE-TRADE BLOCKED [MAX_DRAWDOWN] %s", detail)
            raise TradeBlockedError(
                reason_code="MAX_DRAWDOWN",
                detail=detail,
                checks_failed=["max_drawdown"],
            )
        return current_dd

    def _check_cvar(self) -> float | None:
        """
        Block if CVaR pre-trade gate fails.
        Returns current CVaR value (or None if insufficient history).
        """
        rm = self._rm
        if not hasattr(rm, "check_cvar_pre_trade"):
            # Unmeasured is not passed (RISK-GATE-001).
            detail = f"{type(rm).__name__} does not implement check_cvar_pre_trade"
            logger.warning("PRE-TRADE BLOCKED [CVAR_UNMEASURED] %s", detail)
            raise TradeBlockedError(
                reason_code="CVAR_UNMEASURED",
                detail=detail,
                checks_failed=["cvar_pre_trade"],
            )

        allowed, reason = rm.check_cvar_pre_trade()
        if not allowed:
            logger.warning("PRE-TRADE BLOCKED [CVAR_LIMIT] %s", reason)
            raise TradeBlockedError(
                reason_code="CVAR_LIMIT",
                detail=reason,
                checks_failed=["cvar_pre_trade"],
            )

        # Extract CVaR value for audit log
        if hasattr(rm, "_compute_cvar") and len(getattr(rm, "_returns_history", [])) >= 10:
            try:
                return rm._compute_cvar()
            except Exception:  # nosec B110 — optional CVaR computation
                return None
        return None

    def _reference_price(self, symbol: str) -> float | None:
        """A price to size an order by, or None when none is known.

        A market order has no price of its own, but its notional is not therefore
        unknown — it is `quantity x mark`. Sizing against the mark is what every
        broker does. Returning None here is the honest answer when no mark exists,
        and the callers above turn that into a block.

        Sources are tried most-authoritative first. The risk manager's `prices`
        mapping is what the position checks already read, so using it keeps this
        gate consistent with them rather than inventing a second view of the market.

        A price is used only when it is for *symbol* itself (compared after
        ``_canonical_symbol``, so ``XAU_USD`` and ``XAUUSD`` are one instrument).
        The no-argument gold accessor used to price ANY symbol — EURUSD at ~3,300
        — and an accessor that rejected the symbol was retried without it, so it
        answered for whatever instrument it knew. A price for another instrument
        makes every notional and risk figure wrong; there is no price instead.
        """
        rm = self._rm
        wanted = _canonical_symbol(symbol)
        for attr in ("prices", "market_prices", "_prices"):
            prices = getattr(rm, attr, None)
            if isinstance(prices, dict):
                for key, value in prices.items():
                    if _canonical_symbol(key) != wanted:
                        continue
                    price = _positive_price(value)
                    if price is not None:
                        return price
        for attr in ("get_price", "get_current_price", "last_price_for"):
            fn = getattr(rm, attr, None)
            if callable(fn):
                try:
                    value = fn(symbol)
                except Exception as exc:  # a price lookup must not raise here
                    logger.debug("reference price via %s(%s) failed: %s", attr, symbol, exc)
                    continue
                price = _positive_price(value)
                if price is not None:
                    return price
        if wanted == _GOLD_SYMBOL:
            fn = getattr(rm, "get_current_gold_price", None)
            if callable(fn):
                try:
                    price = _positive_price(fn())
                except Exception as exc:  # a price lookup must not raise here
                    logger.debug("reference price via get_current_gold_price() failed: %s", exc)
                    price = None
                if price is not None:
                    return price
        return None

    def _balance(self, *attrs: str) -> float | None:
        """The first of *attrs* the risk manager reports as a real, finite number.

        None when the balance is unmeasured: no such attribute, or the first one
        present is not a finite number, or it is not positive. A measured balance
        of zero is not replaced by the next attribute — that is how a blown
        account used to be sized against its starting balance.
        """
        for attr in attrs:
            raw = getattr(self._rm, attr, None)
            if raw is None:
                continue
            value = _measured(raw)
            if value is None:
                # Present but not a number: MagicMock-style placeholders are
                # skipped, anything numeric-looking but non-finite is unmeasured.
                if isinstance(raw, Real):
                    return None
                continue
            return value if value > 0 else None
        return None

    def _refuse_unmeasured_balance(self, check: str) -> None:
        detail = (
            "the account balance is not measured (missing, zero, negative or non-finite), so no "
            "size limit can be computed; an order sized against an unknown balance is unbounded"
        )
        logger.warning("PRE-TRADE BLOCKED [BALANCE_UNMEASURED] check=%s %s", check, detail)
        raise TradeBlockedError(reason_code="BALANCE_UNMEASURED", detail=detail, checks_failed=[check])

    def _position_size_cap(self) -> tuple[float, float, float] | None:
        """``(max_notional, max_position_size_pct, balance)`` for the position-size check.

        None when the check does not apply (no config). Raises TradeBlockedError
        when the balance is unmeasured: that used to return None too, and None
        meant "no limit". One source for both ``_check_position_size`` and
        ``max_quantity``, so the limit a caller sizes down to is the limit the
        check enforces.
        """
        config = getattr(self._rm, "config", None)
        if config is None:
            return None
        balance = self._balance("current_balance", "initial_balance")
        if balance is None:
            self._refuse_unmeasured_balance("position_size")
        pct = getattr(config, "max_position_size_pct", 0.02)
        return balance * pct, pct, balance

    def _risk_per_trade_budget(self) -> tuple[float, float]:
        """``(max_loss_dollars, equity)`` for the risk-per-trade check.

        Raises TradeBlockedError when equity is unmeasured. This used to return
        None there, and None meant the cap did not apply.
        """
        balance = self._balance("current_equity", "current_balance", "initial_balance")
        if balance is None:
            self._refuse_unmeasured_balance("risk_per_trade_cap")
        return balance * _MAX_RISK_PCT_PER_TRADE, balance

    def max_quantity(self, order: GateOrder) -> QuantityLimit | None:
        """The largest quantity of *order* the size-bounding checks would allow.

        Covers ``position_size`` (notional cap) and ``risk_per_trade_cap`` (loss
        cap; full notional when there is no stop loss), using the same limits
        those checks read. It does not loosen, change or replace either check,
        and it is not an approval: the sized-down order must still pass
        ``check()``, which also runs the checks not modelled here.

        Returns None when the order cannot be priced, or when the balance the
        limits are a fraction of is unmeasured — the checks refuse such an order,
        so there is no size to offer.
        """
        price = order.price
        if price is None or price <= 0:
            price = self._reference_price(order.symbol)
            if price is None:
                return None

        limits: list[tuple[float, str]] = []
        try:
            position_cap = self._position_size_cap()
            budget = self._risk_per_trade_budget()
        except TradeBlockedError:
            return None
        if position_cap is not None:
            limits.append((position_cap[0] / price, "position_size"))

        risk_per_unit = abs(price - order.stop_loss) if order.stop_loss is not None else price
        if risk_per_unit > 0:
            limits.append((budget[0] / risk_per_unit, "risk_per_trade_cap"))

        if not limits:
            return QuantityLimit(quantity=math.inf, binding_check=None, price=float(price))
        quantity, binding = min(limits, key=lambda item: item[0])
        return QuantityLimit(quantity=float(quantity), binding_check=binding, price=float(price))

    def _check_position_size(self, order: GateOrder) -> None:
        """Block if order quantity exceeds position size limits."""
        cap = self._position_size_cap()
        if cap is None:
            return  # no config — the risk-per-trade cap still bounds the order
        max_notional, max_pct, balance = cap

        # Notional value check.
        #
        # THIS USED TO BE SKIPPED FOR EVERY MARKET ORDER. The check was guarded by
        # `if price > 0`, and a market order carries `price=None` by definition — so
        # the order type that fills IMMEDIATELY was the one type with no size limit.
        # Measured: `PreTradeGate.check(GateOrder(symbol="XAUUSD", side="BUY",
        # quantity=500.0))` PASSED all twelve checks on a 10,000-equity account, and
        # the fill went through at 1,012,362 notional — 101x equity.
        #
        # When the order has no price we must not skip the check; we must supply the
        # price. `_reference_price` asks the risk manager for the last known mark and
        # REFUSES the order if none is available, because "I could not price it" is a
        # reason to block, not a reason to proceed.
        price = order.price
        if price is None or price <= 0:
            price = self._reference_price(order.symbol)
            if price is None:
                logger.warning(
                    "PRE-TRADE BLOCKED [POSITION_SIZE] no reference price for %s, so the "
                    "notional of a %s-unit order cannot be computed. An unpriceable order is "
                    "an unbounded order.",
                    order.symbol,
                    order.quantity,
                )
                raise TradeBlockedError(
                    reason_code="POSITION_SIZE",
                    detail=(
                        f"cannot price {order.symbol}: no market price is available, so the "
                        f"notional of {order.quantity} units is unknown and cannot be bounded"
                    ),
                    checks_failed=["position_size"],
                )
        if price > 0:
            notional = order.quantity * price
            if notional > max_notional:
                detail = (
                    f"Notional {notional:.2f} > max allowed {max_notional:.2f} ({max_pct:.2%} of balance {balance:.2f})"
                )
                logger.warning("PRE-TRADE BLOCKED [POSITION_SIZE] %s", detail)
                raise TradeBlockedError(
                    reason_code="POSITION_SIZE",
                    detail=detail,
                    checks_failed=["position_size"],
                )

    def _open_positions_for_exposure(self) -> list[dict[str, Any]]:
        """Open positions normalised to the fields the exposure check reads.

        The two position stores name their fields differently: PositionTracker
        uses ``id`` and ``current_price``, PositionManager uses ``position_id``
        and ``last_price``. Map both, so a real position is never read as
        unmeasured just because of its class.
        """
        source = self._position_source
        raw = source.get_all_positions() if source is not None else getattr(self._rm, "open_positions", None)
        if raw is None:
            return []
        items = list(raw.values()) if isinstance(raw, Mapping) else list(raw)
        return [_normalise_position(p) for p in items]

    def _check_currency_exposure(self, order: GateOrder) -> None:
        """Refuse a new FX entry that would push its base-currency group over the limit."""
        # A measured zero balance is not replaced by the starting balance; the
        # exposure check refuses an unmeasured equity itself.
        equity = self._balance("current_balance", "initial_balance")
        price = order.price
        if price is None:
            meta_price = order.metadata.get("reference_price") if isinstance(order.metadata, dict) else None
            price = meta_price if isinstance(meta_price, int | float) and not isinstance(meta_price, bool) else None

        result = check_new_entry(
            symbol=order.symbol,
            quantity=order.quantity,
            price=price,
            equity=equity,
            positions=self._open_positions_for_exposure(),
        )
        if not result.allowed:
            logger.warning("PRE-TRADE BLOCKED [%s] %s", result.reason_code, result.detail)
            raise TradeBlockedError(
                reason_code=result.reason_code or "CURRENCY_EXPOSURE",
                detail=result.detail,
                checks_failed=["currency_exposure"],
            )

    def _check_open_positions(self) -> None:
        """Block if max open positions limit is reached."""
        rm = self._rm
        config = getattr(rm, "config", None)
        open_positions = getattr(rm, "open_positions", [])
        max_pos = getattr(config, "max_open_positions", 5) if config else 5

        if len(open_positions) >= max_pos:
            detail = f"Open positions {len(open_positions)} >= limit {max_pos}"
            logger.warning("PRE-TRADE BLOCKED [MAX_OPEN_POSITIONS] %s", detail)
            raise TradeBlockedError(
                reason_code="MAX_OPEN_POSITIONS",
                detail=detail,
                checks_failed=["max_open_positions"],
            )

    def _check_validate_trade(self, order: GateOrder) -> None:
        """Delegate to risk manager's validate_trade() if available."""
        rm = self._rm
        if not hasattr(rm, "validate_trade"):
            return

        # validate_trade's size limit is in dollars, so it needs the price the
        # notional is computed from: the order's own, else the same reference
        # mark check 6 uses. None reaches validate_trade only when no mark exists,
        # and validate_trade refuses that.
        price = order.price
        if price is None or price <= 0:
            price = self._reference_price(order.symbol)
        ok, reason = rm.validate_trade(
            symbol=order.symbol,
            size=order.quantity,
            side=order.side,
            price=price,
        )
        if not ok:
            logger.warning("PRE-TRADE BLOCKED [VALIDATE_TRADE] %s", reason)
            raise TradeBlockedError(
                reason_code="VALIDATE_TRADE",
                detail=reason,
                checks_failed=["validate_trade"],
            )

    def _check_risk_per_trade(self, order: GateOrder) -> None:
        """
        Block if the trade's notional risk exceeds _MAX_RISK_PCT_PER_TRADE.

        Risk is defined as: quantity × |entry_price - stop_loss|.
        When stop_loss is absent, risk is approximated as quantity × entry_price
        (full notional), which is conservative.

        This is a hard gate — the trade is blocked, not resized.  The caller
        (TradeExecutor) is responsible for sizing down before reaching the gate.
        """
        max_loss_dollars, balance = self._risk_per_trade_budget()

        # Same defect as `_check_position_size`: this returned early ("no price info —
        # pass") for every market order, which is the only order type whose size is
        # not bounded by a limit price the caller chose.
        entry_price = order.price or 0.0
        if entry_price <= 0:
            entry_price = self._reference_price(order.symbol) or 0.0
        stop_loss = order.stop_loss

        if entry_price > 0 and stop_loss is not None:
            risk_per_unit = abs(entry_price - stop_loss)
            notional_risk = order.quantity * risk_per_unit
        elif entry_price > 0:
            # No SL — treat full notional as risk (conservative)
            notional_risk = order.quantity * entry_price
        else:
            logger.warning(
                "PRE-TRADE BLOCKED [RISK_PER_TRADE_CAP] cannot price %s, so the risk of %s "
                "units is unknown and cannot be capped.",
                order.symbol,
                order.quantity,
            )
            raise TradeBlockedError(
                reason_code="RISK_PER_TRADE_CAP",
                detail=(
                    f"cannot price {order.symbol}: risk per unit is unknown, so no cap can be "
                    "applied. An unpriceable trade is an uncapped trade."
                ),
                checks_failed=["risk_per_trade_cap"],
            )

        if notional_risk > max_loss_dollars:
            detail = (
                f"Notional risk ${notional_risk:.2f} exceeds "
                f"{_MAX_RISK_PCT_PER_TRADE:.1%} cap (${max_loss_dollars:.2f}) "
                f"on equity ${balance:.2f}. "
                f"Reduce size or widen stop."
            )
            logger.warning("PRE-TRADE BLOCKED [RISK_PER_TRADE_CAP] %s", detail)
            raise TradeBlockedError(
                reason_code="RISK_PER_TRADE_CAP",
                detail=detail,
                checks_failed=["risk_per_trade_cap"],
            )

    def _check_loss_streak(self) -> None:
        """
        Block new entries when a loss-streak cooldown is active.

        TradeExecutor sets risk_manager._streak_halted = True when
        STREAK_HALT_LOSSES consecutive losses are detected.  This gate
        reads that flag so the block is enforced even if orders arrive
        through a different code path (e.g. API direct order).
        """
        rm = self._rm
        streak_halted = getattr(rm, "_streak_halted", False)
        if not isinstance(streak_halted, bool):
            streak_halted = False
        if streak_halted:
            streak_losses = getattr(rm, "_streak_loss_count", "?")
            detail = (
                f"Loss-streak circuit breaker active "
                f"({streak_losses} consecutive losses). "
                "Wait for cooldown to expire before placing new entries."
            )
            logger.warning("PRE-TRADE BLOCKED [LOSS_STREAK] %s", detail)
            raise TradeBlockedError(
                reason_code="LOSS_STREAK",
                detail=detail,
                checks_failed=["loss_streak"],
            )
