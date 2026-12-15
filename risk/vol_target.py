# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Portfolio volatility target that can only REDUCE size (ADR 0071 option (a), accepted by ADR 0072).

Design: ``docs/risk/VOL_TARGET_LAYER_DESIGN.md``. Paper only. Off by default.

What it does
------------

For an order that opens or increases exposure, it computes the largest quantity
that keeps

* the account's ex-ante portfolio volatility at or below ``sigma_target``
  (superadmin key ``allocator_target_volatility``, code ceiling 0.10), and
* the order instrument's Euler contribution to that volatility at or below the
  per-position budget (``position_sizing_volatility_target``, ceiling 0.01),

and it never allows more than was asked for. ``final = min(requested, allowed)``;
there is no code path that can return more than the request.

Estimator (D6 = EWMA primary)
-----------------------------

Daily log returns on closed D1 closes, EWMA covariance with centre of mass 60
(alpha = 1/61, zero mean, ``adjust=True`` weights), on the common-date
intersection of every instrument involved, annualised per instrument
(252 trading days, 365 for crypto). At least ``MIN_RETURNS`` = 60 common returns.
No forward fill, no ``nan_to_num``, no "last good value".

Deviation from the evidence, stated: the B4 study scaled a whole book by its own
realised EWMA vol (com 30). A paper account changes holdings order by order and
has no stable book history, so this layer uses the covariance form, which is
what trial T0b measured (max DD -0.459 vs -1.826).

Second deviation, stated: the design writes ``s = min(1, target / sigma_after)``.
With other positions in the book that linear scale can still leave the book
above target (sigma is convex in the order size, not linear). This module takes
the linear scale first and then keeps shrinking until both limits actually hold,
so the quantity it returns is never larger than the design's linear scale and
always satisfies the target it reports. Resubmitting the returned quantity
passes.

Fail closed
-----------

Every condition that leaves the volatility unmeasured refuses with a named
``vol_target:<reason>`` and an allowed quantity of 0. Orders that only reduce or
close exposure are never scaled or refused here.

The module performs no I/O except the config read in
:func:`read_vol_target_config`; the caller passes bars, the book, prices and
``now``.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# ── Flags ────────────────────────────────────────────────────────────────────

FLAG = "VOL_TARGET_PAPER_ENABLED"
TRIM_FLAG = "VOL_TARGET_TRIM_PAPER_ENABLED"
_TRUE = frozenset({"1", "true", "yes", "on"})


def enabled() -> bool:
    """``VOL_TARGET_PAPER_ENABLED`` read on every call. Default FALSE (ADR 0072)."""
    return os.getenv(FLAG, "false").strip().lower() in _TRUE


def trim_enabled() -> bool:
    """The trimmer needs BOTH flags. Default FALSE."""
    return enabled() and os.getenv(TRIM_FLAG, "false").strip().lower() in _TRUE


def live_looking_reason() -> str | None:
    """Why this process looks live, or None when it is plainly paper.

    Paper means ``TRADING_MODE=paper`` explicitly and none of the live switches.
    Unset ``TRADING_MODE`` is NOT paper here (fail closed): the sizing cap still
    applies (it can only reduce), the trimmer does not start.
    """
    mode = os.getenv("TRADING_MODE", "").strip().lower()
    if mode != "paper":
        return f"TRADING_MODE={mode or 'unset'}"
    for name in ("LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"):
        if os.getenv(name, "").strip().lower() in _TRUE:
            return f"{name}=true"
    return None


# ── Constants (code, not config: config can only tighten them) ──────────────

PORTFOLIO_KEY = "allocator_target_volatility"
POSITION_KEY = "position_sizing_volatility_target"

PORTFOLIO_CEILING = 0.10
PORTFOLIO_FLOOR = 0.005
POSITION_CEILING = 0.01
POSITION_FLOOR = 0.0005

_RANGES: dict[str, tuple[float, float]] = {
    PORTFOLIO_KEY: (PORTFOLIO_FLOOR, PORTFOLIO_CEILING),
    POSITION_KEY: (POSITION_FLOOR, POSITION_CEILING),
}
_DEFAULTS: dict[str, float] = {PORTFOLIO_KEY: PORTFOLIO_CEILING, POSITION_KEY: POSITION_CEILING}

EWMA_COM = 60
MIN_RETURNS = 60
# A "zero vol" from a flat or stale feed would otherwise give s = 1 at best.
MIN_INSTRUMENT_VOL = 0.005
# D4 = (i): one trading day plus six hours for D1 bars (weekends skipped for
# instruments that do not trade them).
MAX_BAR_AGE = timedelta(days=1, hours=6)
FUTURE_TOLERANCE = timedelta(minutes=5)
DEFAULT_LOT_STEP = Decimal("0.0001")
CONFIG_CACHE_S = 60.0
# HAR and TimesFM are recorded peers at weight 0 (D6). Constants, not config, so
# a config change cannot promote them.
HAR_WEIGHT = 0.0
TIMESFM_WEIGHT = 0.0

_CRYPTO = frozenset({"BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "LTCUSD", "BNBUSD", "ADAUSD", "DOGEUSD"})


def _norm_symbol(symbol: str) -> str:
    return str(symbol or "").replace("/", "").replace("_", "").replace("-", "").upper()


def annualisation(symbol: str) -> int:
    return 365 if _norm_symbol(symbol) in _CRYPTO else 252


class VolTargetRefusal(Exception):
    """A measurement the layer needs is missing; carries the ``vol_target:<reason>``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason if reason.startswith("vol_target:") else f"vol_target:{reason}"


# ── Config (D5): tighten-only, fail closed ──────────────────────────────────


@dataclass(frozen=True)
class VolTargetConfig:
    portfolio_target: float
    position_budget: float
    source: str  # "saved" | "default"


def _real_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def validate_value(key: str, value: Any) -> str | None:
    """None when ``value`` is acceptable for ``key``, else the refusal reason."""
    lo, hi = _RANGES[key]
    f = _real_number(value)
    if f is None:
        return f"config_invalid:{key}"
    if not (lo <= f <= hi):
        return f"config_out_of_range:{key}"
    return None


def validate_vol_target_keys(updates: Mapping[str, Any]) -> dict[str, str]:
    """The one validator both superadmin write routes call. ``{key: reason}``; empty = valid."""
    problems: dict[str, str] = {}
    if not isinstance(updates, Mapping):
        return problems
    for key in _RANGES:
        if key in updates:
            why = validate_value(key, updates[key])
            if why is not None:
                problems[key] = why
    return problems


_config_lock = threading.Lock()
_config_cache: tuple[float, VolTargetConfig] | None = None
PLATFORM_CONFIG_KEY = "superadmin_platform_config"


def _default_store() -> Any:
    from core.config_store import config_store

    return config_store


def reset_config_cache() -> None:
    global _config_cache
    with _config_lock:
        _config_cache = None


def read_vol_target_config(store: Any | None = None, *, use_cache: bool = True) -> VolTargetConfig:
    """Read both keys through ``read_with_status``. Raises :class:`VolTargetRefusal`.

    Never uses the permissive platform loader, which turns a failed read into the
    defaults: a store outage would then present the defaults as the saved
    policy, and the saved policy may be tighter. Key absent from a readable store
    is the documented default.
    """
    global _config_cache
    now = time.monotonic()
    if use_cache and store is None:
        with _config_lock:
            if _config_cache is not None and now - _config_cache[0] < CONFIG_CACHE_S:
                return _config_cache[1]
    cs = store if store is not None else _default_store()
    try:
        raw, available = cs.read_with_status(PLATFORM_CONFIG_KEY)
    except Exception as exc:
        raise VolTargetRefusal(f"config_unavailable:{type(exc).__name__}") from exc
    if not available:
        raise VolTargetRefusal("config_unavailable")
    saved: Any = {}
    if raw is not None:
        if isinstance(raw, str):
            import json

            try:
                saved = json.loads(raw)
            except ValueError as exc:
                raise VolTargetRefusal("config_invalid:document") from exc
        else:
            saved = raw
        if not isinstance(saved, Mapping):
            raise VolTargetRefusal("config_invalid:document")
    values: dict[str, float] = {}
    source = "default"
    for key, default in _DEFAULTS.items():
        if key in saved:
            why = validate_value(key, saved[key])
            if why is not None:
                raise VolTargetRefusal(why)
            values[key] = float(saved[key])
            source = "saved"
        else:
            values[key] = default
    cfg = VolTargetConfig(values[PORTFOLIO_KEY], values[POSITION_KEY], source)
    if store is None:
        with _config_lock:
            _config_cache = (now, cfg)
    return cfg


# ── Bars → returns → covariance ─────────────────────────────────────────────


def _ts_seconds(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.timestamp()
    if isinstance(value, (int, float)):
        f = float(value)
        if not math.isfinite(f):
            return None
        return f / 1000.0 if f > 1e11 else f  # milliseconds → seconds
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).timestamp()
    return None


def _bar_field(bar: Any, name: str) -> Any:
    if isinstance(bar, Mapping):
        return bar.get(name)
    return getattr(bar, name, None)


def _weekend_days_between(start: datetime, end: datetime) -> int:
    days = 0
    d = start.date() + timedelta(days=1)
    while d <= end.date():
        if d.weekday() >= 5:
            days += 1
        d += timedelta(days=1)
    return days


def daily_closes(symbol: str, bars: Sequence[Any] | None, now: float) -> tuple[np.ndarray, np.ndarray]:
    """``(day_index, close)`` from closed D1 bars, oldest first. Raises VolTargetRefusal.

    ``day_index`` is the UTC calendar day number, used to align instruments on
    common dates. Nothing is repaired: a duplicate, a decreasing or a future
    timestamp refuses the series; a stale last bar refuses.
    """
    if bars is None or not isinstance(bars, Sequence) or len(bars) == 0:
        raise VolTargetRefusal(f"insufficient_history:{_norm_symbol(symbol)}")
    ts: list[float] = []
    closes: list[float] = []
    for bar in bars:
        t = _ts_seconds(
            _bar_field(bar, "timestamp") if _bar_field(bar, "timestamp") is not None else _bar_field(bar, "time")
        )
        c = _real_number(_bar_field(bar, "close"))
        if t is None:
            raise VolTargetRefusal(f"bad_series:{_norm_symbol(symbol)}")
        if c is None:
            raise VolTargetRefusal(f"non_finite:{_norm_symbol(symbol)}")
        if c <= 0:
            raise VolTargetRefusal(f"bad_series:{_norm_symbol(symbol)}")
        ts.append(t)
        closes.append(c)
    t_arr = np.asarray(ts, dtype=float)
    if np.any(np.diff(t_arr) <= 0):
        raise VolTargetRefusal(f"bad_series:{_norm_symbol(symbol)}")
    if t_arr[-1] > now + FUTURE_TOLERANCE.total_seconds():
        raise VolTargetRefusal(f"bad_series:{_norm_symbol(symbol)}")
    days = np.floor(t_arr / 86400.0).astype(np.int64)
    if np.any(np.diff(days) <= 0):
        # Two bars on one UTC day: not a daily series. Checked before age, so
        # the reason does not depend on the time of day the check runs.
        raise VolTargetRefusal(f"bad_series:{_norm_symbol(symbol)}")
    last = datetime.fromtimestamp(t_arr[-1], tz=UTC)
    now_dt = datetime.fromtimestamp(now, tz=UTC)
    allowed = MAX_BAR_AGE
    if annualisation(symbol) == 252:
        allowed += timedelta(days=_weekend_days_between(last, now_dt))
    if now_dt - last > allowed:
        raise VolTargetRefusal(f"stale:{_norm_symbol(symbol)}")
    return days, np.asarray(closes, dtype=float)


def ewma_weights(n: int, com: float = EWMA_COM) -> np.ndarray:
    alpha = 1.0 / (1.0 + com)
    w = (1.0 - alpha) ** np.arange(n - 1, -1, -1, dtype=float)
    return w / w.sum()


def ewma_covariance(closes_by_symbol: Mapping[str, tuple[np.ndarray, np.ndarray]]) -> tuple[list[str], np.ndarray]:
    """Annualised EWMA covariance on the common-date intersection. Raises VolTargetRefusal."""
    symbols = list(closes_by_symbol)
    if not symbols:
        raise VolTargetRefusal("insufficient_history")
    common: set[int] | None = None
    for days, _ in closes_by_symbol.values():
        s = set(days.tolist())
        common = s if common is None else common & s
    common_days = np.asarray(sorted(common or ()), dtype=np.int64)
    if len(common_days) < MIN_RETURNS + 1:
        raise VolTargetRefusal("insufficient_history:common_dates")
    rets = []
    for sym in symbols:
        days, closes = closes_by_symbol[sym]
        idx = np.searchsorted(days, common_days)
        c = closes[idx]
        r = np.diff(np.log(c))
        if not np.all(np.isfinite(r)):
            raise VolTargetRefusal(f"non_finite:{_norm_symbol(sym)}")
        rets.append(r)
    R = np.vstack(rets)  # (k, n)
    w = ewma_weights(R.shape[1])
    cov_daily = (R * w) @ R.T
    ann = np.sqrt(np.array([annualisation(s) for s in symbols], dtype=float))
    cov = cov_daily * np.outer(ann, ann)
    if not np.all(np.isfinite(cov)):
        raise VolTargetRefusal("non_finite:covariance")
    vols = np.sqrt(np.clip(np.diag(cov), 0.0, None))
    for sym, v in zip(symbols, vols, strict=True):
        if not math.isfinite(v) or v < MIN_INSTRUMENT_VOL:
            raise VolTargetRefusal(f"degenerate:{_norm_symbol(sym)}")
    return symbols, cov


def portfolio_vol(w: np.ndarray, cov: np.ndarray) -> float:
    v = float(w @ cov @ w)
    return math.sqrt(v) if v > 0 else 0.0


def contribution(w: np.ndarray, cov: np.ndarray, i: int) -> float:
    """Euler contribution of instrument ``i``: w_i (Σw)_i / σ_p; the contributions sum to σ_p."""
    sp = portfolio_vol(w, cov)
    if sp <= 0:
        return 0.0
    return float(w[i] * (cov @ w)[i] / sp)


# ── The order decision ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class BookPosition:
    symbol: str
    signed_quantity: float  # + long, - short
    price: float


@dataclass
class VolTargetDecision:
    requested_quantity: Decimal
    allowed_quantity: Decimal
    reason: str | None = None  # a "vol_target:*" refusal, or None
    binding: str = "none"  # none | reducing | portfolio_target | position_budget
    sigma_target: float | None = None
    position_budget: float | None = None
    sigma_portfolio_after: float | None = None
    contribution_after: float | None = None
    scale: Decimal | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def refused(self) -> bool:
        return self.allowed_quantity <= 0 and self.binding != "reducing"

    def as_details(self) -> dict[str, Any]:
        return {
            "requested_quantity": str(self.requested_quantity),
            "allowed_quantity": str(self.allowed_quantity),
            "reason": self.reason,
            "binding": self.binding,
            "sigma_target": self.sigma_target,
            "position_budget": self.position_budget,
            "sigma_portfolio_after": self.sigma_portfolio_after,
            "contribution_after": self.contribution_after,
            "scale": None if self.scale is None else str(self.scale),
            **self.detail,
        }


def _to_decimal(value: float | Decimal | str) -> Decimal:
    try:
        d = value if isinstance(value, Decimal) else Decimal(repr(value) if isinstance(value, float) else str(value))
    except InvalidOperation as exc:
        raise VolTargetRefusal("non_finite:quantity") from exc
    if not d.is_finite():
        raise VolTargetRefusal("non_finite:quantity")
    return d


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def evaluate_order(
    *,
    symbol: str,
    side: str,
    quantity: float | Decimal,
    price: float,
    equity: float,
    book: Iterable[BookPosition],
    bars_by_symbol: Mapping[str, Sequence[Any] | None],
    config: VolTargetConfig,
    now: float,
    lot_step: Decimal = DEFAULT_LOT_STEP,
) -> VolTargetDecision:
    """Largest quantity <= ``quantity`` within both limits. Never raises, never above the request."""
    try:
        requested = _to_decimal(quantity)
    except VolTargetRefusal as exc:
        return VolTargetDecision(Decimal(0), Decimal(0), reason=exc.reason)
    if requested <= 0:
        return VolTargetDecision(requested, Decimal(0), reason="vol_target:non_positive_quantity")
    try:
        return _evaluate(symbol, side, requested, price, equity, list(book), bars_by_symbol, config, now, lot_step)
    except VolTargetRefusal as exc:
        return VolTargetDecision(
            requested,
            Decimal(0),
            reason=exc.reason,
            sigma_target=config.portfolio_target,
            position_budget=config.position_budget,
        )
    except Exception as exc:  # the estimator raised: refuse with the type only
        logger.error("vol_target: evaluation raised %s for %s", type(exc).__name__, symbol, exc_info=True)
        return VolTargetDecision(requested, Decimal(0), reason=f"vol_target:error:{type(exc).__name__}")


def _evaluate(
    symbol: str,
    side: str,
    requested: Decimal,
    price: float,
    equity: float,
    book: list[BookPosition],
    bars_by_symbol: Mapping[str, Sequence[Any] | None],
    config: VolTargetConfig,
    now: float,
    lot_step: Decimal,
) -> VolTargetDecision:
    from core.side import UnknownSideError, normalise_side

    try:
        direction = 1 if normalise_side(side) == "BUY" else -1
    except UnknownSideError as exc:
        raise VolTargetRefusal("unknown_side") from exc
    sym = _norm_symbol(symbol)

    # Net the book per symbol (a symbol may appear once per lot on some brokers).
    net: dict[str, float] = {}
    px: dict[str, float] = {}
    for pos in book:
        q = _real_number(pos.signed_quantity)
        p = _real_number(pos.price)
        if q is None or p is None or p <= 0:
            raise VolTargetRefusal("book_unmeasured")
        if q == 0:
            continue
        s = _norm_symbol(pos.symbol)
        net[s] = net.get(s, 0.0) + q
        px[s] = p
    net = {s: q for s, q in net.items() if q != 0}

    q_req = float(requested)
    pre = net.get(sym, 0.0)
    post_full = pre + direction * q_req
    # Strictly reducing or closing: never scaled or refused here.
    if pre != 0 and _sign(post_full) in (0, _sign(pre)) and abs(post_full) < abs(pre):
        return VolTargetDecision(requested, requested, binding="reducing")
    # A reversal: the closing part is always allowed; the rest is evaluated.
    lower = abs(pre) if (pre != 0 and _sign(post_full) == -_sign(pre)) else 0.0

    e = _real_number(equity)
    if e is None or e <= 0:
        raise VolTargetRefusal("equity_unmeasured")
    p_order = _real_number(price)
    if p_order is None or p_order <= 0:
        raise VolTargetRefusal("price_unmeasured")
    px[sym] = p_order

    symbols = sorted(set(net) | {sym})
    closes = {s: daily_closes(s, bars_by_symbol.get(s), now) for s in symbols}
    names, cov = ewma_covariance(closes)
    idx = {s: i for i, s in enumerate(names)}
    i_ord = idx[sym]

    base = np.zeros(len(names))
    for s, q in net.items():
        base[idx[s]] = q * px[s] / e

    def weights(q: float) -> np.ndarray:
        w = base.copy()
        w[i_ord] += direction * q * p_order / e
        return w

    target, budget = config.portfolio_target, config.position_budget

    def fits(q: float) -> tuple[bool, float, float]:
        w = weights(q)
        sp = portfolio_vol(w, cov)
        ci = contribution(w, cov, i_ord)
        ok = sp <= target * (1 + 1e-12) and ci <= budget * (1 + 1e-12)
        return ok, sp, ci

    ok_full, sp_full, ci_full = fits(q_req)
    if ok_full:
        return VolTargetDecision(
            requested,
            requested,
            sigma_target=target,
            position_budget=budget,
            sigma_portfolio_after=round(sp_full, 6),
            contribution_after=round(ci_full, 6),
            scale=Decimal("1"),
            detail={"config_source": config.source, "har_weight": HAR_WEIGHT, "timesfm_weight": TIMESFM_WEIGHT},
        )
    s_port = 1.0 if sp_full <= 0 else min(1.0, target / sp_full)
    s_pos = 1.0 if ci_full <= 0 else min(1.0, budget / ci_full)
    binding = "portfolio_target" if s_port <= s_pos else "position_budget"

    cand = max(lower, q_req * min(s_port, s_pos))
    for _ in range(80):
        ok, sp, ci = fits(cand)
        if ok or cand <= lower:
            break
        shrink = min(1.0, target / sp if sp > 0 else 1.0, budget / ci if ci > 0 else 1.0)
        cand = max(lower, cand * shrink * (1 - 1e-9))

    scale = Decimal(repr(min(1.0, max(0.0, cand / q_req)))).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    allowed = (requested * scale).quantize(lot_step, rounding=ROUND_DOWN)
    lower_d = _to_decimal(lower).quantize(lot_step, rounding=ROUND_DOWN)
    # Rounding down can, for a hedge, move sigma the wrong way: step down until it fits.
    for _ in range(5):
        if allowed <= lower_d or fits(float(allowed))[0]:
            break
        allowed -= lot_step
    if allowed > lower_d and not fits(float(allowed))[0]:
        allowed = lower_d
    allowed = max(Decimal(0), min(allowed, requested))
    _ok, sp_after, ci_after = fits(float(allowed))
    # Name the limit that binds at the quantity returned, not at the request.
    binding = "portfolio_target" if (sp_after / target) >= (ci_after / budget) else "position_budget"

    decision = VolTargetDecision(
        requested,
        allowed,
        binding=binding,
        sigma_target=target,
        position_budget=budget,
        sigma_portfolio_after=round(sp_after, 6),
        contribution_after=round(ci_after, 6),
        scale=scale,
        detail={
            "instrument_vols": {n: round(math.sqrt(cov[i, i]), 6) for i, n in enumerate(names)},
            "config_source": config.source,
            "har_weight": HAR_WEIGHT,
            "timesfm_weight": TIMESFM_WEIGHT,
        },
    )
    if allowed <= 0:
        decision.reason = f"vol_target:{binding}"
    return decision


# ── /health: components.vol_target ──────────────────────────────────────────

_status_lock = threading.Lock()
_last_refusal: dict[str, Any] | None = None


def record_outcome(decision: VolTargetDecision | None = None, *, reason: str | None = None) -> None:
    """Remember the latest evaluation so /health shows a refusal instead of hiding it."""
    global _last_refusal
    why = reason if reason is not None else (decision.reason if decision is not None else None)
    with _status_lock:
        _last_refusal = {"reason": why, "at": datetime.now(UTC).isoformat()} if why else None


def health_status() -> str:
    """``off`` | ``on:paper`` | ``on:unvalidated_live`` | ``on:refusing:<reason>``."""
    if not enabled():
        return "off"
    with _status_lock:
        last = dict(_last_refusal) if _last_refusal else None
    if last and last.get("reason"):
        return f"on:refusing:{last['reason']}"
    return "on:paper" if live_looking_reason() is None else "on:unvalidated_live"


def warn_if_live_looking() -> None:
    why = live_looking_reason()
    if enabled() and why is not None:
        logger.warning(
            "vol_target: %s is on in a live-looking environment (%s). The reduce-only cap applies; "
            "it is unvalidated for live (ADR 0072, D1).",
            FLAG,
            why,
        )


def reset_for_testing() -> None:
    record_outcome(reason=None)
    reset_config_cache()
