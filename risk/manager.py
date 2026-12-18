# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
risk/manager.py
================
RiskManager — orchestrator-integrated position sizing and risk control.

Design invariants
-----------------
- Data quality consumed from orchestrator.get_latest_tick().confidence.
  Any trade where orchestrator reports quality below MIN_DATA_QUALITY is
  hard-rejected before sizing even begins.
- News sentiment from orchestrator.get_ml_features() gates position sizing:
  high absolute sentiment → reduced size (uncertainty scaling).
- Macro impact score from orchestrator gates max allowable position size.
- All sizing decisions written to DataLineageStore.
- No broker API called anywhere in this file.
- Kelly criterion with fractional scaling for position sizing.
- Drawdown-adaptive sizing: size scales down as drawdown increases.

Position sizing formula
-----------------------
  base_size   = account_equity * kelly_f * KELLY_FRACTION
  quality_f   = data_quality_confidence
  sentiment_f = 1 - |sentiment_score| * SENT_SCALE
  impact_f    = 1 - impact_score * IMPACT_SCALE
  dd_f        = 1 - (current_dd / MAX_DD) * DD_SCALE
  final_size  = base_size * quality_f * sentiment_f * impact_f * dd_f
  final_size *= vol_f   ONLY when RISK_VOL_TARGETING_ENABLED is true (default off);
                        vol_f = clip(target / forecast, 0, 2.0), risk/vol_targeting.py
  final_size  = clamp(final_size, MIN_SIZE, MAX_SIZE)
"""

from __future__ import annotations

import json
import contextlib
import logging
import math
import os
import secrets
import signal as _signal
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from invariants.enforcement import enforce_pre_trade
from risk import vol_target as _portfolio_vol_target
from risk import vol_targeting as _vol_targeting

if TYPE_CHECKING:
    from risk.drawdown_tracker import DrawdownTracker

UTC = timezone.utc

logger = logging.getLogger(__name__)

# ── risk config (all env-overridable) ─────────────────────────────────────────
# RISK_ACCOUNT_EQUITY takes precedence; fall back to INITIAL_BALANCE so dev
# environments that only set INITIAL_BALANCE don't start with a 90% drawdown.
_ACCOUNT_EQUITY = float(os.getenv("RISK_ACCOUNT_EQUITY") or os.getenv("INITIAL_BALANCE") or "100000")
_MAX_POSITION_PCT = float(os.getenv("RISK_MAX_POSITION_PCT", "0.05"))

# The superadmin emergency risk grant, written by `api/superadmin/nuclear_controls.py` and read
# here — the reading is the whole of the finding `SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED`: the
# key existed, the status page displayed it, and no decision consulted it.

# `risk/` may not import `cache/`: `package_register.toml` records the layering and
# `scripts/ci/gate_package_ownership.py` fails the tree on an unregistered edge, because adding a
# dependency should be a reviewed architectural decision rather than a quiet expansion of the graph.
# So the store arrives from the composition root (`core/startup_factories.py::init_risk_manager`,
# which is allowed to know both), in the same shape this module already uses for
# `add_threshold_listener`: a module-level registry, set once at startup.
_risk_override_provider: Any | None = None


def set_risk_override_provider(provider: Any | None) -> None:
    """Register the zero-arg callable that returns the sync store holding the grant.

    Passing None unregisters, which is what tests do; there is no attempt to make this thread-safe
    or once-only because the startup path is the only writer and it runs before traffic.
    """
    # A deliberate process-wide seam, shaped like the threshold listeners above; this tree's ruff
    # config does not enable the global-statement rule, so no exemption is claimed either.
    global _risk_override_provider
    _risk_override_provider = provider


def risk_override_provider_registered() -> bool:
    """Whether the trade path can currently see the store at all.

    Exposed because "the override is not enforcing anything" has to be answerable from outside the
    class: the status page and the register's probe both need to tell `unwired` from `no grant`.
    """
    return _risk_override_provider is not None


_RISK_OVERRIDE_KEY = "superadmin:nuclear:risk_override"
# A grant longer than this is not an emergency control, it is a new default — and a widened risk
# budget that nobody re-reads is the shape of the control that gets forgotten. A grant asking for
# more is refused rather than silently truncated, because truncating changes what was agreed.
_RISK_OVERRIDE_MAX_HOURS = float(os.getenv("RISK_OVERRIDE_MAX_HOURS", "4"))
_MIN_POSITION_PCT = float(os.getenv("RISK_MIN_POSITION_PCT", "0.001"))


def _vol_targeting_enabled() -> bool:
    """RISK_VOL_TARGETING_ENABLED, read on every sizing call. Default FALSE (owner decision 2026-12-06).

    Only an explicit true/1/yes/on turns it on; anything else — unset, empty,
    or a value nobody meant — leaves sizing exactly as it was.
    """
    return os.getenv("RISK_VOL_TARGETING_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")


# ── Threshold listeners ───────────────────────────────────────────────────────
#: Callables told when the account crosses a risk threshold: the amber early
#: warning (60% of `max_drawdown_pct`) and any halt. The AI assistant's
#: proactive notices listen here (`core.startup_factories.init_ai_risk_notices`).
#:
#: A listener is an OBSERVER of a decision already taken, never part of it: it
#: is called after the state change, every exception it raises is caught and
#: logged here, and nothing it returns is read. A listener cannot delay, alter or
#: prevent a halt.
_THRESHOLD_LISTENERS: list[Any] = []


#: Late-bound hooks for the drift gate, filled by whoever owns the drift source.
#:
#: `risk` may not import `ml` (package_register.toml records `risk`'s imports, and
#: `ml` is not among them — the dependency runs the other way: `ml` may import
#: `risk`). A risk manager that reached into the drift package would invert that.
#:
#: So the source is registered into here instead. This is not a subscription that
#: can be forgotten: an unregistered hook is READ at decision time and reported by
#: name, and `core.startup_factories` registers it on every cold start beside the
#: other ML wiring. If that wiring ever stops running, the log says the drift
#: state is unmeasured rather than pretending the model is fine.
_DRIFT_HOOKS: dict[str, Any] = {}


def register_drift_hooks(
    *,
    detector_source: Any = None,
    serves_symbol: Any = None,
) -> None:
    """Register the drift source the risk manager reads at decision time.

    ``detector_source`` returns the drift detector (or None). ``serves_symbol``
    answers whether a monitored model trades a given instrument, and exists
    because a drift verdict keyed on `xgb_horizon5_v3` must not be attributed to
    an unrelated pair.
    """
    if detector_source is not None:
        _DRIFT_HOOKS["detector"] = detector_source
    if serves_symbol is not None:
        _DRIFT_HOOKS["serves_symbol"] = serves_symbol


def clear_drift_hooks() -> None:
    """Remove the hooks. For tests and for an explicit teardown."""
    _DRIFT_HOOKS.clear()


def add_threshold_listener(listener: Any) -> None:
    """Register `listener(event: dict)`. Idempotent per callable."""
    if listener not in _THRESHOLD_LISTENERS:
        _THRESHOLD_LISTENERS.append(listener)


def remove_threshold_listener(listener: Any) -> None:
    with contextlib.suppress(ValueError):
        _THRESHOLD_LISTENERS.remove(listener)


def _emit_threshold(event: dict[str, Any]) -> None:
    """Tell every listener; a failing listener is logged and skipped."""
    for listener in list(_THRESHOLD_LISTENERS):
        try:
            listener(dict(event))
        except Exception:
            logger.exception("RiskManager: a threshold listener raised; the risk decision stands")


def _executable_lot_ceiling() -> float:
    """The largest lot count the order validator will actually accept.

    Sizing here is expressed in percent-of-equity; ``validation.OrderValidator``
    rejects on an absolute lot count. Read its limit rather than restating the
    number, so the two cannot drift into disagreeing — which is exactly what had
    happened (see the clamp in ``calculate_position_size``).

    ``ORDER_MAX_QTY`` overrides both when set, so an operator raising the ceiling
    raises it in one place. Imported lazily to keep ``risk`` free of an
    import-time dependency on ``validation``.
    """
    env = os.getenv("ORDER_MAX_QTY")
    if env:
        try:
            return float(env)
        except ValueError:
            logger.warning("ORDER_MAX_QTY=%r is not a number — using the validator default", env)
    try:
        from validation import ValidatorConfig

        return float(ValidatorConfig().max_qty)
    except Exception as exc:  # validation unavailable — fail open to the known default
        logger.debug("could not read ValidatorConfig.max_qty (%s) — using 10.0", exc)
        return 10.0


_KELLY_FRACTION = float(os.getenv("RISK_KELLY_FRACTION", "0.25"))
# Cap on the raw Kelly *bankroll fraction*, distinct from _MAX_POSITION_PCT
# which caps the resulting *position notional*. These were previously the same
# constant, so Kelly saturated at 0.05 for any probability above ~0.356 and the
# criterion returned an identical value for every tradable signal — see
# docs/HARDENING_BACKLOG.md S1-06. Half-Kelly (0.5) is the conventional ceiling
# before the separate _KELLY_FRACTION multiplier is applied.
_MAX_KELLY_FRACTION = float(os.getenv("RISK_MAX_KELLY_FRACTION", "0.5"))

# ── Default stop / target geometry ────────────────────────────────────────────
# _compute_stop_take() places the stop at _STOP_ATR_MULT x ATR and the target at
# _TARGET_ATR_MULT x ATR. _DEFAULT_REWARD_RISK is derived from them rather than
# written out a second time, so Kelly's payoff term cannot drift away from the
# stops the manager actually sets — the duplication failure mode from S13-01.
_STOP_ATR_MULT = float(os.getenv("RISK_STOP_ATR_MULT", "1.0"))
_TARGET_ATR_MULT = float(os.getenv("RISK_TARGET_ATR_MULT", "2.0"))
_DEFAULT_REWARD_RISK = _TARGET_ATR_MULT / max(_STOP_ATR_MULT, 1e-9)
# Sentinel for "caller did not supply a confidence" — see calculate_position_size.
_DEFAULT_CONFIDENCE = 0.7
_MAX_DAILY_LOSS_PCT = float(os.getenv("RISK_MAX_DAILY_LOSS_PCT", "0.05"))
_MAX_DRAWDOWN_PCT = float(os.getenv("RISK_MAX_DRAWDOWN_PCT", "0.10"))
_MAX_OPEN_POSITIONS = int(os.getenv("RISK_MAX_OPEN_POSITIONS", "3"))
_MIN_DATA_QUALITY = float(os.getenv("RISK_MIN_DATA_QUALITY", "0.40"))
# Max market-data staleness for a tradable signal (seconds). The pre-trade
# invariant gate only enforces this when the signal carries a timestamp.
_MAX_TICK_STALENESS_S = float(os.getenv("RISK_MAX_TICK_STALENESS_S", "5.0"))
_SENT_SIZE_SCALE = float(os.getenv("RISK_SENT_SIZE_SCALE", "0.40"))
_IMPACT_SIZE_SCALE = float(os.getenv("RISK_IMPACT_SIZE_SCALE", "0.50"))
_DD_SIZE_SCALE = float(os.getenv("RISK_DD_SIZE_SCALE", "0.80"))
_VAR_WINDOW = int(os.getenv("RISK_VAR_WINDOW", "100"))
_VAR_CONFIDENCE = float(os.getenv("RISK_VAR_CONFIDENCE", "0.95"))


# ── Enums ─────────────────────────────────────────────────────────────────────


class RiskLevel:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class PositionSizingResult:
    """
    Result of a position sizing calculation.

    Returned by RiskManager.size_order() and consumed by:
      - execution/hopefx_engine.py  (quantity field)
      - execution/smart_router.py   (quantity field)
      - risk/__init__.py            (re-exported as PositionSize alias)
    """

    symbol: str
    direction: str
    quantity: float  # position size in units (oz for gold)
    notional_usd: float  # USD value of position
    stop_loss_usd: float  # absolute stop loss price
    take_profit_usd: float  # absolute take profit price
    risk_usd: float  # max loss on this trade
    kelly_f: float = 0.0  # raw Kelly fraction used
    quality_f: float = 1.0  # data quality scaling factor
    sentiment_f: float = 1.0  # sentiment scaling factor
    impact_f: float = 1.0  # macro impact scaling factor
    dd_f: float = 1.0  # drawdown scaling factor
    # Volatility-targeting factor actually applied (1.0 when off or on fallback),
    # and what it was computed from: state (off / active / fallback:<reason>),
    # factor, forecast_vol, target_vol, data_age_days, sessions, floor_hits.
    vol_f: float = 1.0
    vol_targeting: dict[str, Any] = field(default_factory=lambda: {"state": "off"})
    lineage_id: str = ""
    # Proof this sizing passed the full risk gate — copied onto the Order so the
    # OMS can refuse any order that never went through risk (No Unauthorized Trade).
    risk_approval_token: str = field(default="", repr=False)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    # Convenience: allow attribute access as .size (legacy callers)
    @property
    def size(self) -> float:
        return self.quantity

    @property
    def lot_size(self) -> float:
        return self.quantity

    # Extended API: .approved and .recommended_size for downstream consumers
    @property
    def approved(self) -> bool:
        """True when the sizing produced a non-zero quantity."""
        return self.quantity > 0

    @property
    def recommended_size(self) -> float:
        """Alias for quantity — the recommended position size in units."""
        return self.quantity

    @property
    def stop_loss_price(self) -> float:
        """Alias for stop_loss_usd — absolute stop-loss price."""
        return self.stop_loss_usd

    @property
    def take_profit_price(self) -> float:
        """Alias for take_profit_usd — absolute take-profit price."""
        return self.take_profit_usd

    @property
    def reason(self) -> str:
        """Human-readable reason for the sizing decision."""
        if self._halt_reason_override:
            return self._halt_reason_override
        if self.quantity <= 0:
            return "position_size_zero"
        return "approved"

    # Internal field for injecting a halt reason into the result.
    # Set by size_order() when trading is halted.
    # init=False: excluded from __init__ so callers cannot accidentally pass it
    # as a positional argument, and so dataclass-generated __init__ signatures
    # remain stable across refactors.
    _halt_reason_override: str = field(default="", repr=False, compare=False, init=False)


@dataclass
class RiskAssessment:
    """
    Full risk assessment for a proposed trade.

    Produced by RiskManager.assess() and consumed by Gatekeeper.
    """

    symbol: str
    direction: str
    approved: bool
    risk_level: str  # RiskLevel constant
    reason: str  # human-readable approval/rejection reason
    sizing: PositionSizingResult | None = None
    #: The measured data quality, or None when nothing measured it. This
    #: defaulted to 1.0 — so an assessment built with the feed down reported
    #: flawless data beside a decision that had nothing to look at. Rule 2: an
    #: unmeasured value is absent, never best case.
    data_quality: float | None = None
    sentiment_score: float = 0.0
    impact_score: float = 0.0
    drawdown_pct: float = 0.0
    daily_dd_pct: float = 0.0
    open_positions: int = 0
    var_95: float = 0.0
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    # Alias: tests and downstream callers use .can_trade
    @property
    def can_trade(self) -> bool:
        return self.approved

    # Alias: .level maps to .risk_level
    @property
    def level(self) -> str:
        return self.risk_level


@dataclass
class RiskCheckResult:
    """
    Generic result for individual risk checks (position size, price tolerance,
    drawdown, correlation, concentration).

    Used by check_position_size(), check_price_tolerance(), check_drawdown(),
    check_correlation_risk(), and check_concentration().
    """

    passed: bool
    risk_level: str = RiskLevel.LOW
    message: str = ""
    value: float = 0.0
    threshold: float = 0.0


@dataclass
class TradeAssessment:
    """
    Lightweight trade-readiness assessment returned by assess_risk().

    Consumed by tests and downstream callers that need a simple
    can_trade / level answer without a full signal object.
    """

    can_trade: bool
    level: str = RiskLevel.LOW
    reason: str = ""
    drawdown: float = 0.0
    daily_dd: float = 0.0
    messages: list[str] = field(default_factory=list)


@dataclass
class RiskConfig:
    """Risk management configuration — mirrors env vars for runtime inspection."""

    max_position_size_pct: float = _MAX_POSITION_PCT
    min_position_size_pct: float = _MIN_POSITION_PCT
    kelly_fraction: float = _KELLY_FRACTION
    max_daily_loss_pct: float = _MAX_DAILY_LOSS_PCT
    max_drawdown_pct: float = _MAX_DRAWDOWN_PCT
    max_open_positions: int = _MAX_OPEN_POSITIONS
    min_data_quality: float = _MIN_DATA_QUALITY
    # Alias accepted at construction time; maps to max_daily_loss_pct.
    daily_loss_limit_pct: float = field(default=-1.0, repr=False)

    # ── Legacy / extended aliases (accepted but mapped to canonical fields) ──
    # These allow callers that use the older API surface to construct RiskConfig
    # without breaking.  All values are normalised in __post_init__.
    max_risk_per_trade: float = field(default=-1.0, repr=False)  # → max_position_size_pct (as %)
    max_position_size: float = field(default=-1.0, repr=False)  # → max_position_size_pct (absolute USD cap)
    max_daily_loss: float = field(default=-1.0, repr=False)  # → max_daily_loss_pct (as %)
    max_drawdown: float = field(default=-1.0, repr=False)  # → max_drawdown_pct (as %)
    default_stop_loss_pct: float = field(default=2.0, repr=False)  # stored as-is for callers
    default_take_profit_pct: float = field(default=4.0, repr=False)  # stored as-is for callers
    min_risk_reward: float = field(default=0.0, repr=False)  # minimum R/R ratio (0 = disabled)

    def __post_init__(self) -> None:
        # If caller passed daily_loss_limit_pct, treat it as max_daily_loss_pct.
        if self.daily_loss_limit_pct >= 0:
            self.max_daily_loss_pct = self.daily_loss_limit_pct
        # Normalise alias to match canonical field so comparisons are consistent.
        self.daily_loss_limit_pct = self.max_daily_loss_pct

        # Legacy percentage aliases (values supplied as whole-number %, e.g. 2.0 = 2%)
        if self.max_risk_per_trade >= 0:
            self.max_position_size_pct = self.max_risk_per_trade / 100.0
        if self.max_daily_loss >= 0:
            self.max_daily_loss_pct = self.max_daily_loss / 100.0
            self.daily_loss_limit_pct = self.max_daily_loss_pct
        if self.max_drawdown >= 0:
            self.max_drawdown_pct = self.max_drawdown / 100.0


@dataclass
class SizedOrder:
    """Output of RiskManager.size_order()."""

    order_id: str
    symbol: str
    direction: str
    quantity: float
    notional_usd: float
    kelly_f: float
    quality_f: float
    sentiment_f: float
    impact_f: float
    dd_f: float
    stop_loss_usd: float
    take_profit_usd: float
    risk_usd: float
    lineage_id: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class RiskState:
    """Mutable risk state — updated on every fill and equity update."""

    account_equity: float
    peak_equity: float
    day_open_equity: float
    open_positions: int = 0
    daily_pnl: float = 0.0
    total_pnl: float = 0.0
    trade_day: tuple = (0, 0, 0)  # (year, month, day) — prevents month-boundary false resets

    @property
    def current_drawdown(self) -> float:
        if self.peak_equity <= 0:
            return 0.0
        return max(0.0, (self.peak_equity - self.account_equity) / self.peak_equity)

    @property
    def daily_drawdown(self) -> float:
        if self.day_open_equity <= 0:
            return 0.0
        return max(0.0, (self.day_open_equity - self.account_equity) / self.day_open_equity)

    def update_equity(self, equity: float) -> None:
        now = datetime.now(UTC)
        today = (now.year, now.month, now.day)
        if today != self.trade_day:
            self.day_open_equity = equity
            self.trade_day = today
        self.account_equity = equity
        self.peak_equity = max(self.peak_equity, equity)


@dataclass
class DrawdownCheckResult:
    """Result of RiskManager.check_drawdown()."""

    passed: bool
    current_drawdown: float  # fraction, e.g. 0.05 = 5 %
    daily_drawdown: float
    max_drawdown_pct: float
    max_daily_loss_pct: float


class _MinimalSignal:
    """
    Lightweight signal adapter used by calculate_position_size().

    Bridges raw parameter calls into the size_order() interface without
    requiring callers to construct a full signal object.
    """

    __slots__ = (
        "confidence",
        "data_quality",
        "direction",
        "features",
        "probability",
        "symbol",
        # POSIX timestamp of the tick this signal was derived from. Without it
        # enforce_pre_trade's freshness check found no timestamp to measure and
        # the 5s staleness budget size_order passes was silently skipped — the
        # "never trade on a stale tick" invariant could not fire at all on the
        # decision-engine path. See docs/HARDENING_BACKLOG.md S5-01.
        "tick_ts",
        "tick_mid",
        "tick_spread",
        # Caller-supplied stop/target, so size_order can measure the trade's
        # real reward:risk instead of synthesising it from confidence (S1-12).
        "stop_loss_price",
        "take_profit_price",
    )

    def __init__(
        self,
        symbol: str,
        direction: str,
        confidence: float,
        probability: float,
        tick_mid: float = 0.0,
        tick_spread: float = 1.0,
        tick_ts: float | None = None,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
        data_quality: float | None = None,
    ) -> None:
        self.symbol = symbol
        self.direction = direction
        self.tick_ts = tick_ts
        self.confidence = confidence
        self.probability = probability
        # None = "the caller did not measure this", NOT "perfect". This was a
        # hardcoded 1.0 that no caller could override, so every
        # calculate_position_size() call — including the live decision engine's
        # — asserted flawless data it had never looked at. size_order() now
        # falls back to the orchestrator and refuses if that cannot measure
        # either. See RiskManager._measured_data_quality.
        self.data_quality = data_quality
        self.features: dict = {}
        self.tick_mid = tick_mid
        self.tick_spread = tick_spread
        self.stop_loss_price = stop_loss_price
        self.take_profit_price = take_profit_price


# ── Rolling correlation calculator ────────────────────────────────────────────


class _RollingCorrelation:
    """Thread-safe rolling pairwise correlation tracker for FX/commodity pairs.

    Stores the last ``window`` mid-prices per symbol and computes the Pearson
    correlation on demand.  Falls back to the static table when fewer than
    ``min_bars`` prices have been recorded for either symbol.
    """

    # Approximate static fallback used when rolling history is insufficient.
    _STATIC: dict[tuple, float] = {
        ("EURUSD", "GBPUSD"): 0.87,
        ("EURUSD", "AUDUSD"): 0.72,
        ("EURUSD", "NZDUSD"): 0.68,
        ("USDJPY", "USDCHF"): 0.75,
        ("GBPUSD", "AUDUSD"): 0.65,
        ("XAUUSD", "AUDUSD"): 0.55,
    }

    def __init__(self, window: int = 100, min_bars: int = 30) -> None:
        self._window = window
        self._min_bars = min_bars
        self._prices: dict[str, deque] = {}
        self._lock = threading.Lock()

    def update(self, symbol: str, price: float) -> None:
        """Record a new mid-price for *symbol*."""
        with self._lock:
            if symbol not in self._prices:
                self._prices[symbol] = deque(maxlen=self._window)
            self._prices[symbol].append(price)

    def get(self, s1: str, s2: str) -> float:
        """Return the rolling Pearson correlation between *s1* and *s2*.

        Falls back to the static table when history is insufficient or the
        pair is unknown.
        """
        with self._lock:
            h1 = self._prices.get(s1)
            h2 = self._prices.get(s2)

        if h1 is not None and h2 is not None and len(h1) >= self._min_bars and len(h2) >= self._min_bars:
            try:
                n = min(len(h1), len(h2))
                a1 = np.array(list(h1)[-n:], dtype=float)
                a2 = np.array(list(h2)[-n:], dtype=float)
                # Pearson correlation of log-returns for stationarity
                r1 = np.nan_to_num(np.diff(np.log(np.clip(a1, 1e-9, None))), nan=0.0)
                r2 = np.nan_to_num(np.diff(np.log(np.clip(a2, 1e-9, None))), nan=0.0)
                if r1.std() == 0 or r2.std() == 0:
                    return 0.0
                return float(np.corrcoef(r1, r2)[0, 1])
            except Exception as _exc:  # non-fatal: fall through to static table
                logger.debug("Live correlation computation failed for %s/%s: %s", s1, s2, _exc)

        # Static fallback
        return self._STATIC.get((s1, s2), self._STATIC.get((s2, s1), 0.0))


# Module-level singleton — updated by RiskManager.update_correlation_prices()
_rolling_corr = _RollingCorrelation()


# Preserve backwards-compatible module-level dict lookup used in tests.
# Delegates to the rolling calculator.
class _CorrelationDict:
    """Backward-compatible mapping that proxies to _rolling_corr."""

    def get(self, key: tuple, default: float = 0.0) -> float:
        if not isinstance(key, tuple) or len(key) != 2:
            return default
        return _rolling_corr.get(key[0], key[1])


_FX_PAIR_CORRELATIONS: _CorrelationDict = _CorrelationDict()


# ── RiskManager ───────────────────────────────────────────────────────────────


class _MappingOrder:
    """A dict order read by key (K2), so ``getattr`` callers see its real fields."""

    _KEYS = {
        "confidence": ("confidence",),
        "probability": ("probability",),
        "stop_loss_price": ("stop_loss_price", "stop_loss"),
        "take_profit_price": ("take_profit_price", "take_profit"),
        "quantity": ("quantity", "units", "size"),
    }
    # Deliberately NOT copied from a dict order: data_quality, features and any
    # tick/price (tick_mid, tick_spread, tick_ts, mid_price, price, spread). A
    # dict arrives on the unauthenticated hopefx:order channel; letting its
    # publisher assert its own data quality or quote would loosen the
    # data-quality gate (it stays "unmeasured" with no orchestrator).

    def __init__(self, order: Any, symbol: str, direction: str) -> None:
        self.symbol = symbol
        self.direction = direction
        for attr, keys in self._KEYS.items():
            for key in keys:
                if order.get(key) is not None:
                    setattr(self, attr, order[key])
                    break


def _read_order(signal: Any) -> tuple[Any, str | None]:
    """Return (signal, None) for an object; a key-reading view of a Mapping, or a refusal.

    K2: a dict has no attributes, so ``getattr(dict, "direction", "long")`` sized
    every dict order as XAU_USD/long. A Mapping must name its symbol and one side
    (``direction``/``side``/``action``, through core.side.normalise_side); a
    missing, unknown or conflicting value is refused, never defaulted.
    """
    from collections.abc import Mapping

    if not isinstance(signal, Mapping):
        return signal, None
    symbol = str(signal.get("symbol") or "").strip()
    sides: set[str] = set()
    bad: str | None = None
    from core.side import UnknownSideError, normalise_side

    for key in ("direction", "side", "action"):
        if signal.get(key) is None:
            continue
        try:
            sides.add(normalise_side(signal[key]))
        except UnknownSideError:
            bad = f"unrecognised {key}={signal[key]!r}"
    placeholder = _MappingOrder(signal, symbol, "")
    if not symbol:
        return placeholder, "no symbol"
    if bad:
        return placeholder, bad
    if not sides:
        return placeholder, "no side (direction/side/action)"
    if len(sides) > 1:
        return placeholder, f"conflicting sides {sorted(sides)}"
    direction = "long" if sides.pop() == "BUY" else "short"
    return _MappingOrder(signal, symbol, direction), None


class RiskManager:
    """
    Orchestrator-integrated risk manager.

    Wiring
    ------
    - Reads data quality from orchestrator.get_latest_tick().confidence
    - Reads sentiment + macro features from orchestrator.get_ml_features()
    - Writes all sizing decisions to lineage_store
    - Never calls any broker for price data

    Usage
    -----
        rm = RiskManager(orchestrator=orchestrator, lineage_store=lineage_store)
        sized = rm.size_order(signal)
        if sized.quantity > 0:
            await router.route_and_execute(...)
    """

    def __init__(
        self,
        config: RiskConfig | None = None,
        orchestrator=None,
        lineage_store=None,
        initial_balance: float | None = None,
        halt_state_file: Any | None = None,
        account_scope: str | None = None,
        daily_bar_provider: Any | None = None,
        vol_target_bar_provider: Any | None = None,
        vol_target_book_provider: Any | None = None,
    ) -> None:
        # Portfolio volatility target (ADR 0072, VOL_TARGET_PAPER_ENABLED, default off):
        # `vol_target_bar_provider(symbol) -> closed D1 bars` and
        # `vol_target_book_provider() -> list[risk.vol_target.BookPosition]`. With the
        # flag on and either source missing, sizing refuses (fail closed, design s.4).
        self._vol_target_bar_provider = vol_target_bar_provider
        self._vol_target_book_provider = vol_target_book_provider
        # Volatility targeting reads CLOSED daily OHLC bars through this callable,
        # `provider(symbol) -> bars` (see risk/vol_targeting.py for the shape). No
        # production construction site passes one yet: with the switch on and no
        # provider, sizing falls back to factor 1.0 and says so at ERROR.
        self._daily_bar_provider = daily_bar_provider
        # D2: a manager scoped to one account (a personal paper account) halts
        # that account only; it never activates the process-wide kill switch.
        self._account_scope = account_scope
        self._orch = orchestrator
        self._lineage = lineage_store
        self._config = config or RiskConfig()
        self._halt_state_file: Path | None = Path(halt_state_file) if halt_state_file is not None else None

        # initial_balance overrides the env-var default when supplied directly
        equity = float(initial_balance) if initial_balance is not None else _ACCOUNT_EQUITY

        self._state = RiskState(
            account_equity=equity,
            peak_equity=equity,
            day_open_equity=equity,
            trade_day=tuple(datetime.now(UTC).timetuple()[:3]),
        )
        self._pnl_history: deque = deque(maxlen=_VAR_WINDOW)
        self._sizing_history: list[dict] = []
        self._halt: bool = False
        self._halt_reason: str = ""

        # CVaR pre-trade gate
        # Stores recent per-trade return fractions (pnl / equity at entry).
        # Limit to 500 observations — enough for stable 95th-percentile CVaR.
        self._returns_history: deque = deque(maxlen=500)
        # Daily CVaR limit as a fraction of equity (0 = disabled).
        self._cvar_daily_limit: float = float(os.getenv("RISK_CVAR_DAILY_LIMIT", "0.02"))
        # Expose _trading_halted as an alias so tests can set it directly.
        self._trading_halted: bool = False

        # Amber warning state — set when drawdown crosses 60% of limit.
        self._amber_warned: bool = False

        # Mutable open-positions list (tests append dicts to rm.open_positions).
        self._open_positions_list: list[Any] = []

        # A confirmed fill whose risk bookkeeping could not be published leaves
        # exposure unknown. This latch is independent from the ordinary
        # drawdown halt: operator resume must not clear reconciliation work.
        self._position_state_unknown: bool = False
        self._position_state_reason: str = ""

        # Lock protecting all mutable state: open_positions, equity, P&L, halt.
        # Must be acquired for any read-modify-write on _state or _halt.
        self._state_lock: threading.Lock = threading.Lock()

        # Precise drawdown tracker (trailing HWM + daily reset)
        self._dd_tracker: DrawdownTracker | None = None
        try:
            from risk.drawdown_tracker import DrawdownTracker

            self._dd_tracker = DrawdownTracker(
                initial_balance=equity,
                max_total_dd_pct=self._config.max_drawdown_pct,
                max_daily_dd_pct=self._config.max_daily_loss_pct,
            )
        except Exception:
            logger.warning("RiskManager: DrawdownTracker init failed — drawdown tracking disabled", exc_info=True)
            self._dd_tracker = None

        # Restore persisted halt state so a restart after a halt does not
        # silently resume trading.
        self._restore_halt_state()
        self._install_signal_handlers()

    # ── Public API ────────────────────────────────────────────────────────────

    # ── Drawdown-level thresholds (fraction of max_drawdown_pct) ─────────────
    _DD_AMBER_FRAC = 0.60  # amber warning threshold
    _DD_HIGH_FRAC = 0.80  # HIGH risk level threshold
    _DD_MED_FRAC = 0.50  # MEDIUM risk level threshold
    _DD_CORR_FRAC = 0.75  # correlation check HIGH threshold
    _DD_CORR_MED = 0.50  # correlation check MEDIUM threshold

    def _signal_symbol(self, signal) -> str:
        return getattr(signal, "symbol", "XAU_USD")

    def _signal_direction(self, signal) -> str:
        return getattr(signal, "direction", "long")

    def _drawdown_risk_level(self) -> str:
        """Map current drawdown fraction to a RiskLevel constant."""
        dd = self._state.current_drawdown
        if dd > _MAX_DRAWDOWN_PCT * self._DD_HIGH_FRAC:
            return RiskLevel.HIGH
        if dd > _MAX_DRAWDOWN_PCT * self._DD_MED_FRAC:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def _rejected_assessment(
        self,
        signal,
        reason: str,
        risk_level: str,
        data_quality: float | None = None,
        sentiment_score: float = 0.0,
        impact_score: float = 0.0,
    ) -> RiskAssessment:
        """Build a rejected RiskAssessment — eliminates repeated kwarg blocks."""
        return RiskAssessment(
            symbol=self._signal_symbol(signal),
            direction=self._signal_direction(signal),
            approved=False,
            risk_level=risk_level,
            reason=reason,
            data_quality=data_quality,
            sentiment_score=sentiment_score,
            impact_score=impact_score,
            drawdown_pct=self._state.current_drawdown * 100,
            daily_dd_pct=self._state.daily_drawdown * 100,
            open_positions=self._state.open_positions,
            var_95=self.value_at_risk(),
        )

    def assess(self, signal) -> RiskAssessment:
        """
        Full risk assessment for a proposed trade signal.

        Returns RiskAssessment with approved=True/False and full context.
        Consumed by Gatekeeper and execution pipeline.
        """
        signal, unreadable = _read_order(signal)
        if unreadable is not None:
            return self._rejected_assessment(
                signal, reason=f"order_unreadable:{unreadable}", risk_level=RiskLevel.CRITICAL
            )
        # The *measured* value, not the reported one. This read
        # _get_data_quality(), whose 1.0 fallback made the gate below unable to
        # fire on an unmeasured feed — the same defect §E12 closed in
        # size_order(), which that phase missed one method over. The trade was
        # still refused (assess() calls size_order(), which does refuse), but
        # the assessment reported reason="zero_size" and data_quality=1.0,
        # naming neither the cause nor the truth.
        data_quality = self._measured_data_quality(signal)
        features = self._get_orchestrator_features(signal)
        sentiment_score = float(features.get("news_sentiment_score", 0.0))
        impact_score = float(features.get("macro_impact_score", 0.0))

        if self._halt:
            return self._rejected_assessment(
                signal,
                reason=f"halted:{self._halt_reason}",
                risk_level=RiskLevel.CRITICAL,
                data_quality=data_quality,
                sentiment_score=sentiment_score,
                impact_score=impact_score,
            )

        if self._state.daily_drawdown >= _MAX_DAILY_LOSS_PCT:
            return self._rejected_assessment(
                signal,
                reason=f"daily_dd:{self._state.daily_drawdown * 100:.2f}%",
                risk_level=RiskLevel.CRITICAL,
                data_quality=data_quality,
            )

        if data_quality is None:
            # `None < _MIN_DATA_QUALITY` is a TypeError, so absence needs its
            # own branch rather than falling into the numeric comparison.
            return self._rejected_assessment(
                signal,
                reason="data_quality:unmeasured",
                risk_level=RiskLevel.HIGH,
                data_quality=None,
                sentiment_score=sentiment_score,
                impact_score=impact_score,
            )

        if data_quality < _MIN_DATA_QUALITY:
            return self._rejected_assessment(
                signal,
                reason=f"data_quality:{data_quality:.3f}",
                risk_level=RiskLevel.HIGH,
                data_quality=data_quality,
                sentiment_score=sentiment_score,
                impact_score=impact_score,
            )

        sizing = self.size_order(signal)
        approved = sizing.quantity > 0

        return RiskAssessment(
            symbol=self._signal_symbol(signal),
            direction=self._signal_direction(signal),
            approved=approved,
            risk_level=self._drawdown_risk_level(),
            reason="approved" if approved else "zero_size",
            sizing=sizing if approved else None,
            data_quality=data_quality,
            sentiment_score=sentiment_score,
            impact_score=impact_score,
            drawdown_pct=self._state.current_drawdown * 100,
            daily_dd_pct=self._state.daily_drawdown * 100,
            open_positions=self._state.open_positions,
            var_95=self.value_at_risk(),
        )

    def _zero_sizing(
        self,
        symbol: str,
        direction: str,
        lineage_id: str,
        reason: str = "",
    ) -> PositionSizingResult:
        """Return a zero-quantity PositionSizingResult and log the rejection reason.

        The reason is also carried on the result via ``_halt_reason_override``,
        so ``result.reason`` names the gate that refused instead of the generic
        ``"position_size_zero"``. It was previously logged only, which meant a
        caller — or an operator reading a lineage record rather than the log —
        could see that sizing refused but not why. ``_zero_sized_with_reason``
        already did this for the calculate_position_size path; this is the same
        treatment for the size_order path.
        """
        if reason:
            logger.warning("RiskManager: zero-size — %s", reason)
            self._record_refusal(symbol, direction, lineage_id, reason)
        result = PositionSizingResult(
            symbol=symbol,
            direction=direction,
            quantity=0.0,
            notional_usd=0.0,
            stop_loss_usd=0.0,
            take_profit_usd=0.0,
            risk_usd=0.0,
            lineage_id=lineage_id,
        )
        if reason:
            result._halt_reason_override = reason
        return result

    def _record_refusal(self, symbol: str, direction: str, lineage_id: str, reason: str) -> None:
        """Put this refusal in the decision ledger (Group 3 Ch 7).

        Refusals are first-class entries there, not absences: a ledger of
        actions taken cannot tell a system that was never asked from one that
        refused, and on this platform the refusals ARE the evidence that
        governance worked. Until now the only record of one was a WARNING line.

        **Recording must never change what this path decides.** A ledger write
        that raised would turn a refusal into a crash — strictly worse than the
        defect it documents — so it is wrapped. Wrapped LOUDLY: `except
        Exception: pass` on a governance path is how F248's alert failures went
        unnoticed for as long as they did. The ledger is a record, not a
        control; losing an entry must not stop the refusal, and must not be
        silent either.
        """
        try:
            from ai.ledger import decisions

            decisions.refuse(
                actor="risk.manager",
                actor_kind="system",
                authority_tier="execute",
                context=f"size a {direction} position in {symbol}",
                options=("size the position", "refuse"),
                by=reason,
                evidence={"symbol": symbol, "direction": direction, "lineage_id": lineage_id},
            )
        except Exception as exc:  # pragma: no cover - exercised by an injected failure
            logger.error(
                "RiskManager: the refusal %r was NOT recorded in the decision ledger: %s. "
                "The trade is still refused; the governance record is missing.",
                reason,
                exc,
            )

    def _compute_stop_take(
        self,
        direction: str,
        mid_price: float,
        atr_proxy: float,
    ) -> tuple:
        """Return (stop_loss_usd, take_profit_usd) for a given direction."""
        sl_dist = atr_proxy * _STOP_ATR_MULT
        tp_dist = atr_proxy * _TARGET_ATR_MULT
        if direction == "long":
            return mid_price - sl_dist, mid_price + tp_dist
        return mid_price + sl_dist, mid_price - tp_dist

    def _default_stop_for(self, direction: Any, entry: float) -> tuple[float | None, str]:
        """``(stop, "")`` from the configured default distance, or ``(None, reason)``.

        Same source as the master control loop's protective stop:
        ``calculate_stop_loss`` reading ``RiskConfig.default_stop_loss_pct``.
        """
        from core.side import UnknownSideError, normalise_side

        try:
            side = normalise_side(direction)
        except UnknownSideError:
            return None, f"direction {direction!r} is not a BUY or a SELL"
        pct = self._config.default_stop_loss_pct
        if isinstance(pct, bool) or not isinstance(pct, int | float) or not math.isfinite(pct) or not 0 < pct < 100:
            return None, f"default_stop_loss_pct {pct!r} is not a usable percentage"
        stop = self.calculate_stop_loss(entry, side)
        if not math.isfinite(stop) or stop <= 0 or (side == "BUY") != (stop < entry):
            return None, f"default stop {stop!r} is not on the protective side of {entry!r}"
        return stop, ""

    @staticmethod
    def _numeric_or_none(v: Any) -> float | None:
        """Return *v* as a float only if it is genuinely a finite int/float.

        ``float()`` alone is too permissive to gate a money decision on: any
        object implementing ``__float__`` passes, and a Mock returns 1.0. See
        S1-12, where that turned a signal carrying no stops into a fabricated
        1:1 reward:risk ratio.
        """
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        f = float(v)
        return f if math.isfinite(f) else None

    @staticmethod
    def _reward_risk_from_prices(
        entry_price: float | None,
        stop_loss: float | None,
        take_profit: float | None,
    ) -> float | None:
        """Reward-to-risk ratio implied by a trade's stop and target (S1-12).

        Returns ``None`` when it cannot be measured — no stop, no target, or a
        stop sitting on the entry (zero risk, undefined ratio). ``None`` means
        "fall back", never "assume something favourable".
        """

        # Require genuine numbers. `float()` alone is too permissive: anything
        # implementing __float__ passes, and a Mock returns 1.0 — which turned a
        # signal carrying no stops at all into a fabricated 1:1 ratio, sizing a
        # trade that should have been refused. Only a real int/float may set the
        # payoff term; everything else falls back.
        def _num(v: Any) -> float | None:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return None
            f = float(v)
            return f if math.isfinite(f) else None

        entry = _num(entry_price)
        sl = _num(stop_loss)
        tp = _num(take_profit)
        if entry is None or sl is None or tp is None:
            return None

        risk = abs(entry - sl)
        reward = abs(tp - entry)

        if not math.isfinite(risk) or not math.isfinite(reward) or risk <= 0.0:
            return None
        return reward / risk

    def notify_position_opened(self, symbol: str) -> None:
        """Called when a new position is opened."""
        with self._state_lock:
            self._state.open_positions += 1
            count = self._state.open_positions
        logger.info("Position opened for %s — open_positions=%d", symbol, count)

    def mark_position_state_unknown(self, reason: str) -> None:
        """Block new entries until broker positions are authoritatively reconciled."""
        reason = str(reason).strip() or "risk position state is unavailable"
        with self._state_lock:
            self._position_state_unknown = True
            self._position_state_reason = reason
        logger.critical("RiskManager: POSITION STATE UNKNOWN — reason=%s", reason)
        self._persist_halt_state()

    def position_state_unknown(self) -> tuple[bool, str]:
        """Return the exposure-state latch and its refusal reason."""
        with self._state_lock:
            return self._position_state_unknown, self._position_state_reason

    def clear_position_state_unknown(self, reconciled_positions: list[Any]) -> None:
        """Apply an authoritative broker snapshot and release the entry block."""
        if not isinstance(reconciled_positions, list):
            raise ValueError("authoritative position reconciliation must be a list")
        with self._state_lock:
            self._open_positions_list = list(reconciled_positions)
            # The reconciled list is authoritative; avoid double counting it
            # through the legacy notification counter.
            self._state.open_positions = 0
            self._position_state_unknown = False
            self._position_state_reason = ""
        self._persist_halt_state()
        logger.warning(
            "RiskManager: position state reconciled — open_positions=%d",
            len(reconciled_positions),
        )

    def notify_position_closed(self, symbol: str) -> None:
        """Called when a position is closed."""
        with self._state_lock:
            self._state.open_positions = max(0, self._state.open_positions - 1)
            count = self._state.open_positions
        logger.info("Position closed for %s — open_positions=%d", symbol, count)

    def risk_override(self) -> dict[str, Any]:
        """The live superadmin risk grant, resolved from the store at decision time.

        Returned shape is always a dict, so a caller never has to branch on `None` and never
        mistakes "absent" for "unreadable":

        * ``{"state": "live", "cap_pct": float, "expires_at": str, "granted_by": str}``
        * ``{"state": "none"}`` — nothing stored;
        * ``{"state": "expired", "expires_at": ...}`` — stored but past its expiry;
        * ``{"state": "unusable", "reason": str}`` — stored, and refused: no parseable expiry, an
          expiry beyond `_RISK_OVERRIDE_MAX_HOURS`, or no positive widening value;
        * ``{"state": "unreachable", "reason": str}`` — the store itself did not answer;
        * ``{"state": "unwired", "reason": "no_provider_registered"}`` — the process never registered
          a store, which is the shape of "the control is silently off" and so gets its own state.

        The reading is a fresh Redis `get` on every call, deliberately: a cached grant is a
        permanent grant with extra steps, and the expiry only means anything if it is checked at
        the moment of the decision. A store failure never widens anything — the ceiling stays where
        the config put it, which is the fail-closed direction for a *risk budget*.

        Units are stated because they are the easy way to be 100× wrong:
        `max_position_size_pct` and `fraction`/`max_risk_fraction` are fractions of equity
        (0.08 = 8%), while `max_risk_pct`/`risk_pct` are percents, divided by 100 here. A key the
        route does not know is not guessed at.
        """
        provider = _risk_override_provider
        if provider is None:
            # Nothing was wired, so nothing is widened. Fail-closed is the safe direction for a risk
            # budget, but it is also a control quietly disabled, which is the defect this finding was —
            # so it is logged, reported as its own state, and asserted by a test that the production
            # composition root registers the provider.
            logger.warning(
                "risk_override: no override provider is registered (see `risk.manager.set_risk_override_provider`), "
                "so a stored grant cannot be honoured and the configured ceiling stands"
            )
            return {"state": "unwired", "reason": "no_provider_registered"}
        try:
            rc = provider()
        except Exception as exc:
            logger.warning("risk_override: the store raised while reading the grant: %s", exc)
            return {"state": "unreachable", "reason": f"{type(exc).__name__}: {exc}"}
        if rc is None:
            # The provider answered, and what it said is "no server". That is not evidence that no
            # grant exists, so it is a different state from `unwired` and a different one from `none`.
            logger.warning("risk_override: no Redis client, so no stored grant can be honoured")
            return {"state": "unreachable", "reason": "no_redis_client"}

        try:
            raw = rc.get(_RISK_OVERRIDE_KEY)
        except Exception as exc:
            logger.warning("risk_override: grant unreadable: %s", exc)
            return {"state": "unreachable", "reason": f"{type(exc).__name__}: {exc}"}
        if raw is None:
            return {"state": "none"}
        try:
            payload = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
        except Exception as exc:
            logger.warning("risk_override: grant holds unreadable JSON: %s", exc)
            return {"state": "unusable", "reason": f"json: {type(exc).__name__}"}
        if not isinstance(payload, dict) or not payload:
            return {"state": "unusable", "reason": "not_an_object"}

        cap = self._override_cap(payload)
        if cap is None:
            logger.warning(
                "risk_override: refused — no usable widening in %s (keys seen: %s)",
                _RISK_OVERRIDE_KEY,
                sorted(payload),
            )
            return {"state": "unusable", "reason": "no_cap", "keys": sorted(payload)}

        expires_raw = payload.get("expires_at")
        if not expires_raw:
            logger.warning(
                "risk_override: refused — the grant carries no `expires_at`, and a permanent "
                "widening of the risk budget is the defect this control exists to avoid"
            )
            return {"state": "unusable", "reason": "no_expiry"}
        try:
            expires = datetime.fromisoformat(str(expires_raw))
        except Exception as exc:
            logger.warning("risk_override: refused — `expires_at` is unparseable (%s): %s", expires_raw, exc)
            return {"state": "unusable", "reason": "bad_expiry"}
        if expires.tzinfo is None:
            # A naive expiry is compared against a naive clock by whoever reads it next, and the
            # two differ by hours on a server set to anything but UTC. Refuse instead of guessing.
            logger.warning("risk_override: refused — `expires_at` carries no offset: %s", expires_raw)
            return {"state": "unusable", "reason": "naive_expiry"}

        now = datetime.now(expires.tzinfo)
        if expires <= now:
            logger.warning("risk_override: grant expired at %s — the configured ceiling is back in force", expires_raw)
            return {
                "state": "expired",
                "expires_at": str(expires_raw),
                "expired_for_hours": round((now - expires).total_seconds() / 3600, 2),
            }
        horizon = (expires - now).total_seconds() / 3600
        if horizon > _RISK_OVERRIDE_MAX_HOURS:
            logger.warning(
                "risk_override: refused — the grant runs %.2f h, beyond the %.2f h emergency window",
                horizon,
                _RISK_OVERRIDE_MAX_HOURS,
            )
            return {"state": "unusable", "reason": "too_long", "hours": round(horizon, 2)}

        return {
            "state": "live",
            "cap_pct": cap,
            "expires_at": str(expires_raw),
            "granted_by": str(payload.get("set_by") or "unknown"),
            "hours_left": round(horizon, 2),
        }

    @staticmethod
    def _override_cap(payload: dict[str, Any]) -> float | None:
        """Resolve the grant's widening to a fraction of equity, or refuse it.

        Percent-valued keys are divided here and nowhere else, so a grant that mixes the two
        (`max_risk_pct: 8` next to `fraction: 0.02`) resolves to the *tighter* value rather than
        the louder one: `min()` over the keys present. Choosing the smaller of two answers is the
        only safe tie-break for a limit.
        """
        candidates: list[float] = []
        for key in ("max_position_size_pct", "fraction", "max_risk_fraction"):
            if key in payload:
                candidates.append(RiskManager._as_fraction(payload.get(key)))
        for key in ("max_risk_pct", "risk_pct"):
            if key in payload:
                as_pct = RiskManager._as_fraction(payload.get(key))
                if as_pct is not None:
                    candidates.append(as_pct / 100.0)
        usable = [c for c in candidates if c is not None and 0.0 < c <= 1.0]
        if not usable:
            return None
        return min(usable)

    @staticmethod
    def _as_fraction(value: Any) -> float | None:
        try:
            out = float(value)
        except (TypeError, ValueError):
            return None
        if not -float("inf") < out < float("inf"):  # NaN and either infinity cannot be a limit
            return None
        return out

    def effective_position_cap_pct(self) -> tuple[float, dict[str, Any] | None]:
        """The per-position ceiling in force: the environment ceiling, tightened by config.

        Returns ``(cap_pct, override)``. `override` is always None: a stored superadmin grant
        changes no ceiling. Owner decision 2026-11-29, taken when the arena lineage was merged:
        `e283a479d` registered the grant's store so that a live grant RAISED this cap above config
        and env, and that behaviour was not carried into the merged branch. This restores what
        `36d87ebb0` did (the grant was read by the status page only). The resolver
        `risk_override()` is kept so the status page can still say what is stored and in what
        state. The callers (`size_order`, both bodies of `check_modify_order`, `get_status`) are
        unchanged: their widening branches only run when this returns an override, so they do
        not run. Re-enabling a widening needs a new owner decision; see
        `SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED` in docs/audit/CORRECTION_REGISTER.md §4.
        """
        return min(_MAX_POSITION_PCT, self._config.max_position_size_pct), None

    def size_order(self, signal, equity_override: float | None = None) -> PositionSizingResult:
        """
        Compute position size for a signal.

        All scaling factors derived from orchestrator data.
        Returns PositionSizingResult with quantity=0 if any hard gate fails.

        ``equity_override`` lets callers (e.g. calculate_position_size) size
        against a supplied equity WITHOUT mutating shared state, which previously
        caused a TOCTOU race where the temporary equity could be read or
        clobbered by a concurrent update_equity/on_close.
        """
        signal, unreadable = _read_order(signal)
        symbol = getattr(signal, "symbol", "XAU_USD")
        direction = getattr(signal, "direction", "long")
        if unreadable is not None:
            return self._zero_sizing(symbol, direction, str(uuid.uuid4()), f"order_unreadable:{unreadable}")
        conf = getattr(signal, "confidence", 0.0)
        prob = getattr(signal, "probability", 0.5)
        order_id = str(uuid.uuid4())
        lineage_id = str(uuid.uuid4())

        # ── Hard gates (early returns) ─────────────────────────────────────
        # Take a single consistent snapshot of all gate inputs under the lock.
        # Reading them piecemeal raced with update_equity(): a sizing call could
        # see halt=False with a sub-limit drawdown an instant before update_equity
        # flipped both, then route an order that should have been blocked.
        with self._state_lock:
            halted = self._halt
            halt_reason = self._halt_reason
            daily_dd = self._state.daily_drawdown
            current_dd = self._state.current_drawdown
            open_pos = self._state.open_positions
            equity = self._state.account_equity if equity_override is None else equity_override

        if halted:
            return self._zero_sizing(symbol, direction, lineage_id, f"halted:{halt_reason}")

        # A NaN or infinite equity poisons every product downstream of it —
        # notional, caps, quantity — and comparisons against NaN are all False,
        # so the caps and minimums below would wave it through and mint an
        # approval token for an unpriceable order. Fail closed here.
        if not math.isfinite(equity):
            return self._zero_sizing(symbol, direction, lineage_id, "equity:non_finite")

        # _halt_trading acquires _state_lock, so it must be called AFTER the
        # snapshot block above (threading.Lock is non-reentrant).
        if daily_dd >= _MAX_DAILY_LOSS_PCT:
            self._halt_trading("daily_drawdown_limit")
            return self._zero_sizing(symbol, direction, lineage_id, "daily_drawdown_limit")

        if current_dd >= _MAX_DRAWDOWN_PCT:
            self._halt_trading("max_drawdown_limit")
            return self._zero_sizing(symbol, direction, lineage_id, "max_drawdown_limit")

        if open_pos >= _MAX_OPEN_POSITIONS:
            return self._zero_sizing(
                symbol,
                direction,
                lineage_id,
                f"max_open_positions:{open_pos}",
            )

        # Gate on the *measured* value, not the reported one: an unmeasured
        # feed must refuse rather than score itself perfect (see
        # _measured_data_quality). This is the condition the gate exists for.
        data_quality = self._measured_data_quality(signal)
        if data_quality is None:
            return self._zero_sizing(symbol, direction, lineage_id, "data_quality:unmeasured")
        if data_quality < _MIN_DATA_QUALITY:
            return self._zero_sizing(
                symbol,
                direction,
                lineage_id,
                f"data_quality:{data_quality:.3f}<{_MIN_DATA_QUALITY}",
            )

        # ── Constitutional invariant gate (feature-flagged, fail-safe) ──────
        # All hard gates have passed; verify the constitutional invariants on the
        # signal before any capital is sized.  In MONITOR mode this only logs; in
        # ENFORCE mode a CONSTITUTIONAL/CRITICAL violation refuses the order.  The
        # facade never raises into this hot path (see invariants.enforcement).
        _inv = enforce_pre_trade(
            signal,
            data_quality=data_quality,
            equity=equity,
            now=datetime.now(UTC).timestamp(),
            max_staleness_s=_MAX_TICK_STALENESS_S,
        )
        if not _inv.allowed:
            return self._zero_sizing(symbol, direction, lineage_id, f"invariant:{_inv.reason}")

        # ── Scaling factors ────────────────────────────────────────────────
        features = self._get_orchestrator_features(signal)
        sentiment_score = float(features.get("news_sentiment_score", 0.0))
        impact_score = float(features.get("macro_impact_score", 0.0))

        quality_f = self._quality_factor(data_quality)
        sentiment_f = self._sentiment_factor(sentiment_score)
        impact_f = self._impact_factor(impact_score)
        dd_f = self._drawdown_factor()
        # Kelly's payoff term must come from the trade's stop and target, not
        # from model confidence (S1-12). Prefer the caller's explicit stops;
        # otherwise use the ratio implied by _compute_stop_take below.
        reward_risk = self._reward_risk_from_prices(
            getattr(signal, "tick_mid", None),
            getattr(signal, "stop_loss_price", None),
            getattr(signal, "take_profit_price", None),
        )
        # Deliberately NOT defaulting to _DEFAULT_REWARD_RISK here. `conf` feeds
        # nothing else in this function, so always supplying a ratio would drop
        # confidence out of sizing altogether and make size insensitive to
        # signal quality — a larger change than S1-12 asks for, and one that
        # wants the backtest comparison the finding calls for. Callers that
        # supply real stops get the correct payoff term; callers that do not
        # keep the legacy confidence proxy unchanged.
        kelly_f = self._kelly(prob, conf, reward_risk=reward_risk)

        # ── Notional size ──────────────────────────────────────────────────
        # `equity` was captured in the locked snapshot above (honors
        # equity_override); do not re-read shared state here.
        base_notional = equity * kelly_f * _KELLY_FRACTION
        final_notional = base_notional * quality_f * sentiment_f * impact_f * dd_f

        # Volatility targeting (owner decision 2026-12-06): one more factor in the
        # chain, BEFORE the position cap and the risk-at-stop cap below, which
        # still bind. Off by default; while off nothing is called and nothing is
        # multiplied, so sizing is byte-for-byte what it was.
        vol_f, vol_details = 1.0, {"state": "off"}
        if _vol_targeting_enabled():
            vol_f, vol_details = self._vol_target_factor(symbol)
            final_notional = final_notional * vol_f

        # Cap first, then decide whether what remains is worth trading.
        #
        # This used to be max(equity * _MIN_POSITION_PCT, ...), which lifted a
        # zeroed notional back up to the minimum: every risk-reducing factor
        # (data quality, sentiment, macro impact, drawdown) could drive the size
        # to zero and the trade still opened at 0.1% of equity. The graduated
        # risk factors could not actually prevent a trade — only the hard gates
        # could. See docs/HARDENING_BACKLOG.md S1-07.
        # Honour the *tighter* of the environment ceiling and the caller's
        # RiskConfig. The clamp previously read only the module global, so a
        # RiskManager built with RiskConfig(max_position_size_pct=0.02) had 5%
        # applied — a limit accepted, stored, reported back by get_limits(), and
        # never enforced. Config may tighten the ceiling, never loosen it.
        # See docs/HARDENING_BACKLOG.md S1-13.
        position_cap_pct, _override = self.effective_position_cap_pct()
        if _override is not None:
            # Said three places, because a widened risk budget that is invisible is the failure
            # this whole control was accused of: the log line for the operator on call, the
            # threshold event for whoever is listening, and the lineage refusal channel below.
            logger.warning(
                "size_order: superadmin risk override in force — position cap widened to %.2f%% "
                "(granted by %s, expires %s, %.2f h left)",
                position_cap_pct * 100,
                _override["granted_by"],
                _override["expires_at"],
                _override["hours_left"],
            )
            _emit_threshold(
                {
                    "event": "risk_override_applied",
                    "decision": "position_cap_widened",
                    "cap_pct": position_cap_pct,
                    "symbol": self._signal_symbol(signal),
                    "granted_by": _override["granted_by"],
                    "expires_at": _override["expires_at"],
                    "measurement_status": "measured",
                }
            )
        final_notional = min(final_notional, equity * position_cap_pct)

        # Cap loss-at-the-stop, not just exposure. Notional is what is on the
        # table; risk is what actually leaves the account if the stop is hit,
        # and with a wide stop a position well inside the notional cap can still
        # lose several times the configured limit. Only applies when the caller
        # supplied a stop — without one there is no distance to size against.
        # See docs/HARDENING_BACKLOG.md S1-14.
        _entry = float(getattr(signal, "tick_mid", 0.0) or 0.0)
        _sl = self._numeric_or_none(getattr(signal, "stop_loss_price", None))
        _caller_sl = _sl
        if _sl is None and math.isfinite(_entry) and _entry > 0:
            # ONE stop distance (owner decision): without a caller stop the stop is
            # the one the master loop attaches, calculate_stop_loss ->
            # RiskConfig.default_stop_loss_pct. An unusable setting or an unknown
            # direction refuses; there is no second source to fall back to.
            _sl, _stop_problem = self._default_stop_for(direction, _entry)
            if _sl is None:
                return self._with_vol(
                    self._zero_sizing(symbol, direction, lineage_id, f"stop:{_stop_problem}"),
                    vol_details,
                )
        if _sl is not None and _entry > 0:
            stop_distance = abs(_entry - _sl)
            if stop_distance > 0:
                max_loss = equity * position_cap_pct
                # loss = (notional / entry) * stop_distance  <=  max_loss
                max_notional_by_risk = max_loss * _entry / stop_distance
                if max_notional_by_risk < final_notional:
                    logger.debug(
                        "size_order: risk-at-stop cap binds for %s — notional "
                        "%.2f -> %.2f (stop_distance=%.4f, max_loss=%.2f)",
                        symbol,
                        final_notional,
                        max_notional_by_risk,
                        stop_distance,
                        max_loss,
                    )
                    final_notional = max_notional_by_risk

        _min_notional = equity * _MIN_POSITION_PCT
        if final_notional < _min_notional:
            return self._with_vol(
                self._zero_sizing(
                    symbol,
                    direction,
                    lineage_id,
                    f"below_min_position:{final_notional:.2f}<{_min_notional:.2f}",
                ),
                vol_details,
            )

        raw_mid = getattr(signal, "tick_mid", 0.0)
        # NaN is not `<= 0` — without the finite check a NaN price sized a NaN
        # quantity, stamped it into a result, and minted an approval token for
        # an order no book can hold. A price that is not a number is no price.
        if not math.isfinite(raw_mid) or raw_mid <= 0:
            # No live price available — block the order rather than size at a
            # stale or hardcoded price.  The execution engine stamps tick_mid
            # from the data layer before calling size_order(); a zero here means
            # the price feed is unavailable and the trade must not proceed.
            logger.warning(
                "size_order: tick_mid missing or zero for %s — returning zero size",
                symbol,
            )
            return self._with_vol(
                self._zero_sizing(symbol, direction, lineage_id, "tick_mid_unavailable"),
                vol_details,
            )
        mid_price = raw_mid
        quantity = final_notional / mid_price
        if not math.isfinite(quantity) or quantity <= 0:
            # The belt behind the gates: an infinite notional, a pathological
            # factor, anything that survives above must not become an order.
            return self._with_vol(
                self._zero_sizing(symbol, direction, lineage_id, "quantity:non_finite"),
                vol_details,
            )

        # ── Stop / TP ──────────────────────────────────────────────────────
        # The stop reported is the stop the size was computed against: the
        # caller's, else the configured default (calculate_stop_loss). This used
        # to be an ATR proxy, max(spread * 10, mid * 0.005) -- about 0.5% at
        # 3,300 -- while the master loop attached 2%, so size and stop disagreed.
        stop_loss_usd = _sl
        stop_distance = abs(mid_price - stop_loss_usd)
        caller_tp = self._numeric_or_none(getattr(signal, "take_profit_price", None))
        if _caller_sl is not None and caller_tp is not None:
            take_profit_usd = caller_tp
        else:
            # Target at the default payoff Kelly assumes, measured from this stop.
            tp_dist = stop_distance * _DEFAULT_REWARD_RISK
            take_profit_usd = mid_price + tp_dist if stop_loss_usd < mid_price else mid_price - tp_dist
        risk_usd = quantity * stop_distance

        # Portfolio volatility target (ADR 0072): the LAST cap, after every gate and
        # every other cap above. It can only lower `quantity`; off by default, and
        # while off nothing is read or called, so sizing is byte-for-byte unchanged.
        if _portfolio_vol_target.enabled():
            capped = self._apply_portfolio_vol_target(symbol, direction, quantity, mid_price, equity)
            if capped.reason is not None:
                return self._with_vol(self._zero_sizing(symbol, direction, lineage_id, capped.reason), vol_details)
            if float(capped.allowed_quantity) < quantity:
                quantity = float(capped.allowed_quantity)
                final_notional = quantity * mid_price
                risk_usd = quantity * stop_distance
            vol_details = {**vol_details, "portfolio_vol_target": capped.as_details()}

        sized = PositionSizingResult(
            symbol=symbol,
            direction=direction,
            quantity=round(quantity, 4),
            notional_usd=round(final_notional, 2),
            kelly_f=round(kelly_f, 4),
            quality_f=round(quality_f, 4),
            sentiment_f=round(sentiment_f, 4),
            impact_f=round(impact_f, 4),
            dd_f=round(dd_f, 4),
            vol_f=vol_f,
            vol_targeting=vol_details,
            stop_loss_usd=round(stop_loss_usd, 4),
            take_profit_usd=round(take_profit_usd, 4),
            risk_usd=round(risk_usd, 2),
            lineage_id=lineage_id,
            # Mint the risk-approval token: this sizing passed every gate above.
            # Downstream order builders copy it onto the Order; the OMS refuses
            # any order lacking it (No Unauthorized Trade).
            risk_approval_token=f"rat-{secrets.token_urlsafe(32)}",
        )

        # Register what this token approves (RISK-AUD-04): symbol, side, quantity
        # and issue time, checked by every enforce_order_authorization call.
        from risk import approval_tokens

        try:
            token_registered = approval_tokens.issue(sized.risk_approval_token, symbol, direction, sized.quantity)
        except Exception as exc:
            logger.error("size_order: approval token registration failed: %s", type(exc).__name__)
            token_registered = False
        if token_registered is not True:
            logger.error("size_order: approval token was not registered for %s %s; refusing sizing", direction, symbol)
            return self._with_vol(
                self._zero_sizing(symbol, direction, lineage_id, "approval_token:registration_failed"),
                vol_details,
            )

        self._sizing_history.append(
            {
                "order_id": order_id,
                "symbol": symbol,
                "direction": direction,
                "quantity": sized.quantity,
                "notional": sized.notional_usd,
                "quality_f": quality_f,
                "sentiment_f": sentiment_f,
                "impact_f": impact_f,
                "dd_f": dd_f,
                "vol_f": vol_f,
                "vol_state": vol_details.get("state"),
                "kelly_f": kelly_f,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )

        self._write_sizing_lineage(sized)

        logger.info(
            "SIZED %s %s qty=%.4f notional=$%.0f kelly=%.3f qual=%.3f sent=%.3f imp=%.3f dd=%.3f "
            "vol=%.3f vol_state=%s vol_fc=%s vol_tgt=%s vol_age_d=%s",
            direction,
            symbol,
            sized.quantity,
            sized.notional_usd,
            kelly_f,
            quality_f,
            sentiment_f,
            impact_f,
            dd_f,
            vol_f,
            vol_details.get("state"),
            vol_details.get("forecast_vol"),
            vol_details.get("target_vol"),
            vol_details.get("data_age_days"),
        )
        return sized

    @staticmethod
    def _with_vol(result: PositionSizingResult, vol_details: dict[str, Any]) -> PositionSizingResult:
        """A refusal reached after the vol factor was computed carries what it was computed from."""
        result.vol_targeting = vol_details
        return result

    def set_vol_target_providers(self, *, bars: Any | None = None, book: Any | None = None) -> None:
        """Wire the D1 bar source and the open-book source the portfolio vol target reads."""
        self._vol_target_bar_provider = bars
        self._vol_target_book_provider = book

    def _apply_portfolio_vol_target(
        self, symbol: str, direction: str, quantity: float, mid_price: float, equity: float
    ) -> _portfolio_vol_target.VolTargetDecision:
        """The reduce-only portfolio volatility cap for an engine-sized order. Never raises.

        Called outside ``_state_lock`` (the providers may do I/O). Any input that
        cannot be measured refuses with a ``vol_target:*`` reason (design s.4).
        """
        vt = _portfolio_vol_target
        requested = Decimal(repr(float(quantity)))
        try:
            config = vt.read_vol_target_config()
            if self._vol_target_bar_provider is None:
                raise vt.VolTargetRefusal("no_bar_provider")
            book_provider = self._vol_target_book_provider
            if book_provider is None:
                # Without a book source the book is measured only when it is known empty.
                with self._state_lock:
                    open_count = self._state.open_positions
                if open_count != 0:
                    raise vt.VolTargetRefusal("book_unmeasured")
                book: list[Any] = []
            else:
                book = list(book_provider())
            symbols = {vt._norm_symbol(symbol)} | {vt._norm_symbol(p.symbol) for p in book}
            bars = {}
            for s in symbols:
                try:
                    bars[s] = self._vol_target_bar_provider(s)
                except Exception as exc:
                    raise vt.VolTargetRefusal(f"bar_provider_error:{type(exc).__name__}") from exc
            decision = vt.evaluate_order(
                symbol=symbol,
                side=direction,
                quantity=requested,
                price=mid_price,
                equity=equity,
                book=book,
                bars_by_symbol=bars,
                config=config,
                now=datetime.now(UTC).timestamp(),
            )
        except vt.VolTargetRefusal as exc:
            decision = vt.VolTargetDecision(requested, Decimal(0), reason=exc.reason)
        except Exception as exc:
            decision = vt.VolTargetDecision(requested, Decimal(0), reason=f"vol_target:error:{type(exc).__name__}")
        if decision.binding != "reducing" and decision.allowed_quantity <= 0 and decision.reason is None:
            decision.reason = "vol_target:below_min_lot"
        vt.record_outcome(decision)
        return decision

    def set_daily_bar_provider(self, provider: Any | None) -> None:
        """Wire (or unwire) the daily-bar source volatility targeting reads."""
        self._daily_bar_provider = provider

    def _vol_target_factor(self, symbol: str) -> tuple[float, dict[str, Any]]:
        """The volatility-targeting factor for ``symbol`` and what it was computed from.

        Only called with RISK_VOL_TARGETING_ENABLED on, and outside ``_state_lock``
        (the provider may do I/O). Never raises and never sizes up on a failure:
        whatever cannot be computed (no provider, provider error, short, stale or
        malformed history, a non-finite or out-of-range factor) gives 1.0 —
        today's sizing — logs at ERROR with the reason, and puts the reason in
        the result's ``vol_targeting["state"]``.
        """
        provider = self._daily_bar_provider
        if provider is None:
            decision = _vol_targeting.VolTargetDecision(state="fallback:no_provider")
        else:
            try:
                bars = provider(symbol)
            except Exception as exc:
                decision = _vol_targeting.VolTargetDecision(state=f"fallback:provider_error:{type(exc).__name__}")
            else:
                try:
                    decision = _vol_targeting.evaluate(bars, now=datetime.now(UTC).timestamp())
                except Exception as exc:  # evaluate() promises not to raise; sizing does not rely on the promise
                    decision = _vol_targeting.VolTargetDecision(state=f"fallback:error:{type(exc).__name__}")

        details = decision.as_details()
        state = str(decision.state)
        factor = decision.factor
        finite = isinstance(factor, (int, float)) and math.isfinite(factor)
        if state == "active" and not (finite and 0.0 <= factor <= _vol_targeting.MAX_FACTOR):
            state = f"fallback:factor_out_of_range:{factor!r}"
        if state != "active":
            if not state.startswith("fallback:"):
                state = f"fallback:{state}"
            # Owner decision: a fallback is today's sizing. Never above 1.0.
            factor = 1.0
            logger.error(
                "size_order: volatility targeting is ON but unavailable for %s — %s; vol factor 1.0 (no size-up)",
                symbol,
                state,
            )
        details["state"] = state
        details["factor"] = float(factor)
        return float(factor), details

    # ── Factor-aware position scaling ─────────────────────────────────────────

    def factor_scale_size(
        self,
        sizing: PositionSizingResult,
        positions: dict[str, float],
        total_pnl: float = 0.0,
        app_state: Any | None = None,
    ) -> PositionSizingResult:
        """
        Apply factor-model-based position scaling to an already-sized order.

        Reduces position size when the portfolio has high systematic factor
        exposure (rates, vol, macro) to avoid doubling up on factor risk.

        Scaling rule
        ------------
        factor_var_ratio = factor_VaR_for_this_symbol / total_portfolio_VaR
        If factor_var_ratio > FACTOR_VAR_LIMIT (default 0.40):
            scale = FACTOR_VAR_LIMIT / factor_var_ratio   (reduce size)
        Else:
            scale = 1.0   (no change)

        Non-blocking: returns sizing unchanged on any error.
        """
        if self._halt or self._trading_halted:
            blocked = PositionSizingResult(
                symbol=sizing.symbol,
                direction=sizing.direction,
                quantity=0.0,
                notional_usd=0.0,
                stop_loss_usd=sizing.stop_loss_usd,
                take_profit_usd=sizing.take_profit_usd,
                risk_usd=0.0,
                risk_approval_token="",
            )
            blocked._halt_reason_override = "halted"
            return blocked

        _FACTOR_VAR_LIMIT = float(os.getenv("RISK_FACTOR_VAR_LIMIT", "0.40"))

        try:
            from core.signal_engine import _get_factor_engine

            engine = _get_factor_engine(app_state)
            if engine is None:
                return sizing

            factor_var = engine.factor_var(positions)
            total_factor_var = sum(factor_var.values())
            symbol_var = factor_var.get(sizing.symbol, 0.0)

            if total_factor_var <= 0 or symbol_var <= 0:
                return sizing

            ratio = symbol_var / total_factor_var
            if ratio > _FACTOR_VAR_LIMIT:
                scale = _FACTOR_VAR_LIMIT / ratio
                new_qty = round(sizing.quantity * scale, 4)
                new_notional = round(sizing.notional_usd * scale, 2)
                logger.info(
                    "RiskManager: factor VaR scale %.3f applied to %s (factor_var_ratio=%.3f > limit=%.2f)",
                    scale,
                    sizing.symbol,
                    ratio,
                    _FACTOR_VAR_LIMIT,
                )
                return PositionSizingResult(
                    symbol=sizing.symbol,
                    direction=sizing.direction,
                    quantity=new_qty,
                    notional_usd=new_notional,
                    kelly_f=sizing.kelly_f,
                    quality_f=sizing.quality_f,
                    sentiment_f=sizing.sentiment_f,
                    impact_f=sizing.impact_f,
                    dd_f=sizing.dd_f * scale,
                    stop_loss_usd=sizing.stop_loss_usd,
                    take_profit_usd=sizing.take_profit_usd,
                    risk_usd=round(sizing.risk_usd * scale, 2),
                    lineage_id=sizing.lineage_id,
                )
        except Exception as exc:
            logger.debug("factor_scale_size failed (non-fatal): %s", exc)

        return sizing

    def get_factor_risk_report(
        self,
        positions: dict[str, float],
        total_pnl: float = 0.0,
        app_state: Any | None = None,
    ) -> dict[str, Any]:
        """
        Return a factor risk report for the current portfolio.

        Includes factor VaR contributions and factor attribution of P&L.
        Returns empty dict when factor engine is unavailable.
        """
        try:
            from core.signal_engine import _get_factor_engine

            engine = _get_factor_engine(app_state)
            if engine is None:
                return {"available": False, "reason": "factor_engine_not_started"}

            attribution = engine.attribute(positions, total_pnl)
            factor_var = engine.factor_var(positions)
            exposures = {sym: exp.to_dict() for sym, exp in engine.exposures.items()}
            return {
                "available": True,
                "attribution": attribution.to_dict(),
                "factor_var": {k: round(v, 2) for k, v in factor_var.items()},
                "exposures": exposures,
                "engine_status": engine.status(),
            }
        except Exception as exc:
            logger.warning("get_factor_risk_report failed: %s", exc, exc_info=True)
            return {"available": False, "reason": "Risk report unavailable — check server logs"}

    # ── Convenience public API (used by tests and downstream callers) ─────────

    @property
    def kill_switch_active(self) -> bool:
        """True when trading has been halted via _halt_trading()."""
        return self._halt

    @property
    def config(self) -> RiskConfig:
        """Public read-only view of the active RiskConfig (tests use rm.config.*)."""
        return self._config

    @property
    def open_positions(self) -> list[Any]:
        """Mutable list proxy for open positions (tests append to rm.open_positions)."""
        return self._open_positions_list

    @open_positions.setter
    def open_positions(self, value: list[Any]) -> None:
        """Replace the open-positions list (used by tests to set up state)."""
        self._open_positions_list = list(value)
        self._state.open_positions = len(self._open_positions_list)

    @property
    def account_equity(self) -> float | None:
        """Read-only account equity from the risk state. None until it is set."""
        equity = getattr(getattr(self, "_state", None), "account_equity", None)
        if isinstance(equity, bool) or not isinstance(equity, (int, float)):
            return None
        return float(equity)

    # ── Direct state attribute proxies (used by tests and monitoring) ─────────

    @property
    def peak_equity(self) -> float:
        return self._state.peak_equity

    @peak_equity.setter
    def peak_equity(self, value: float) -> None:
        self._state.peak_equity = float(value)

    @property
    def daily_starting_equity(self) -> float:
        return self._state.day_open_equity

    @daily_starting_equity.setter
    def daily_starting_equity(self, value: float) -> None:
        self._state.day_open_equity = float(value)

    def calculate_position_size(
        self,
        symbol: str,
        entry_price: float,
        account_balance: float | None = None,
        account_equity: float | None = None,
        direction: str = "long",
        confidence: float = _DEFAULT_CONFIDENCE,
        probability: float = 0.55,
        signal_strength: float = 0.7,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
        volatility: float = 0.0,
        data_quality: float | None = None,
        *,
        price: float | None = None,
        tick_ts: int | None = None,
        existing_positions: list[Any] | None = None,
    ) -> PositionSizingResult:
        """
        Convenience wrapper around size_order() for callers that supply
        raw parameters rather than a signal object.

        Accepts both the legacy (account_balance) and extended
        (account_equity, signal_strength, stop_loss_price, take_profit_price,
        volatility) signatures so that all callers are satisfied.

        ``data_quality`` is the caller's own measurement of the market data
        behind this decision, if it has one. When omitted, sizing uses the
        orchestrator's tick confidence and refuses if that is unavailable.

        ``price`` is accepted as an alias for ``entry_price`` (legacy
        callers). ``tick_ts`` carries the age of the market data this
        signal was derived from, so the pre-trade staleness invariant has
        something to measure. ``existing_positions`` is accepted so
        callers can supply portfolio context; it is recorded for
        portfolio-level exposure checks.

        The signature is explicit — no ``**kwargs`` — so a mis-named
        argument raises ``TypeError`` instead of vanishing silently.
        See docs/HARDENING_BACKLOG.md S1-08.

        Returns a PositionSizingResult with an additional .approved property
        and .recommended_size alias for downstream consumers.
        """
        equity = float(account_equity or account_balance or self._state.account_equity or _ACCOUNT_EQUITY)
        # Prefer the caller's explicit confidence; fall back to signal_strength
        # only when confidence was left at its default.
        #
        # This was `max(confidence, signal_strength)`, which floored every
        # signal at the 0.7 default: the ML gate admits signals from 0.52
        # upward, so any confidence below 0.7 was discarded and replaced by
        # 0.7. Sizing therefore could not distinguish a marginal signal from a
        # strong one. See docs/HARDENING_BACKLOG.md S1-06.
        effective_confidence = float(signal_strength) if confidence == _DEFAULT_CONFIDENCE else float(confidence)

        # Accept ``price`` as an alias for ``entry_price`` (legacy callers)
        effective_entry = float(entry_price) or float(price or 0.0)

        # tick_ts carries the age of the market data this signal was derived
        # from, so the pre-trade staleness invariant has something to measure.
        # Callers that know it should pass it; when absent the check is skipped
        # exactly as before, so this cannot break existing callers.
        sig = _MinimalSignal(
            symbol=symbol,
            direction=direction,
            confidence=effective_confidence,
            probability=probability,
            tick_mid=effective_entry,
            tick_ts=tick_ts,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            # Callers that have measured their data quality (backtests,
            # simulations, replays) can assert it here. Callers that have not
            # leave it None, and size_order() falls back to the orchestrator —
            # refusing outright if that cannot measure it either, rather than
            # assuming perfect data as the old hardcoded 1.0 did.
            data_quality=data_quality,
        )

        # Size against the supplied equity via equity_override — NO mutation of
        # shared state. The previous temp-set/restore pattern raced: a concurrent
        # update_equity/on_close (or a second calculate_position_size) could read
        # or clobber account_equity while it held the temporary value, and the
        # restore could write back a stale equity, corrupting it permanently.
        true_equity = self._state.account_equity
        result = self.size_order(sig, equity_override=equity)

        # Clamp result quantity so an inflated equity argument can't produce a
        # position larger than _MAX_POSITION_PCT of the true account equity.
        if true_equity > 0 and result.quantity > 0 and result.notional_usd > 0:
            max_notional = true_equity * _MAX_POSITION_PCT
            if result.notional_usd > max_notional:
                scale = max_notional / result.notional_usd
                result.quantity = result.quantity * scale
                result.notional_usd = max_notional
                logger.debug(
                    "calculate_position_size: clamped to %.4f qty (equity cap %.0f)",
                    result.quantity,
                    max_notional,
                )

        # Clamp to the absolute lot ceiling the order validator enforces.
        #
        # Every cap above this point is expressed as a *percentage of equity*;
        # validation.OrderValidator rejects on an *absolute lot count*
        # (max_qty, default 10.0). Two different units, never reconciled — so on a
        # large account the percentage sizing legitimately exceeds the lot
        # ceiling and the order is rejected downstream. At $1M equity this
        # produced a recommendation of 10.2564 lots against a maximum of 10.0:
        # the risk engine reported `approved`, and the executor answered
        # "Quantity 10.2564 exceeds maximum 10.0". A correctly sized trade simply
        # did not execute, and nothing in the sizing result said why.
        #
        # Clamping here rather than raising the validator's ceiling: the ceiling
        # is a real safety limit, and reducing a size can never create risk that
        # was not already approved. Read from the same config the validator uses
        # so the two cannot drift apart again.
        max_lots = _executable_lot_ceiling()
        if max_lots > 0 and result.quantity > max_lots:
            _original = result.quantity
            scale = max_lots / result.quantity
            result.quantity = max_lots
            if result.notional_usd > 0:
                result.notional_usd *= scale
            logger.info(
                "calculate_position_size: clamped %.4f -> %.4f lots to stay inside "
                "the order validator's max_qty (%.4f); the unclamped size would "
                "have been rejected at execution",
                _original,
                result.quantity,
                max_lots,
            )

        # Patch stop/take-profit if supplied
        if stop_loss_price is not None:
            result.stop_loss_usd = float(stop_loss_price)
        if take_profit_price is not None:
            result.take_profit_usd = float(take_profit_price)

        return result

    # ── Equity / position updates ─────────────────────────────────────────────

    def on_fill(self, symbol: str, direction: str, quantity: float, fill_price: float) -> None:
        with self._state_lock:
            self._state.open_positions += 1

    def on_close(self, symbol: str, pnl: float) -> None:
        with self._state_lock:
            self._state.open_positions = max(0, self._state.open_positions - 1)
            self._state.daily_pnl += pnl
            self._state.total_pnl += pnl
            self._pnl_history.append(pnl)

    def update_equity(self, equity: float) -> None:
        # Fail CLOSED on an equity reading that cannot be measured (RISKSTATE-001b).
        # NaN defeats every `dd >= limit` comparison and max() would carry it into
        # the peak, so it must never reach the state; it halts instead.
        try:
            valid = equity is not None and math.isfinite(float(equity)) and float(equity) > 0
        except (TypeError, ValueError):
            valid = False
        if not valid:
            logger.critical("RiskManager.update_equity: invalid equity=%r — halting.", equity)
            self._halt_trading(f"invalid_equity:{equity!r}")
            return
        with self._state_lock:
            self._state.update_equity(equity)
        # Keep precise DrawdownTracker in sync (thread-safe internally). Its result
        # is read: a breach it reports halts trading here (only tightens).
        dd_result = None
        if self._dd_tracker is not None:
            dd_result = self._dd_tracker.update(equity=equity)
        # Auto-halt when drawdown limits are breached.
        if not self._halt:
            with self._state_lock:
                dd = self._state.current_drawdown
                daily_dd = self._state.daily_drawdown
            if dd >= self._config.max_drawdown_pct:
                self._halt_trading(f"auto_halt:drawdown={dd * 100:.2f}%>={self._config.max_drawdown_pct * 100:.1f}%")
            elif daily_dd >= self._config.max_daily_loss_pct:
                self._halt_trading(
                    f"auto_halt:daily_loss={daily_dd * 100:.2f}%>={self._config.max_daily_loss_pct * 100:.1f}%"
                )
            else:
                # The amber early warning, on the path production actually
                # takes. It lived only in `_check_circuit_breakers`, which no
                # production code calls — the engine updates equity here — so
                # the 60%-of-limit warning had never fired outside a test.
                # A warning only: it changes no state the gates read.
                self._evaluate_amber(dd)
        # The tracker's own breach verdict, read after the manager's checks so a
        # more specific auto_halt reason is kept when both fire (only tightens).
        if (
            not self._halt
            and dd_result is not None
            and (getattr(dd_result, "total_breach", False) is True or getattr(dd_result, "daily_breach", False) is True)
        ):
            self._halt_trading(
                "drawdown_tracker_breach:"
                f"total={getattr(dd_result, 'total_breach', None)},daily={getattr(dd_result, 'daily_breach', None)}"
            )

    @property
    def current_drawdown(self) -> float:
        """Current drawdown fraction from peak equity (0.0–1.0)."""
        if self._dd_tracker is not None:
            return self._dd_tracker.current_total_dd
        return self._state.current_drawdown

    @current_drawdown.setter
    def current_drawdown(self, value: float) -> None:
        """Force-set drawdown — used by tests to simulate drawdown scenarios.

        Back-calculates the implied equity from peak and adjusts both the
        RiskState and the DrawdownTracker so current_drawdown reads back the
        supplied value.
        """
        peak = self._state.peak_equity
        implied_equity = peak * (1.0 - float(value))
        self._state.account_equity = implied_equity
        if self._dd_tracker is not None:
            hwm = self._dd_tracker._total_hwm
            tracker_equity = hwm * (1.0 - float(value))
            self._dd_tracker._last_equity = tracker_equity
            self._dd_tracker._last_balance = tracker_equity

    def record_partial_fill(self, pnl: float) -> None:
        """Record a partial fill P&L — updates daily realised P&L in DrawdownTracker."""
        self._state.daily_pnl += pnl
        self._state.total_pnl += pnl
        if self._dd_tracker is not None:
            self._dd_tracker.record_fill(pnl=pnl)

    def check_modify_order(
        self,
        current_equity: float,
        new_stop_loss_distance: float,
        lots: float,
        account_balance: float,
        pip_value: float = 10.0,
    ) -> tuple:
        """Validate a modify-order request against the ceiling sizing used.

        Both paths — the tracker's and this class's own — are handed the ONE number
        `size_order` used, `effective_position_cap_pct()`: the environment limit, tightened by
        config (a stored superadmin grant does not widen it; owner decision 2026-11-29). This
        method used to delegate to
        `DrawdownTracker.check_modify` and let that re-read `RISK_MAX_POSITION_SIZE_PCT`
        for itself, so a deployment that configured its ceiling through `RiskConfig` (which is
        how the app wires risk, and which is what `get_limits()` reports back) had a
        modification measured against 5 % while the config said otherwise — and an override
        that widened an open order did not widen a modification at all. The tracker branch is
        the production branch: `__init__` builds a tracker unless that import raises, so
        testing this method with `_dd_tracker = None` proves the fallback and nothing else.

        Returns (allowed: bool, reason: str).
        """
        cap_pct, _override = self.effective_position_cap_pct()
        if _override is not None:
            # Said here as well as in `size_order`, because the operator on call reads whichever
            # refusal comes back and needs to know a grant was in force when it was produced.
            logger.warning(
                "check_modify_order: superadmin risk override in force — ceiling %.2f%% (granted by %s, %.2f h left)",
                cap_pct * 100,
                _override.get("granted_by", "unknown"),
                _override.get("hours_left", -1),
            )
        if self._dd_tracker is not None:
            return self._dd_tracker.check_modify(
                current_equity=current_equity,
                new_stop_loss_distance=new_stop_loss_distance,
                lots=lots,
                account_balance=account_balance,
                pip_value=pip_value,
                max_risk_pct=cap_pct,
            )
        # Fallback: simple notional risk check
        risk_usd = new_stop_loss_distance * lots * pip_value
        risk_pct = risk_usd / account_balance if account_balance > 0 else 0.0
        if risk_pct > cap_pct:
            return (
                False,
                f"risk {risk_pct * 100:.2f}% exceeds limit {cap_pct * 100:.1f}%",
            )
        return (True, "OK")

    def get_drawdown_status(self) -> dict:
        """Return a snapshot of current drawdown state as a plain dict."""
        if self._dd_tracker is not None:
            t = self._dd_tracker
            total_dd = t.current_total_dd
            daily_dd = t.current_daily_dd
            return {
                "total_hwm": t.total_hwm,
                "total_drawdown_pct": total_dd,
                "daily_drawdown_pct": daily_dd,
                "daily_realised_pnl": t.daily_realised_pnl,
                "total_breach": total_dd >= t.max_total_dd_pct,
                "daily_breach": daily_dd >= t.max_daily_dd_pct,
            }
        # Fallback from internal state
        return {
            "total_hwm": self._state.peak_equity,
            "total_drawdown_pct": self._state.current_drawdown,
            "daily_drawdown_pct": self._state.daily_drawdown,
            "daily_realised_pnl": self._state.daily_pnl,
            "total_breach": self._state.current_drawdown >= self._config.max_drawdown_pct,
            "daily_breach": self._state.daily_drawdown >= self._config.max_daily_loss_pct,
        }

    # ── Scaling factors ───────────────────────────────────────────────────────

    def _quality_factor(self, data_quality: float) -> float:
        lo = _MIN_DATA_QUALITY
        hi = 1.0
        if hi <= lo:
            return 1.0
        return 0.5 + 0.5 * (data_quality - lo) / (hi - lo)

    def _sentiment_factor(self, sentiment_score: float) -> float:
        return 1.0 - min(abs(sentiment_score), 1.0) * _SENT_SIZE_SCALE

    def _impact_factor(self, impact_score: float) -> float:
        return 1.0 - min(impact_score, 1.0) * _IMPACT_SIZE_SCALE

    def _drawdown_factor(self) -> float:
        dd = self._state.current_drawdown
        frac = dd / max(_MAX_DRAWDOWN_PCT, 1e-9)
        return max(0.1, 1.0 - frac * _DD_SIZE_SCALE)

    @staticmethod
    def _kelly(
        probability: float,
        confidence: float,
        reward_risk: float | None = None,
    ) -> float:
        """Kelly bankroll fraction for a signal.

        ``reward_risk`` is Kelly's ``b`` — how much the trade wins per unit
        risked, i.e. ``|target - entry| / |entry - stop|``. Pass it whenever the
        stop and target are known.

        It used to be synthesised from the model's confidence
        (``max(0.5, confidence * 3.0)``), which is a different quantity
        entirely. Break-even then moved with the model's certainty instead of
        with the trade's actual stop and target: at ``confidence=0.7``
        (``b=2.1``) any win probability above 0.323 counted as positive edge, on
        2.1:1 odds that nothing verified. Sizing was consequently more
        aggressive than the configured stops justified. See S1-12.

        The confidence proxy is kept only as a fallback for callers that supply
        no stops, so their behaviour is unchanged.

        Bounded by ``_MAX_KELLY_FRACTION`` — a cap on the *bankroll fraction*.
        It was previously bounded by ``_MAX_POSITION_PCT`` (0.05), which is a
        cap on the resulting *position notional*: a unit confusion that made
        this function saturate at its ceiling for any probability above ~0.356
        and therefore return the same value for every tradable signal. Combined
        with a hardcoded probability and a floored confidence, that fixed every
        position at exactly 1.25% of equity. See S1-06.
        """
        p = max(0.01, min(probability, 0.99))
        q = 1.0 - p

        if reward_risk is not None and math.isfinite(reward_risk) and reward_risk > 0.0:
            b = float(reward_risk)
        else:
            # No measurable ratio — legacy confidence proxy.
            b = max(0.5, confidence * 3.0)

        kelly = (p * b - q) / b
        return max(0.0, min(kelly, _MAX_KELLY_FRACTION))

    # ── Orchestrator data access ──────────────────────────────────────────────

    def _measured_data_quality(self, signal) -> float | None:
        """Data quality as actually measured, or ``None`` when it was not.

        The orchestrator's tick confidence is the only real measurement
        available here. ``None`` means every one of these happened:

        * no orchestrator was wired onto this RiskManager
        * ``get_latest_tick()`` raised
        * ``get_latest_tick()`` returned nothing — Redis down, gold feed down,
          or the cached tick too stale to be returned at all

        Callers that gate on this must treat ``None`` as a refusal. Rule 2: an
        unmeasured value is absent, never best case; and for a safety gate,
        absent has to behave like failure. This used to fall back to
        ``getattr(signal, "data_quality", 1.0)``, and ``Signal`` has no such
        field — so a dead feed scored a perfect 1.0 and sailed through the
        ``< RISK_MIN_DATA_QUALITY`` check that exists for exactly that case.
        """
        if self._orch is not None:
            try:
                tick = self._orch.get_latest_tick()
            except Exception as exc:
                # Was debug. A feed this path cannot reach is the exact
                # condition the gate downstream exists for — it should not take
                # debug logging to find out it happened.
                logger.warning("RiskManager: orchestrator tick fetch failed: %s", exc)
            else:
                if tick is not None:
                    # A malformed confidence must not raise out of the sizing
                    # path: fall through to "unmeasured" and let the gate
                    # refuse, rather than crashing the decision loop.
                    try:
                        return float(tick.confidence)
                    except (TypeError, ValueError):
                        logger.warning(
                            "RiskManager: tick confidence is not numeric: %r",
                            getattr(tick, "confidence", None),
                        )
                else:
                    # Debug, not warning: this is called once per gate check
                    # AND once per assess_risk() report, so warning here would
                    # log the same dead feed several times per decision.
                    # _zero_sizing already logs the refusal itself at warning.
                    logger.debug("RiskManager: orchestrator returned no tick for data quality")

        # A caller that *supplies* a value has asserted it — backtests and
        # simulations know their own data quality. A caller that supplies
        # nothing has not, and `getattr(..., 1.0)` turned that silence into a
        # perfect score.
        supplied = getattr(signal, "data_quality", None)
        if supplied is not None:
            try:
                return float(supplied)
            except (TypeError, ValueError):
                logger.warning("RiskManager: signal.data_quality is not numeric: %r", supplied)
        return None

    def _get_data_quality(self, signal) -> float:
        """Data quality for *reporting*, with a best-case fallback.

        ``assess_risk()`` records this into ``RiskAssessment.data_quality``,
        which is typed ``float``, so this keeps its total signature. It is
        deliberately NOT what ``size_order()`` gates on — see
        :meth:`_measured_data_quality`. Narrowing the reported record's shape is
        a separate, wider change than closing the sizing fail-open, and is
        tracked rather than smuggled in alongside it.
        """
        measured = self._measured_data_quality(signal)
        if measured is not None:
            return measured
        return float(getattr(signal, "data_quality", 1.0))

    def _get_orchestrator_features(self, signal) -> dict:
        """Authoritative source: orchestrator ML features."""
        if self._orch is not None:
            try:
                return self._orch.get_ml_features()
            except Exception as exc:
                logger.debug("RiskManager: orchestrator features fetch failed: %s", exc)
        return getattr(signal, "features", {})

    # ── Public orchestrator convenience accessors ─────────────────────────────

    def get_current_gold_price(self) -> float | None:
        """
        Return the current consensus gold mid price from the orchestrator.

        Returns None if the orchestrator is unavailable or no tick exists.
        Used by downstream consumers (execution engine, UI) that need the
        current price alongside risk metrics.
        """
        if self._orch is not None:
            try:
                return self._orch.get_current_gold_price()
            except Exception as exc:
                logger.debug("RiskManager.get_current_gold_price error: %s", exc)
        return None

    def get_macro_impact_score(self) -> float:
        """
        Return the current macro calendar impact score [0, 1].

        Delegates to orchestrator.get_macro_impact_score().
        Returns 0.0 (no impact) when orchestrator is unavailable.
        """
        if self._orch is not None:
            try:
                return self._orch.get_macro_impact_score()
            except Exception as exc:
                logger.debug("RiskManager.get_macro_impact_score error: %s", exc)
        return 0.0

    # ── Halt-state persistence ────────────────────────────────────────────────

    def _persist_halt_state(self) -> None:
        """Write halt state to disk so restarts do not silently resume trading."""
        if self._halt_state_file is None:
            return
        try:
            self._halt_state_file.write_text(
                json.dumps(
                    {
                        "halt": self._halt,
                        "halted": self._halt,  # alias for test compatibility
                        "reason": self._halt_reason,
                        "position_state_unknown": self._position_state_unknown,
                        "position_state_reason": self._position_state_reason,
                        "persisted_at": datetime.now(UTC).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("RiskManager: could not persist halt state: %s", exc)

    def _restore_halt_state(self) -> None:
        """Re-apply halt state from disk on startup."""
        if self._halt_state_file is None or not self._halt_state_file.exists():
            return
        try:
            data = json.loads(self._halt_state_file.read_text(encoding="utf-8"))
            # Accept both "halt" and "halted" keys for forward/backward compat.
            is_halted = data.get("halt") or data.get("halted")
            if is_halted:
                self._halt = True
                self._trading_halted = True
                self._halt_reason = data.get("reason", "restored from halt_state_file")
                logger.critical(
                    "RiskManager: halt restored from %s — reason=%s",
                    self._halt_state_file,
                    self._halt_reason,
                )
            if data.get("position_state_unknown"):
                self._position_state_unknown = True
                self._position_state_reason = data.get(
                    "position_state_reason",
                    "restored from halt_state_file",
                )
                logger.critical(
                    "RiskManager: position state UNKNOWN restored from %s — reason=%s",
                    self._halt_state_file,
                    self._position_state_reason,
                )
        except Exception as exc:
            logger.warning("RiskManager: could not restore halt state: %s", exc)

    def _clear_halt_state(self) -> None:
        """Remove the halt-state file after a successful resume."""
        if self._halt_state_file is None:
            return
        if self._position_state_unknown:
            # Resuming ordinary drawdown trading must not erase an unresolved
            # exposure latch that has to survive a process restart.
            self._persist_halt_state()
            return
        try:
            if self._halt_state_file.exists():
                self._halt_state_file.unlink()
        except OSError as exc:
            logger.warning("RiskManager: could not clear halt state file: %s", exc)

    # ── Halt ──────────────────────────────────────────────────────────────────

    def _halt_trading(self, reason: str, duration_hours: float | None = None) -> None:
        with self._state_lock:
            self._halt = True
            self._trading_halted = True
            self._halt_reason = reason
        logger.critical("RiskManager: TRADING HALTED — reason=%s", reason)
        self._persist_halt_state()
        with self._state_lock:
            dd = self._state.current_drawdown
        _emit_threshold(
            {
                "level": "halt",
                "drawdown_pct": round(dd * 100, 4),
                "limit_pct": round(self._config.max_drawdown_pct * 100, 4),
                "reason": reason,
            }
        )
        if getattr(self, "_account_scope", None):
            logger.critical(
                "RiskManager: account %s halted (%s) -- scoped halt, global kill switch NOT activated",
                self._account_scope,
                reason,
            )
            return
        # Fire the app-level kill switch so all subsystems see the halt.
        try:
            from kill_switch import get_kill_switch

            ks = get_kill_switch()
            if ks is not None and callable(getattr(ks, "activate", None)) and not ks.is_active():
                ks.activate(reason=f"risk_manager:{reason}")
        except Exception as _exc:  # pragma: no cover
            logger.debug("RiskManager: could not fire app kill_switch: %s", _exc)

    def resume_trading(self) -> None:
        """Manual resume — requires explicit operator action."""
        with self._state_lock:
            self._halt = False
            self._trading_halted = False
            self._halt_reason = ""
        self._clear_halt_state()
        logger.warning("RiskManager: trading RESUMED by operator")

    def _resume_trading(self) -> None:
        """Internal alias for resume_trading — used by tests and API layer."""
        self.resume_trading()

    # ── Circuit-breaker / amber-warning ───────────────────────────────────────

    def _check_circuit_breakers(self, current_equity: float) -> None:
        """
        Evaluate drawdown against configured limits and fire amber warning or
        halt trading as appropriate.

        Amber threshold: 60% of max_drawdown_pct.
        Halt threshold:  100% of max_drawdown_pct.
        """
        if self._halt:
            return

        dd = self.current_drawdown
        limit = self._config.max_drawdown_pct

        if dd >= limit:
            self._halt_trading(f"auto_halt:drawdown={dd * 100:.2f}%>={limit * 100:.1f}%")
        else:
            self._evaluate_amber(dd)

    def _evaluate_amber(self, dd: float) -> None:
        """The amber early warning: drawdown at or past 60% of the limit.

        Fires once per excursion, and re-arms when drawdown recovers below
        `_DD_MED_FRAC` (50%) of the limit — so a second excursion warns again,
        and a drawdown hovering at the threshold does not warn on every tick.
        Notifies Telegram (as before) and the threshold listeners (the AI's
        proactive notices). Never halts and never blocks: a warning only.
        """
        limit = self._config.max_drawdown_pct
        amber_threshold = limit * self._DD_AMBER_FRAC
        if self._amber_warned and dd < limit * self._DD_MED_FRAC:
            self._amber_warned = False
            return
        if dd < amber_threshold or self._amber_warned:
            return
        self._amber_warned = True
        msg = (
            f"AMBER drawdown warning: {dd * 100:.2f}%% >= {amber_threshold * 100:.2f}%% "
            f"(60%% of {limit * 100:.1f}%% limit)"
        )
        logger.warning(
            "AMBER drawdown warning: %.2f%% >= %.2f%% (60%% of %.1f%% limit)",
            dd * 100,
            amber_threshold * 100,
            limit * 100,
        )
        try:
            self._send_telegram_alert("⚠️ AMBER WARNING", msg)
        except Exception:
            logger.exception("RiskManager: amber Telegram alert failed")
        _emit_threshold(
            {
                "level": "amber",
                "drawdown_pct": round(dd * 100, 4),
                "limit_pct": round(limit * 100, 4),
                "threshold_pct": round(amber_threshold * 100, 4),
                "reason": "drawdown passed 60% of the limit",
            }
        )

    # ── Kelly / sizing helpers (used by property-based tests) ─────────────────

    def _send_telegram_alert(self, title: str, body: str) -> None:
        """Fire-and-forget Telegram notification via the notifications singleton.

        Failures are swallowed so risk logic is never blocked by a notification
        outage.
        """
        try:
            from core.task_handles import spawn
            from notifications import get_alert_engine

            engine = get_alert_engine()
            if engine is None:
                return
            message = f"{title}: {body}"

            async def _send() -> None:
                await engine.send_alert("warning", message)

            # Post onto a running loop if one exists; otherwise run it now. `spawn` keeps
            # a strong reference while the alert is in flight (the loop's own reference
            # is weak, so a bare `create_task` could be collected before sending) and
            # logs a failed send at ERROR, which the `except` below cannot see.
            spawn(_send(), name="risk_telegram_alert")
        except Exception as exc:  # nosec B110 — notification must never crash risk
            logger.debug("Telegram alert suppressed: %s", exc)

    def _compute_kelly_fraction(self, p: float, b: float) -> float:
        """
        Full-Kelly fraction clamped to [0, config.kelly_fraction].

        f* = (p*b - (1-p)) / b
        """
        raw = (p * b - (1.0 - p)) / b if b > 0 else 0.0
        return float(np.clip(raw, 0.0, self._config.kelly_fraction))

    def _apply_risk_limits(self, pct: float, equity: float) -> float:
        """Clamp position size fraction to [0, max_position_size_pct]."""
        return float(np.clip(pct, 0.0, self._config.max_position_size_pct))

    def _apply_correlation_penalty(
        self,
        symbol: str,
        existing_positions: list[Any],
        base_pct: float,
    ) -> float:
        """
        Apply a correlation penalty that never increases base_pct.

        Currently returns base_pct unchanged (no live correlation data).
        Subclasses or future versions may reduce it based on portfolio overlap.
        """
        return float(np.clip(base_pct, 0.0, base_pct))

    def _make_zero_result(
        self,
        symbol: str,
        direction: str,
        stop_loss_price: float,
        take_profit_price: float,
        reason_str: str,
    ) -> PositionSizingResult:
        """Build a zero-quantity result with a halt-reason override."""
        r = PositionSizingResult(
            symbol=symbol,
            direction=direction,
            quantity=0.0,
            notional_usd=0.0,
            stop_loss_usd=float(stop_loss_price),
            take_profit_usd=float(take_profit_price),
            risk_usd=0.0,
        )
        r._halt_reason_override = reason_str
        return r

    def _calculate_position_size_full(
        self,
        symbol: str,
        signal_strength: float,
        entry_price: float,
        stop_loss_price: float,
        take_profit_price: float,
        account_equity: float,
        volatility: float,
        existing_positions: list[Any],
        data_quality: float | None = None,
    ) -> PositionSizingResult:
        """
        Full position-size calculation with halt, R/R, and sizing checks.

        Returns a zero-quantity PositionSizingResult with a descriptive reason
        when any pre-trade gate rejects the signal.

        ``data_quality`` is threaded through to ``calculate_position_size`` —
        see its docstring. Omitted means "not measured", and sizing then
        depends on the orchestrator rather than assuming perfect data.
        """
        if self._halt or self._trading_halted:
            return self._make_zero_result(
                symbol,
                "long",
                stop_loss_price,
                take_profit_price,
                f"halted:{self._halt_reason}",
            )

        min_rr = getattr(self._config, "min_risk_reward", 0.0)
        if min_rr > 0 and entry_price > 0 and stop_loss_price > 0:
            risk = abs(entry_price - stop_loss_price)
            reward = abs(take_profit_price - entry_price)
            rr = reward / risk if risk > 0 else 0.0
            if rr < min_rr:
                return self._make_zero_result(
                    symbol,
                    "long",
                    stop_loss_price,
                    take_profit_price,
                    f"risk/reward {rr:.2f} too low (min {min_rr:.1f})",
                )

        return self.calculate_position_size(
            symbol=symbol,
            entry_price=entry_price,
            account_equity=account_equity,
            signal_strength=signal_strength,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            volatility=volatility,
            data_quality=data_quality,
        )

    # ── VaR ───────────────────────────────────────────────────────────────────

    def value_at_risk(self) -> float:
        if len(self._pnl_history) < 10:
            return 0.0
        arr = np.array(list(self._pnl_history))
        return float(np.percentile(arr, (1 - _VAR_CONFIDENCE) * 100))

    # ── Signal handlers ───────────────────────────────────────────────────────

    def _install_signal_handlers(self) -> None:
        """Install OS-level signal handlers for graceful shutdown.

        Guards
        ------
        - Skipped entirely in test/CI environments (APP_ENV=test or
          ENVIRONMENT=testing/ci) to prevent SIGTERM handlers from calling
          sys.exit(0) inside pytest, which causes Coverage INTERNALERROR and
          intermittent SystemExit failures across the test suite.
        - Skipped when called from a non-main thread (signal.signal() raises
          ValueError in that case anyway; the try/except below is a safety net).

        Production behaviour
        --------------------
        On SIGTERM or SIGINT the handler calls _halt_trading() to persist the
        halt state to disk and activate the kill switch, then exits cleanly.
        """
        # Determine the current runtime environment from the two env vars used
        # across the codebase (APP_ENV takes precedence over ENVIRONMENT).
        _app_env = os.getenv("APP_ENV", "").lower()
        _environment = os.getenv("ENVIRONMENT", "").lower()

        # Skip signal handler installation in any non-production context.
        # This prevents sys.exit(0) from being called during pytest runs,
        # which would cause Coverage INTERNALERROR and SystemExit failures.
        _non_prod = {"test", "testing", "ci", "development", "dev"}
        if _app_env in _non_prod or _environment in _non_prod:
            logger.debug(
                "RiskManager: skipping signal handler installation in %s environment",
                _app_env or _environment,
            )
            return

        self._previous_signal_handlers = {}
        try:
            for _sig in (_signal.SIGTERM, _signal.SIGINT):
                self._previous_signal_handlers[_sig] = _signal.getsignal(_sig)
                _signal.signal(_sig, self._on_shutdown_signal)
        except (OSError, ValueError):
            ...  # nosec B110

    def _on_shutdown_signal(self, signum, frame) -> None:
        """Halt trading, persist the halt, then let the process exit.

        Order matters (A21 item 4, decided 2026-10-22):
        1. ``_halt_trading`` writes the halt state file and fires the kill switch.
           A restart restores that halt and stays halted until an operator resumes.
        2. The signal is then handed to the shutdown handler that was installed
           before this one (for example uvicorn's graceful stop). If there was none,
           the OS default is restored and the signal is re-delivered, so the
           process exits. Calling ``sys.exit`` from inside the handler is avoided:
           a server loop can swallow ``SystemExit`` and keep serving after the halt.
        """
        sig_name = _signal.Signals(signum).name
        logger.warning("Signal %s received — halting trading.", sig_name)
        self._halt_trading(f"OS_signal:{sig_name}")
        previous = getattr(self, "_previous_signal_handlers", {}).get(signum)
        if callable(previous):
            previous(signum, frame)
            return
        _signal.signal(signum, _signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    # ── Lineage ───────────────────────────────────────────────────────────────

    def _write_sizing_lineage(self, sized: PositionSizingResult) -> None:
        if self._lineage is None:
            return
        try:
            self._lineage.record_signal(
                direction=f"SIZE:{sized.direction}",
                confidence=sized.kelly_f,
                probability=sized.quality_f,
                features_hash=sized.lineage_id[:16],
                model_version=(
                    f"risk:q={sized.quality_f:.2f},s={sized.sentiment_f:.2f},i={sized.impact_f:.2f},d={sized.dd_f:.2f}"
                ),
                lineage_id=sized.lineage_id,
                symbol=sized.symbol,
            )
        except Exception as exc:
            logger.debug("RiskManager lineage write failed: %s", exc)

    # ── Legacy / convenience API (required by tests) ──────────────────────────

    def _blocked_assessment(
        self,
        reason: str,
        level: str,
        dd: float,
        daily_dd: float,
        messages: list[str] | None = None,
    ) -> TradeAssessment:
        """Build a blocked TradeAssessment — eliminates repeated kwarg blocks."""
        return TradeAssessment(
            can_trade=False,
            level=level,
            reason=reason,
            drawdown=dd,
            daily_dd=daily_dd,
            messages=messages or [],
        )

    def assess_risk(
        self,
        account_info: dict[str, Any],
        positions: list[Any],
    ) -> TradeAssessment:
        """
        Lightweight trade-readiness check from raw account info dict.

        Parameters
        ----------
        account_info : dict with keys 'equity' and/or 'balance'
        positions    : list of open positions (used for open-position count)

        Returns TradeAssessment with can_trade, level, reason, drawdown fields.
        """
        equity = float(account_info.get("equity") or account_info.get("balance") or 0.0)

        if equity <= 0:
            return self._blocked_assessment(f"invalid_equity:{equity}", RiskLevel.CRITICAL, 1.0, 1.0)

        self.update_equity(equity)
        dd = self._state.current_drawdown
        daily_dd = self._state.daily_drawdown

        if self._halt:
            return self._blocked_assessment(f"halted:{self._halt_reason}", RiskLevel.CRITICAL, dd, daily_dd)

        if dd >= self._config.max_drawdown_pct:
            return self._blocked_assessment(f"max_drawdown_exceeded:{dd * 100:.2f}%", RiskLevel.CRITICAL, dd, daily_dd)

        if daily_dd >= self._config.max_daily_loss_pct:
            return self._blocked_assessment(f"daily_loss_limit:{daily_dd * 100:.2f}%", RiskLevel.HIGH, dd, daily_dd)

        n_pos = len(positions) if positions else self._state.open_positions
        if n_pos >= self._config.max_open_positions:
            return self._blocked_assessment(
                f"max_positions:{self._config.max_open_positions}",
                RiskLevel.MEDIUM,
                dd,
                daily_dd,
            )

        cvar_ok, cvar_msg = self.check_cvar_pre_trade()
        if not cvar_ok:
            return self._blocked_assessment("cvar_limit_exceeded", RiskLevel.HIGH, dd, daily_dd, [cvar_msg])

        # Drawdown-proportional risk level
        limit = self._config.max_drawdown_pct
        level = RiskLevel.MEDIUM if dd > limit * 0.75 else RiskLevel.LOW

        return TradeAssessment(
            can_trade=True,
            level=level,
            reason="approved",
            drawdown=dd,
            daily_dd=daily_dd,
            messages=[cvar_msg],
        )

    def check_position_size(
        self,
        trade: Any,
        max_pct: float = 0.05,
    ) -> RiskCheckResult:
        """
        FIA 1.1: Validate that a trade's notional size does not exceed max_pct
        of the current account equity.

        Parameters
        ----------
        trade   : object with .size (units) and .entry_price attributes
        max_pct : maximum allowed fraction of equity (e.g. 0.05 = 5%)
        """
        try:
            size = float(getattr(trade, "size", 0) or 0)
            price = float(getattr(trade, "entry_price", 0) or 0)
            # size is treated as the USD notional of the position.
            # For FX positions, size represents the position value in account
            # currency (e.g. size=10,000 means $10,000 notional exposure).
            # entry_price is used only when size is zero (fallback).
            notional = size if size > 0 else (price or 0.0)
            equity = self._state.account_equity or _ACCOUNT_EQUITY
            pct = notional / equity if equity > 0 else 0.0

            if pct > max_pct:
                return RiskCheckResult(
                    passed=False,
                    risk_level=RiskLevel.CRITICAL,
                    message=(
                        f"Position size {pct * 100:.1f}% exceeds limit {max_pct * 100:.1f}% "
                        f"(notional=${notional:,.0f}, equity=${equity:,.0f})"
                    ),
                    value=pct,
                    threshold=max_pct,
                )

            level = RiskLevel.LOW
            if pct > max_pct * 0.80:
                level = RiskLevel.MEDIUM
            return RiskCheckResult(
                passed=True,
                risk_level=level,
                message=f"Position size {pct * 100:.2f}% within limit {max_pct * 100:.1f}%",
                value=pct,
                threshold=max_pct,
            )
        except Exception as exc:
            # Fail CLOSED: a position-size check that errors must block, not pass.
            logger.error("check_position_size error; failing CLOSED: %s", exc)
            return RiskCheckResult(
                passed=False,
                risk_level=RiskLevel.CRITICAL,
                message="check_error: position-size check failed closed",
            )

    def check_price_tolerance(
        self,
        order: Any,
        current_price: float,
        tolerance: float = 0.02,
    ) -> RiskCheckResult:
        """
        FIA 1.3: Validate that the order price is within tolerance of the
        current market price.

        Parameters
        ----------
        order         : dict or object with 'price' key/attribute
        current_price : current market mid price
        tolerance     : maximum allowed deviation as a fraction (e.g. 0.02 = 2%)
        """
        try:
            if isinstance(order, dict):
                order_price = float(order.get("price", current_price))
            else:
                order_price = float(getattr(order, "price", current_price))

            if current_price <= 0:
                return RiskCheckResult(passed=True, message="no_reference_price")

            deviation = abs(order_price - current_price) / current_price

            if deviation > tolerance:
                return RiskCheckResult(
                    passed=False,
                    risk_level=RiskLevel.HIGH,
                    message=(
                        f"Price tolerance exceeded: order={order_price:.5f} "
                        f"market={current_price:.5f} deviation={deviation * 100:.2f}% "
                        f"> tolerance={tolerance * 100:.1f}%"
                    ),
                    value=deviation,
                    threshold=tolerance,
                )

            return RiskCheckResult(
                passed=True,
                risk_level=RiskLevel.LOW,
                message=f"Price within tolerance: deviation={deviation * 100:.3f}%",
                value=deviation,
                threshold=tolerance,
            )
        except Exception as exc:
            # Fail CLOSED: a price-tolerance check that errors must block, not pass.
            logger.error("check_price_tolerance error; failing CLOSED: %s", exc)
            return RiskCheckResult(
                passed=False,
                risk_level=RiskLevel.CRITICAL,
                message="check_error: price-tolerance check failed closed",
            )

    def check_kill_switch(
        self,
        daily_pnl: float,
        account_value: float,
        threshold: float = 0.03,
    ) -> bool:
        """
        FIA 1.5: Activate kill switch if daily loss exceeds threshold.

        Parameters
        ----------
        daily_pnl     : current day's P&L (negative = loss)
        account_value : total account value
        threshold     : loss fraction that triggers halt (e.g. 0.03 = 3%)

        Returns True if kill switch was triggered, False otherwise.
        Sets self.kill_switch_active = True on trigger.
        """
        if account_value <= 0:
            return False
        loss_pct = abs(min(daily_pnl, 0.0)) / account_value
        if loss_pct >= threshold:
            self._halt_trading(f"kill_switch:daily_loss={loss_pct * 100:.2f}%>={threshold * 100:.1f}%")
            return True
        return False

    def _drawdown_from_curve(self, equity_curve: Any) -> float:
        """Compute trailing drawdown from an equity curve list."""
        arr = np.array(equity_curve, dtype=float)
        peak = np.maximum.accumulate(arr)
        dd_series = (peak - arr) / np.where(peak > 0, peak, 1.0)
        return float(dd_series[-1])

    def _drawdown_risk_level_for(self, current_dd: float, limit: float) -> str:
        """Map a drawdown fraction to a RiskLevel relative to a given limit."""
        if current_dd > limit * 0.75:
            return RiskLevel.HIGH
        if current_dd > limit * 0.50:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def check_drawdown(
        self,
        equity_curve: Any | None = None,
        max_dd: float | None = None,
    ) -> RiskCheckResult:
        """
        Validate that the current (or supplied) drawdown does not exceed max_dd.

        Parameters
        ----------
        equity_curve : optional list of equity values; if supplied, computes
                       drawdown from the curve rather than internal state
        max_dd       : maximum allowed drawdown fraction (default: config value)
        """
        limit = max_dd if max_dd is not None else self._config.max_drawdown_pct

        current_dd = (
            self._drawdown_from_curve(equity_curve)
            if equity_curve is not None and len(equity_curve) >= 2
            else self._state.current_drawdown
        )

        if current_dd > limit:
            return RiskCheckResult(
                passed=False,
                risk_level=RiskLevel.CRITICAL,
                message=f"Drawdown {current_dd * 100:.2f}% exceeds limit {limit * 100:.1f}%",
                value=current_dd,
                threshold=limit,
            )

        return RiskCheckResult(
            passed=True,
            risk_level=self._drawdown_risk_level_for(current_dd, limit),
            message=f"Drawdown {current_dd * 100:.2f}% within limit {limit * 100:.1f}%",
            value=current_dd,
            threshold=limit,
        )

    def check_correlation_risk(
        self,
        positions: list[Any],
        max_correlation: float = 0.80,
    ) -> RiskCheckResult:
        """
        Estimate portfolio correlation risk from position symbols.

        Uses the rolling Pearson correlation calculator when sufficient price
        history is available; falls back to the static table otherwise.  Returns
        HIGH risk level when any pair exceeds max_correlation.

        Parameters
        ----------
        positions       : list of Position objects with .symbol attribute
        max_correlation : maximum allowed pairwise correlation
        """
        symbols = [getattr(p, "symbol", "") for p in positions]
        max_found = 0.0
        worst_pair = ("", "")

        for i, s1 in enumerate(symbols):
            for j, s2 in enumerate(symbols):
                if i >= j:
                    continue
                corr = abs(_rolling_corr.get(s1, s2))
                if corr > max_found:
                    max_found = corr
                    worst_pair = (s1, s2)

        level = (
            RiskLevel.HIGH
            if max_found >= max_correlation
            else RiskLevel.MEDIUM
            if max_found >= max_correlation * 0.75
            else RiskLevel.LOW
        )
        msg = (
            f"Max correlation {max_found:.2f} between {worst_pair[0]}/{worst_pair[1]}"
            if worst_pair[0]
            else "No correlated pairs detected"
        )
        return RiskCheckResult(
            passed=max_found < max_correlation,
            risk_level=level,
            message=msg,
            value=max_found,
            threshold=max_correlation,
        )

    def update_correlation_prices(self, symbol: str, price: float) -> None:
        """Feed live mid-prices into the rolling correlation calculator.

        Call this each time a new tick arrives for *symbol*.  The rolling
        Pearson correlation is recomputed lazily on the next
        ``check_correlation_risk()`` call.
        """
        _rolling_corr.update(symbol, price)

    def check_concentration(
        self,
        positions: list[Any],
        account: Any,
        max_single: float = 0.40,
    ) -> RiskCheckResult:
        """
        Validate that no single position exceeds max_single fraction of
        account balance.

        Parameters
        ----------
        positions  : list of Position objects with .market_value attribute
        account    : Account object with .balance attribute
        max_single : maximum allowed single-position concentration
        """
        try:
            balance = float(getattr(account, "balance", 0) or 0)
            if balance <= 0:
                return RiskCheckResult(passed=True, message="no_balance_data")

            worst_sym = ""
            worst_pct = 0.0
            for pos in positions:
                mv = float(getattr(pos, "market_value", 0) or 0)
                pct = mv / balance
                if pct > worst_pct:
                    worst_pct = pct
                    worst_sym = getattr(pos, "symbol", "?")

            if worst_pct > max_single:
                return RiskCheckResult(
                    passed=False,
                    risk_level=RiskLevel.HIGH,
                    message=(
                        f"Concentration risk: {worst_sym} is {worst_pct * 100:.1f}% "
                        f"of account (limit {max_single * 100:.1f}%)"
                    ),
                    value=worst_pct,
                    threshold=max_single,
                )

            return RiskCheckResult(
                passed=True,
                risk_level=RiskLevel.LOW,
                message=f"Max concentration {worst_pct * 100:.1f}% within limit",
                value=worst_pct,
                threshold=max_single,
            )
        except Exception as exc:
            # Fail CLOSED: a concentration check that errors must block, not pass.
            logger.error("check_concentration error; failing CLOSED: %s", exc)
            return RiskCheckResult(
                passed=False,
                risk_level=RiskLevel.CRITICAL,
                message="check_error: concentration check failed closed",
            )

    # ── Diagnostics ───────────────────────────────────────────────────────────

    # ── CVaR pre-trade gate ───────────────────────────────────────────────────

    def _compute_cvar(self, confidence: float = 0.95) -> float:
        """Compute Conditional Value-at-Risk (CVaR / Expected Shortfall).

        Returns the mean of the worst (1-confidence) fraction of returns as a
        positive number (i.e. the expected loss magnitude).
        """
        if len(self._returns_history) < 2:
            return 0.0
        arr = np.array(list(self._returns_history), dtype=float)
        cutoff = np.percentile(arr, (1.0 - confidence) * 100)
        tail = arr[arr <= cutoff]
        if len(tail) == 0:
            return 0.0
        # CVaR (expected shortfall) is a LOSS magnitude. Returns are signed
        # fractions (losses negative), so the shortfall is -mean(tail) only when
        # the worst-case tail is actually a loss. Using abs() was wrong: on a
        # winning streak (all-positive returns) the worst 5% are the smallest
        # GAINS, and abs(mean) of those could exceed the daily limit and falsely
        # block a profitable account. Clamp to 0 when the tail mean is a gain.
        mean_tail = float(np.mean(tail))
        return max(0.0, -mean_tail)

    def check_cvar_pre_trade(self, confidence: float = 0.95) -> tuple:
        """Pre-trade CVaR gate.  Returns (allowed: bool, reason: str).

        Rules
        -----
        - If trading is halted, block immediately.
        - If _cvar_daily_limit == 0, gate is disabled → always pass.
        - Fewer than 10 observations → insufficient history → pass.
        - CVaR > _cvar_daily_limit → block.
        """
        # Check halt flag (supports both _halt and _trading_halted)
        if self._halt or getattr(self, "_trading_halted", False):
            reason = self._halt_reason or getattr(self, "_halt_reason", "halted")
            return (False, f"trading halted: {reason}")

        if self._cvar_daily_limit <= 0.0:
            return (True, "CVaR gate disabled")

        if len(self._returns_history) < 10:
            return (
                True,
                f"Insufficient history ({len(self._returns_history)} obs) for CVaR",
            )

        cvar = self._compute_cvar(confidence=confidence)
        if cvar > self._cvar_daily_limit:
            return (
                False,
                f"Pre-trade CVaR check failed: CVaR={cvar:.4f} exceeds limit {self._cvar_daily_limit:.4f}",
            )
        return (True, f"CVaR={cvar:.4f} within limit {self._cvar_daily_limit:.4f}")

    def record_return(self, pnl: float, equity_at_entry: float) -> None:
        """Record a completed trade return for CVaR tracking."""
        if equity_at_entry > 0:
            self._returns_history.append(pnl / equity_at_entry)

    def metrics(self) -> dict[str, Any]:
        return {
            "account_equity": round(self._state.account_equity, 2),
            "peak_equity": round(self._state.peak_equity, 2),
            "current_drawdown": round(self._state.current_drawdown * 100, 3),
            "daily_drawdown": round(self._state.daily_drawdown * 100, 3),
            "daily_pnl": round(self._state.daily_pnl, 2),
            "total_pnl": round(self._state.total_pnl, 2),
            "open_positions": self._state.open_positions,
            "var_95": round(self.value_at_risk(), 2),
            "halt": self._halt,
            "halt_reason": self._halt_reason,
        }

    # ── Extended API (used by test_risk_notification_extended.py) ─────────────

    # ── Balance / equity proxies ──────────────────────────────────────────────

    @property
    def current_balance(self) -> float:
        """Current account equity (alias used by legacy callers)."""
        return self._state.account_equity

    @current_balance.setter
    def current_balance(self, value: float) -> None:
        self._state.account_equity = float(value)

    @property
    def peak_balance(self) -> float:
        """All-time peak equity (alias used by legacy callers)."""
        return self._state.peak_equity

    @peak_balance.setter
    def peak_balance(self, value: float) -> None:
        self._state.peak_equity = float(value)
        if self._dd_tracker is not None:
            self._dd_tracker._total_hwm = float(value)

    @property
    def daily_pnl(self) -> float:
        return self._state.daily_pnl

    @daily_pnl.setter
    def daily_pnl(self, value: float) -> None:
        self._state.daily_pnl = float(value)

    @property
    def daily_trades(self) -> int:
        return getattr(self, "_daily_trades", 0)

    @daily_trades.setter
    def daily_trades(self, value: int) -> None:
        self._daily_trades = int(value)

    # ── Position registry ─────────────────────────────────────────────────────

    def register_position(self, position: dict[str, Any]) -> None:
        """Register an open position in the internal list."""
        with self._state_lock:
            self._open_positions_list.append(position)
            self._state.open_positions = len(self._open_positions_list)

    def close_position(self, position_id: str, pnl: float = 0.0) -> None:
        """Remove a position by id and record its P&L."""
        with self._state_lock:
            self._open_positions_list = [p for p in self._open_positions_list if p.get("id") != position_id]
            self._state.open_positions = len(self._open_positions_list)
            self._state.daily_pnl += pnl
            self._state.total_pnl += pnl
            self._state.account_equity += pnl
            self._state.peak_equity = max(self._state.peak_equity, self._state.account_equity)
            if self._dd_tracker is not None:
                self._dd_tracker.update(equity=self._state.account_equity)

    def _resolve_kill_switch(self):
        """The global kill switch object, or None when there is none.

        Looks at the app first because `_halt_trading` fires that one, so the
        two directions agree on which switch they mean; falls back to the module
        singleton for a process that never built the FastAPI app.
        """
        # Never import app.py from a risk decision: app import performs startup
        # validation and may terminate a bare worker/test process. Reuse its
        # switch only when the application is already loaded; otherwise use the
        # module singleton.
        import sys

        _app = sys.modules.get("app")
        if _app is not None:
            switch = getattr(_app, "kill_switch", None)
            if switch is not None:
                return switch
        try:
            from kill_switch import kill_switch as switch

            return switch
        except Exception as exc:
            logger.error("RiskManager: kill switch unresolvable (%s)", exc)
            return None

    def _kill_switch_refusal(self) -> str | None:
        """A reason to refuse, or None when the switch is clear.

        A **read at decision time**, deliberately, rather than a callback that
        halts the manager when the switch fires. `KillSwitch.register_callback`
        already exists for that and has zero production registrants — a
        subscription nobody made is the failure mode this repository keeps
        producing. A read cannot be forgotten.

        Unreadable counts as engaged. "I cannot tell whether trading is halted"
        must never resolve to "trade".
        """
        switch = self._resolve_kill_switch()
        if switch is None:
            return "kill_switch:unresolvable"
        try:
            if switch.is_active():
                reason = getattr(switch, "reason", "") or "active"
                return f"kill_switch:{reason}"
        except Exception as exc:
            logger.error("RiskManager: could not read the kill switch (%s); refusing the trade", exc)
            return f"kill_switch:unreadable:{exc}"
        return None

    #: Drift states that mean "checked, and the model no longer matches".
    _DRIFT_MEASURED_BAD = frozenset({"drift_detected"})

    #: Drift states that mean "checked, and it matches".
    _DRIFT_MEASURED_GOOD = frozenset({"stable"})

    @staticmethod
    def _is_live_routing() -> bool:
        """Whether this process would route an order to a real-money venue.

        Owner decision OD-04 (2026-11-14): the unmeasured-drift policy differs by
        destination, so the refusal must know the destination. The test is about
        *where an order would go*, not about which broker class is wired: a paper
        account at a live venue is still paper money, and `FEATURE_LIVE_TRADING`
        being absent for a real-money account is the configuration error
        `core.live_trading_gate` already blocks earlier. So the only state that
        permits the relaxed policy is one that positively says "paper".

        Fails CLOSED: anything unreadable is treated as live.
        """
        try:
            import os

            if os.getenv("FEATURE_LIVE_TRADING", "false").strip().lower() == "true":
                return True
            broker = os.getenv("BROKER_TYPE", "paper").strip().lower()
            if broker not in ("paper", ""):
                return True
            env_raw = os.getenv("OANDA_ENVIRONMENT", "").strip().lower()
            if env_raw == "live":
                return True
            practice = os.getenv("OANDA_PRACTICE", "").strip().lower()
            if practice in ("false", "0", "no", "off"):
                return True
            return os.getenv("TRADING_MODE", "").strip().lower() == "live"
        except Exception:
            return True

    def _drift_refusal(self, symbol: str) -> str | None:
        """A reason to refuse because the model behind *symbol* has drifted, or None.

        Drift was measured and reported — `ml/drift_detector` tracks every
        monitored model and `/superadmin` shows the states — and then nothing
        consumed it. A model whose live output has measurably stopped matching
        the distribution it was validated on kept producing signals at full size,
        which is the case this gate exists for: the numbers were visible and the
        trading did not change.

        Policy (owner decision OD-04, 2026-11-14), which differs by destination
        because "we could not check" and "we checked and it is broken" are
        different facts and only the second is evidence of a problem:

        * ``drift_detected`` -> refuse EVERYWHERE. The reference exists, the live
          window is large enough to test, and the test says the model no longer
          matches. Paper losses are how the next mistake gets paid for cheaply;
          continuing to trade a model you know has broken spends that budget on
          something you were already told about.
        * unmeasured — ``warming_up`` / ``reference_insufficient`` /
          ``not_monitored`` / ``unmeasured``, no source registered, the source
          raising, the detector missing, the report unreadable, or a state this
          code does not recognise -> **refuse for LIVE**, **allow for PAPER**
          with an explicit warning. Live money must not be staked on a model
          whose behaviour is currently unknown; paper is exactly where an
          unmeasured model should be accumulating the window that will measure
          it. The warning is not decoration: it is the only signal that a
          strategy is running unverified.

        This REPLACES the previous "allow on unknown everywhere" policy for the
        live path. That policy was defensible while there was no live path; the
        moment one exists, "unknown" and "verified fine" must not be the same
        answer at the point of order.

        An unrecognised *status string* is treated as unmeasured rather than as
        stable. The previous code spelled out four statuses it considered fine
        and let everything else through by falling off the end of the function —
        so a detector that grew a fifth state would have had it silently treated
        as healthy. Enumerating the safe cases and defaulting to refuse-on-live
        inverts that.

        A **read at decision time**, like the kill switch: no callback to
        register, so no subscription that can be forgotten.
        """
        try:
            live = self._is_live_routing()
        except Exception as exc:
            # Deciding whether an order is live must never be the thing that
            # crashes the order path. Fail closed: treat it as live.
            logger.error(
                "RiskManager: could not determine whether this process routes live (%s); "
                "treating it as live and refusing on unmeasured drift.",
                exc,
            )
            live = True

        def _unmeasured(detail: str) -> str | None:
            """Why an unmeasured state does or does not refuse."""
            if not live:
                logger.warning(
                    "RiskManager: %s for %s — PAPER trading continues on an UNMEASURED "
                    "drift state. This is a missing measurement, not a detected "
                    "problem, but it is not a clean bill of health either.",
                    detail,
                    symbol,
                )
                return None
            logger.error(
                "RiskManager: %s for %s — refusing the order because this process "
                "could route to a real-money venue and the model's drift state is "
                "UNMEASURED (OD-04: paper allowed, live blocked).",
                detail,
                symbol,
            )
            return f"model_drift_unmeasured:{symbol}"

        source = _DRIFT_HOOKS.get("detector")
        if source is None:
            return _unmeasured("no drift source is registered (`core.startup_factories` registers it)")
        try:
            detector = source()
        except Exception as exc:
            return _unmeasured(f"the drift source raised ({exc})")
        if detector is None:
            return _unmeasured("the drift source produced no detector")

        # Which tracker speaks for this symbol? The drift detector keys models,
        # not instruments, so any monitored model that trades this symbol is
        # taken to describe it. When none matches, there is nothing measured
        # about this symbol and the answer is "no refusal", not "unknown symbol".
        models: list[str] = []

        def _canonical(value: str) -> str:
            """Letters and digits only, upper-cased: `XAU_USD` -> `XAUUSD`."""
            return "".join(c for c in str(value).upper() if c.isascii() and c.isalnum())

        try:
            report = detector.get_all_drift()
            for row in report.get("drift_reports") or []:
                name = str(row.get("model") or "")
                if not name:
                    continue
                # `XAU_USD` vs `xgb_horizon5_v3`: the gold models are named
                # after the task, not the pair, so a pure substring test
                # would miss every one of them. Fall back to the registry to
                # decide whether the model actually serves this symbol.
                if (
                    symbol
                    and _canonical(symbol) not in _canonical(name)
                    and not self._model_serves_symbol(name, symbol)
                ):
                    continue
                models.append(name)
        except Exception as exc:
            return _unmeasured(f"the drift states could not be read ({exc})")

        if not models:
            # No tracker describes this symbol. That is an absent measurement, not
            # a clean one: nothing about this symbol has been checked.
            return _unmeasured("no drift report covers this symbol")

        drifted: list[str] = []
        unmeasured: list[str] = []
        for name in models:
            try:
                row = detector.get_drift_report(name) or {}
            except Exception as exc:
                unmeasured.append(f"{name}:unreadable({exc})")
                continue
            status = str(row.get("status") or "").strip().lower()
            if status in self._DRIFT_MEASURED_BAD:
                drifted.append(name)
            elif status not in self._DRIFT_MEASURED_GOOD:
                # warming_up / reference_insufficient / not_monitored /
                # unmeasured / an unrecognised string. Not evidence of health.
                unmeasured.append(f"{name}:{status or 'no_status'}")

        # A detected drift is a stronger statement than a missing measurement, so
        # it wins when both are present: report the thing we actually know.
        if drifted:
            return f"model_drift:{','.join(sorted(drifted))}"
        if unmeasured:
            return _unmeasured(f"drift unmeasured for {','.join(sorted(unmeasured))}")
        return None

    @staticmethod
    def _model_serves_symbol(model: str, symbol: str) -> bool:
        """Whether the registry says *model* trades *symbol*.

        Used only to attribute a drift verdict to an instrument. An unregistered
        model (a tracker with no registry entry) is not attributed — it cannot be
        tied to this order, and guessing would refuse trades for a model that has
        nothing to do with them.
        """
        serves = _DRIFT_HOOKS.get("serves_symbol")
        if serves is None:
            return False
        try:
            return bool(serves(model, symbol))
        except Exception:
            return False

    def validate_trade(
        self,
        symbol: str,
        quantity: float = 0.0,
        direction: str = "buy",
        *,
        size: float | None = None,
        side: str | None = None,
        price: float | None = None,
    ) -> tuple[bool, str]:
        """Return (allowed, reason) for a proposed trade.

        Accepts both ``quantity``/``direction`` and ``size``/``side`` kwargs
        for backwards compatibility.

        ``price`` (keyword-only) is the entry or reference price the caller
        already holds. The size limit is a DOLLAR limit, so it is compared with
        the notional ``quantity * price``; it used to be compared with the unit
        count, which let 8 units of XAU_USD (~26,400 notional) through a 5,000
        limit. Without a finite positive price the trade is refused: an
        unpriceable order is an unbounded one.

        Checks halt state, open-position count (including _open_positions_list),
        size limit, and daily loss limit.
        """
        qty = size if size is not None else quantity

        # The GLOBAL switch first. _halt below is this manager's own halt, and
        # the two are not the same thing: _halt_trading fires the global switch,
        # but a switch engaged by an operator, by the Redis latch, by the K8s
        # configmap or by a broker's cancel-on-disconnect never set _halt. That
        # direction had no wiring at all, so validate_trade answered "approved"
        # with the kill switch active — measured, not inferred.
        kill_switch_reason = self._kill_switch_refusal()
        if kill_switch_reason:
            return False, kill_switch_reason

        if self._halt or self._trading_halted:
            return False, f"halted:{self._halt_reason}"

        # A model whose live distribution has measurably drifted stops being a
        # source of sized orders. Read here, at the one choke point every order
        # passes through, so no caller can bypass it.
        drift_reason = self._drift_refusal(symbol)
        if drift_reason:
            return False, drift_reason

        n_open = len(self._open_positions_list) + self._state.open_positions
        if n_open >= self._config.max_open_positions:
            return False, f"max_positions:{self._config.max_open_positions}"

        if isinstance(qty, bool) or not isinstance(qty, int | float) or not math.isfinite(qty):
            return False, f"quantity_not_finite:{qty!r}"
        if isinstance(price, bool) or not isinstance(price, int | float) or not math.isfinite(price) or price <= 0:
            return False, f"no_price:{price!r} (the size limit is in dollars; an unpriced order cannot be bounded)"

        equity = self._state.account_equity
        if not math.isfinite(equity):
            return False, "equity_not_finite"
        max_size = equity * self._config.max_position_size_pct
        notional = qty * price
        if notional > max_size:
            return False, f"size_too_large:notional {notional:.2f}>{max_size:.2f}"

        daily_loss_pct = abs(self._state.daily_pnl) / equity if equity > 0 else 0.0
        # ">=": a loss of exactly the limit is refused, as assess, size_order and
        # update_equity already refuse/halt at it.
        if self._state.daily_pnl < 0 and daily_loss_pct >= self._config.max_daily_loss_pct:
            return False, f"daily_loss_limit:{daily_loss_pct * 100:.2f}%"

        if qty <= 0:
            return False, "quantity_zero"
        return True, "approved"

    def check_risk_limits(self) -> tuple[bool, list[str]]:
        """Return (within_limits: bool, violations: List[str]).

        Evaluates drawdown, daily loss, open-position count, and halt state.
        """
        violations: list[str] = []
        cfg = self._config
        state = self._state

        if self._halt or self._trading_halted:
            violations.append(f"trading halted: {self._halt_reason}")

        # Drawdown check — use current_balance vs peak_balance for legacy callers
        peak = self._state.peak_equity
        current = self._state.account_equity
        dd_pct = (peak - current) / peak if peak > 0 else 0.0
        # ">=": at exactly the limit is a violation, as in assess, size_order,
        # update_equity and can_open_position.
        if dd_pct >= cfg.max_drawdown_pct:
            violations.append(f"drawdown {dd_pct * 100:.2f}% at or over limit {cfg.max_drawdown_pct * 100:.1f}%")

        daily_loss_pct = abs(state.daily_pnl) / state.account_equity if state.account_equity > 0 else 0.0
        if state.daily_pnl < 0 and daily_loss_pct >= cfg.max_daily_loss_pct:
            violations.append(
                f"daily loss {daily_loss_pct * 100:.2f}% at or over limit {cfg.max_daily_loss_pct * 100:.1f}%"
            )

        n_open = len(self._open_positions_list) + state.open_positions
        if n_open >= cfg.max_open_positions:
            violations.append(f"open positions {n_open} at limit {cfg.max_open_positions}")

        return (len(violations) == 0, violations)

    def can_open_position(self, size: float) -> tuple[bool, str]:
        """Return (True, 'approved') or (False, human-readable reason)."""
        if self._halt or self._trading_halted:
            return False, f"halted:{self._halt_reason}"

        n_open = len(self._open_positions_list) + self._state.open_positions
        if n_open >= self._config.max_open_positions:
            return (
                False,
                f"Max open positions ({self._config.max_open_positions}) reached",
            )

        equity = self._state.account_equity
        max_size = equity * self._config.max_position_size_pct
        if size > max_size:
            return False, f"Size {size:.2f} exceeds maximum {max_size:.2f}"

        daily_loss_pct = abs(self._state.daily_pnl) / equity if equity > 0 else 0.0
        if self._state.daily_pnl < 0 and daily_loss_pct >= self._config.max_daily_loss_pct:
            return (
                False,
                f"Daily loss limit {self._config.max_daily_loss_pct * 100:.1f}% reached",
            )

        peak = self._state.peak_equity
        current = self._state.account_equity
        dd_pct = (peak - current) / peak if peak > 0 else 0.0
        if dd_pct >= self._config.max_drawdown_pct:
            return (
                False,
                f"Max drawdown {self._config.max_drawdown_pct * 100:.1f}% reached",
            )

        return True, "approved"

    # ── Stop-loss / take-profit calculators ───────────────────────────────────

    def calculate_stop_loss(
        self,
        entry_price: float,
        direction: str,
        percent: float | None = None,
    ) -> float:
        """Return stop-loss price for a given entry and direction.

        Uses config.default_stop_loss_pct when percent is not supplied.
        """
        pct = percent if percent is not None else self._config.default_stop_loss_pct
        factor = pct / 100.0
        if direction.upper() in ("BUY", "LONG"):
            return entry_price * (1.0 - factor)
        return entry_price * (1.0 + factor)

    def calculate_take_profit(
        self,
        entry_price: float,
        direction: str,
        percent: float | None = None,
    ) -> float:
        """Return take-profit price for a given entry and direction.

        Uses config.default_take_profit_pct when percent is not supplied.
        """
        pct = percent if percent is not None else self._config.default_take_profit_pct
        factor = pct / 100.0
        if direction.upper() in ("BUY", "LONG"):
            return entry_price * (1.0 + factor)
        return entry_price * (1.0 - factor)

    # ── Daily P&L management ──────────────────────────────────────────────────

    def reset_daily_pnl(self) -> None:
        """Reset daily P&L and trade counter to zero."""
        self._state.daily_pnl = 0.0
        self._daily_trades = 0

    def reset_daily_stats(self) -> None:
        """Alias for reset_daily_pnl."""
        self.reset_daily_pnl()

    def update_daily_pnl(self, pnl: float) -> None:
        """Add pnl to the daily running total."""
        self._state.daily_pnl += float(pnl)

    # ── Reporting ─────────────────────────────────────────────────────────────

    def get_risk_metrics(self) -> dict[str, Any]:
        """Return a dict of current risk metrics for monitoring/reporting."""
        peak = self._state.peak_equity
        current = self._state.account_equity
        dd_pct = (peak - current) / peak if peak > 0 else 0.0
        return {
            "current_balance": round(current, 2),
            "peak_balance": round(peak, 2),
            "daily_pnl": round(self._state.daily_pnl, 2),
            "current_drawdown": round(dd_pct, 6),
            "max_drawdown_pct": self._config.max_drawdown_pct,
            "open_positions": len(self._open_positions_list) + self._state.open_positions,
            "halt": self._halt,
        }

    def get_status(self) -> dict[str, Any]:
        """Return a full status dict including config and current state.

        `effective_position_size_pct` is the number the sizing code will use *now*: the env
        ceiling tightened by `config.max_position_size_pct`. A stored superadmin grant does not
        change it (owner decision 2026-11-29), so `risk_override` is None here; the grant's own
        state is reported by `GET /nuclear/status`.
        """
        cap_pct, override = self.effective_position_cap_pct()
        status = {
            "effective_position_size_pct": cap_pct,
            "risk_override": override,
            "config": {
                "max_position_size_pct": self._config.max_position_size_pct,
                "max_daily_loss_pct": self._config.max_daily_loss_pct,
                "max_drawdown_pct": self._config.max_drawdown_pct,
                "max_open_positions": self._config.max_open_positions,
                "kelly_fraction": self._config.kelly_fraction,
            },
            "current_balance": round(self._state.account_equity, 2),
            "peak_balance": round(self._state.peak_equity, 2),
            "daily_pnl": round(self._state.daily_pnl, 2),
            "current_drawdown": round(self.current_drawdown, 6),
            "open_positions": len(self._open_positions_list) + self._state.open_positions,
            "halt": self._halt,
            "halt_reason": self._halt_reason,
        }
        return status


# ── Module-level singleton ────────────────────────────────────────────────────
# Wired to the orchestrator singleton so data quality, sentiment, and macro
# features are sourced from the authoritative data layer at every size call.
def _make_risk_manager() -> RiskManager:
    try:
        from data_layer.orchestrator import orchestrator

        return RiskManager(orchestrator=orchestrator)
    except Exception:
        logger.warning("_make_risk_manager: orchestrator import failed — using bare RiskManager", exc_info=True)
        return RiskManager()  # no orchestrator in test/minimal environments


risk_manager = _make_risk_manager()


def get_risk_manager() -> RiskManager:
    """Return the module-level RiskManager singleton.

    Callers that need the shared instance should use this accessor rather
    than importing ``risk_manager`` directly so the reference stays valid
    if the singleton is ever replaced (e.g. during testing).
    """
    return risk_manager
