# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Volatility-targeted sizing factor — pure, no I/O (owner decision 2026-12-06).

    factor = clip(target / forecast, 0, MAX_FACTOR)        MAX_FACTOR = 2.0

``RiskManager.size_order`` multiplies the notional by this factor BEFORE the
position cap and the risk-at-stop cap, behind ``RISK_VOL_TARGETING_ENABLED``
(default off). This module only computes; it never reads the environment, a
file, the network or a clock. The caller passes the bars and ``now``.

Status: the switch stays OFF
----------------------------

The owner allowed the switch on only if a pre-registered daily-bar re-test with
costs passed (trial T10, ``scripts/research/gold_vol_2026_12_06/
PREREG_ADDENDUM_T10.md``). **T10 ran on 2026-12-06 and FAILED on drawdown**:
net (2 bp) max drawdown 27.2% sized vs 26.5% unsized (``RESULTS.md`` §11); the
risk test itself passed (Holm p 0.015). The switch stays off until a licensed
intraday feed exists and a NEW pre-registered test passes. No production
daily-bar provider is wired either. This module is kept as the recipe that was
pre-registered and failed, so a later test starts from exactly what was tested.

The recipe — T10's, ``PREREG_ADDENDUM_T10.md`` §4-5 and ``t10_daily.py``
-----------------------------------------------------------------------

Input: closed DAILY OHLC bars, oldest first, strictly increasing timestamps
(epoch seconds, or datetimes), and optionally each bar's ``prev_close``.

1. **Validation.** open/high/low/close (and ``prev_close`` if given) finite and
   > 0, ``low <= open, close <= high``, timestamps finite and strictly
   increasing. Any violation refuses the whole series; nothing is repaired.
2. **Estimator** — ``gk_gap_variance``, per session t:
       v_t = (ln O_t - ln C_prev)^2 + 0.5 (ln H_t - ln L_t)^2 - (2 ln 2 - 1)(ln C_t - ln O_t)^2
       v_t = max(v_t, VAR_FLOOR)            VAR_FLOOR = 1e-8 = (1 bp)^2
   with the gap term 0 for a bar that has no previous close. ``C_prev`` is the
   bar's ``prev_close`` if supplied, else the previous SUPPLIED bar's close.
   Flat bars (O=H=L=C, no gap) are KEPT at the floor and counted
   (``floor_hits``); more than ``MAX_FLOORED_FRACTION`` refuses the series, and
   ANY floored bar among the latest ``RECENT_FLOOR_WINDOW`` = 22 sessions (the
   only variances the latest forecast reads) gives ``fallback:floored_recent_bars``.
3. **Features** at session t: ln v_t, ln mean(v_{t-4..t}), ln mean(v_{t-21..t})
   (mean of variances, then logged); undefined before session 21.
4. **Fit** — Log-HAR, h = 1: OLS with intercept of ln v_{i+1} on the features
   at i. Purged EXPANDING walk-forward: the origins are cut into blocks of
   ``REFIT_EVERY`` = 63 sessions; the block starting at session a is fitted
   once, on every row i with features defined and i + 1 + ``EMBARGO`` < a
   (purge 1 + embargo 5), and needs at least ``MIN_TRAIN_ROWS`` = 250 rows or
   the block has no forecasts. Level forecast
       F_t = max(exp(mu_t) x s, min(training targets))
   with s the Duan smearing factor, mean over the training rows of
   v_{i+1} / exp(mu_i). Solved with ``numpy.linalg.lstsq(rcond=None)``.
5. **Target** — median of the 252 most recent forecast volatilities
   sigma = sqrt(F), the current one INCLUDED (``TARGET_WINDOW``); all 252 must
   exist.
6. **Factor** — ``clip_factor``: target and forecast must be finite and > 0 and
   their ratio finite, else refuse (``clip(inf)`` would be a silent 2x); then
   clip to [0, MAX_FACTOR].
7. **Freshness** (production only, not part of T10): ``now - ts[last bar]`` in
   [-``FUTURE_TOLERANCE_DAYS``, ``MAX_BAR_AGE_DAYS``] days.

The refit schedule (the one thing a stateless function has to decide)
--------------------------------------------------------------------

T10's walk starts at its ``CAL_START``, 2012-01-01: blocks start at the first
session on/after that date and every 63 sessions after it. ``evaluate`` derives
the same schedule from the bars alone: the anchor index a0 is the number of
supplied bars stamped before ``REFIT_ANCHOR_TS`` (2012-01-01T00:00Z), and
origin t belongs to the block starting at a0 + 63 * floor((t - a0) / 63).
Given T10's 3,744 sessions (2010-01-04..2024-07-09) that is T10's index 516 and
T10's blocks.

**The factor depends on how much history the provider supplies**, for two
reasons, and this is stated rather than hidden:

* the fit EXPANDS from the first supplied bar, so dropping old bars changes
  every coefficient;
* for a series that starts after 2012-01-01 the anchor is its own first bar, so
  a provider that hands over a rolling "last N bars" window moves the refit
  schedule by one session every day.

To reproduce T10 a provider must supply the same sessions T10 used: 21:00 UTC
sessions from OANDA M1 (O = first open, H = max high, L = min low, C = last
close), the study's cleaned set from 2010-01-04, each with the previous
session's close IN TIME as ``prev_close`` (in 333 of T10's 3,744 sessions that
is a weekend stub or a dropped low-coverage session, not the previous row), and
bars stamped so that exactly the pre-2012 sessions fall before the anchor.

Minimum history: ``MIN_SESSIONS`` = 529 is only NECESSARY. The first block with
250 training rows starts at session >= 277 (rows 21..270), and 251 more
forecasts must follow. Whether it is enough depends on where the schedule
falls: a series that starts after the anchor gets its first usable block at
315 (5 x 63) and needs 567 sessions; one whose anchor index is 25 needs exactly
529; T10's own series first had a target at index 767. Anything short gives
``fallback:short_history``. T10 sized at 1.0 in the same situation; production
gives 1.0 too, but as a logged fallback.

Differences from T10 that remain (by design, not by accident):

* the origin includes the latest bar (T10 stopped one session early because it
  scored r_{t+1}); a forecast never depends on later bars, so this changes no
  value T10 computed;
* the freshness, validation, floored-fraction and floored-recent-bars refusals
  are production guards T10 did not have (``t10_series``, the parity function,
  has none of them);
* window means are numpy means where T10 used pandas rolling means
  (floating-point differences of the order of 1e-13 relative).

A dead feed: a run of flat bars at the end is floored at 1e-8 and looks calm;
unguarded it drove the factor UP (to the 2.0 cap on a calm series). Any floored
bar in the latest forecast's 22-session window now returns the 1.0 fallback
(``floored_recent_bars``), so a flat tail of any length cannot size up. Cost: a
feed with sporadic genuine flat rows falls back to 1.0 for the 22 sessions after
each one. Still open: floored bars inside the TRAINING rows (older than 22
sessions, under the 10% fraction guard) change the fitted coefficients, and
that has not been tested on real data (T10 had 0 floor hits).

Fallback contract: ``evaluate`` never raises. Anything it cannot compute
returns ``factor = 1.0`` (today's sizing) with ``state = "fallback:<reason>"``.
The manager additionally clamps any fallback to <= 1.0 and refuses any
non-finite or out-of-range factor, so a defect here cannot size up.

Provider contract (enforced only by documentation and the freshness check): the
bars are CLOSED sessions. A partial current-day bar understates the range and
would size up.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np

MAX_FACTOR = 2.0
VAR_FLOOR = 1e-8
HAR_WEEKLY = 5
HAR_MONTHLY = 22
HORIZON = 1
EMBARGO = 5
REFIT_EVERY = 63
MIN_TRAIN_ROWS = 250
TARGET_WINDOW = 252
#: T10's walk start (``CAL_START``): the refit schedule is anchored at the first bar on/after it.
REFIT_ANCHOR_TS = datetime(2012, 1, 1, tzinfo=UTC).timestamp()
#: The earliest block that can hold MIN_TRAIN_ROWS rows: rows HAR_MONTHLY-1 .. a-HORIZON-EMBARGO-1.
FIRST_FIT_SESSION = (HAR_MONTHLY - 1) + MIN_TRAIN_ROWS + HORIZON + EMBARGO
#: Necessary, not sufficient (see the module docstring): 277 + 252 = 529.
MIN_SESSIONS = FIRST_FIT_SESSION + TARGET_WINDOW
MAX_BAR_AGE_DAYS = 5.0
FUTURE_TOLERANCE_DAYS = 1.0 / 24.0
MAX_FLOORED_FRACTION = 0.10
#: The latest forecast reads v[t-21..t] and nothing else from the series (ln v_t, the 5-session
#: mean, the 22-session mean). A floored bar anywhere in that window feeds the forecast a
#: fabricated 1e-8, which only ever makes it look calmer, i.e. sizes UP. So the guard covers
#: the whole window, not just the latest bar and the weekly mean: a floored bar 6..22 sessions
#: back still moves the 22-session mean, and with it the factor.
RECENT_FLOOR_WINDOW = HAR_MONTHLY

_DAY = 86_400.0
_GK_C = 2.0 * math.log(2.0) - 1.0


class VolTargetingUnavailable(Exception):
    """The factor cannot be computed; ``reason`` is the fallback reason."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class VolTargetDecision:
    """What was measured and what factor it gives. ``state`` is ``active`` or ``fallback:<reason>``."""

    state: str
    factor: float = 1.0
    forecast_vol: float | None = None
    target_vol: float | None = None
    data_age_days: float | None = None
    sessions: int = 0
    floor_hits: int = 0

    def as_details(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "factor": self.factor,
            "forecast_vol": self.forecast_vol,
            "target_vol": self.target_vol,
            "data_age_days": self.data_age_days,
            "sessions": self.sessions,
            "floor_hits": self.floor_hits,
        }


# ── input ─────────────────────────────────────────────────────────────────────

_COLS = ("open", "high", "low", "close")


def _to_epoch(v: Any) -> float:
    if hasattr(v, "timestamp"):  # datetime / pandas Timestamp
        return float(v.timestamp())
    if isinstance(v, np.datetime64):
        return float(v.astype("datetime64[ns]").astype("int64")) / 1e9
    return float(v)


def _arrays(raw: Any) -> dict[str, np.ndarray]:
    """Bars (sequence of mappings, or a DataFrame) -> float arrays. Raises on anything unreadable."""
    if raw is None:
        raise VolTargetingUnavailable("invalid_bars:none")
    if hasattr(raw, "columns") and hasattr(raw, "to_dict"):  # DataFrame
        frame = raw
        cols = {str(c).lower(): c for c in frame.columns}
        if "ts" in cols:
            ts = [_to_epoch(v) for v in frame[cols["ts"]].tolist()]
        else:
            ts = [_to_epoch(v) for v in frame.index.tolist()]
        try:
            out = {k: np.asarray(frame[cols[k]].to_numpy(), dtype=float) for k in _COLS}
        except KeyError as exc:
            raise VolTargetingUnavailable("invalid_bars:missing_column") from exc
        if "prev_close" in cols:
            out["prev_close"] = np.asarray(frame[cols["prev_close"]].to_numpy(), dtype=float)
        out["ts"] = np.asarray(ts, dtype=float)
        return out
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise VolTargetingUnavailable("invalid_bars:not_a_sequence")
    if not all(isinstance(b, Mapping) for b in raw):
        raise VolTargetingUnavailable("invalid_bars:unreadable")
    try:
        out = {k: np.array([float(b[k]) for b in raw], dtype=float) for k in _COLS}
        out["ts"] = np.array([_to_epoch(b["ts"]) for b in raw], dtype=float)
        with_prev = [("prev_close" in b) for b in raw]
        if any(with_prev):
            if not all(with_prev):
                raise VolTargetingUnavailable("invalid_bars:prev_close_on_some_bars_only")
            out["prev_close"] = np.array([float(b["prev_close"]) for b in raw], dtype=float)
    except (KeyError, TypeError, ValueError) as exc:
        raise VolTargetingUnavailable("invalid_bars:unreadable") from exc
    return out


def _validate(a: dict[str, np.ndarray]) -> None:
    n = len(a["ts"])
    if n == 0:
        raise VolTargetingUnavailable("invalid_bars:empty")
    cols = (*_COLS, "prev_close") if "prev_close" in a else _COLS
    for k in ("ts", *cols):
        if not np.all(np.isfinite(a[k])):
            raise VolTargetingUnavailable(f"invalid_bars:non_finite_{k}")
    for k in cols:
        if not np.all(a[k] > 0):
            raise VolTargetingUnavailable(f"invalid_bars:non_positive_{k}")
    o, h, lo, c = a["open"], a["high"], a["low"], a["close"]
    if not (np.all(lo <= o) and np.all(o <= h) and np.all(lo <= c) and np.all(c <= h)):
        raise VolTargetingUnavailable("invalid_bars:inconsistent_ohlc")
    if n > 1 and not np.all(np.diff(a["ts"]) > 0):
        raise VolTargetingUnavailable("invalid_bars:timestamps_not_increasing")


def _prev_close(a: dict[str, np.ndarray]) -> np.ndarray:
    if "prev_close" in a:
        return a["prev_close"]
    return np.r_[np.nan, a["close"][:-1]]


# ── the recipe ────────────────────────────────────────────────────────────────


def gk_gap_variance(
    open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray, prev_close: np.ndarray
) -> np.ndarray:
    """Garman-Klass plus the squared overnight gap, floored at VAR_FLOOR; gap 0 where prev_close is NaN."""
    o, h, lo, c, pc = (np.asarray(x, dtype=float) for x in (open_, high, low, close, prev_close))
    return np.maximum(_gk_gap_raw(o, h, lo, c, pc), VAR_FLOOR)


def _gk_gap_raw(o: np.ndarray, h: np.ndarray, lo: np.ndarray, c: np.ndarray, pc: np.ndarray) -> np.ndarray:
    gap = np.zeros(len(o))
    has_prev = np.isfinite(pc)
    gap[has_prev] = np.log(o[has_prev]) - np.log(pc[has_prev])
    return gap * gap + 0.5 * (np.log(h) - np.log(lo)) ** 2 - _GK_C * (np.log(c) - np.log(o)) ** 2


def har_features(v: np.ndarray) -> np.ndarray:
    """(n, 3): ln v_t, ln mean5 v, ln mean22 v; rows before HAR_MONTHLY-1 are NaN."""
    v = np.asarray(v, dtype=float)
    n = len(v)
    x = np.full((n, 3), np.nan)
    if n < HAR_MONTHLY:
        return x
    t = np.arange(HAR_MONTHLY - 1, n)
    mean_w = np.lib.stride_tricks.sliding_window_view(v, HAR_WEEKLY).mean(axis=1)
    mean_m = np.lib.stride_tricks.sliding_window_view(v, HAR_MONTHLY).mean(axis=1)
    # v >= VAR_FLOOR after _validate; a NaN feature row is skipped by the isfinite checks downstream
    x[t, 0] = np.log(v[t])  # healer: ignore: positive input, see above
    x[HAR_WEEKLY - 1 :, 1] = np.log(mean_w)  # healer: ignore: positive input, see above
    x[t, 2] = np.log(mean_m)  # healer: ignore: positive input, see above
    x[: HAR_MONTHLY - 1, 1] = np.nan
    return x


def refit_anchor_index(ts: np.ndarray) -> int:
    """Number of bars stamped before REFIT_ANCHOR_TS: the session at which T10's walk starts."""
    return int(np.searchsorted(np.asarray(ts, dtype=float), REFIT_ANCHOR_TS, side="left"))


def refit_block_start(t: int, anchor: int) -> int:
    """First origin of the 63-session block that origin ``t`` (>= anchor) is forecast from."""
    return anchor + REFIT_EVERY * ((t - anchor) // REFIT_EVERY)


def fit_block(v: np.ndarray, x: np.ndarray, a: int) -> tuple[np.ndarray, float, float] | None:
    """(beta, Duan factor, level floor) for the block starting at session ``a``; None if < MIN_TRAIN_ROWS."""
    rows = np.arange(0, max(a - HORIZON - EMBARGO, 0))
    rows = rows[np.isfinite(x[rows]).all(axis=1) & (rows + HORIZON < len(v))]
    if len(rows) < MIN_TRAIN_ROWS:
        return None
    y = v[rows + HORIZON]
    design = np.c_[np.ones(len(rows)), x[rows]]
    beta, *_ = np.linalg.lstsq(design, np.log(y), rcond=None)
    fitted = np.exp(design @ beta)
    smear = float(np.mean(y / fitted))  # healer: ignore: finite rows only, y >= VAR_FLOOR
    return beta, smear, float(np.min(y))


def forecast_series(v: np.ndarray, anchor: int, origins: Sequence[int] | range | None = None) -> np.ndarray:
    """Level forecast F_t of v_{t+1} made at each origin t >= anchor; NaN where none (T10's walk)."""
    v = np.asarray(v, dtype=float)
    x = har_features(v)
    n = len(v)
    out = np.full(n, np.nan)
    fits: dict[int, tuple[np.ndarray, float, float] | None] = {}
    for t in range(n) if origins is None else origins:
        if t < anchor or t >= n or not np.all(np.isfinite(x[t])):
            continue
        a = refit_block_start(t, anchor)
        if a not in fits:
            fits[a] = fit_block(v, x, a)
        fit = fits[a]
        if fit is None:
            continue
        beta, smear, floor = fit
        out[t] = max(math.exp(float(beta[0] + x[t] @ beta[1:])) * smear, floor)
    return out


def target_series(sigma: np.ndarray) -> np.ndarray:
    """Target at session t: median of sigma[t-251 .. t] (t included). NaN unless all 252 exist."""
    s = np.asarray(sigma, dtype=float)
    out = np.full(len(s), np.nan)
    for t in range(TARGET_WINDOW - 1, len(s)):
        window = s[t - TARGET_WINDOW + 1 : t + 1]
        if np.all(np.isfinite(window)):
            out[t] = float(np.median(window))
    return out


def clip_factor(target: float, forecast: float) -> float:
    """clip(target / forecast, 0, MAX_FACTOR), refusing anything that is not a finite positive ratio."""
    if not (math.isfinite(target) and math.isfinite(forecast)) or target <= 0 or forecast <= 0:
        raise VolTargetingUnavailable("non_finite_forecast")
    ratio = target / forecast
    if not math.isfinite(ratio):
        raise VolTargetingUnavailable("non_finite_ratio")
    return min(max(ratio, 0.0), MAX_FACTOR)


def _variance(a: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """(v floored at VAR_FLOOR, mask of the bars that hit the floor)."""
    raw = _gk_gap_raw(a["open"], a["high"], a["low"], a["close"], _prev_close(a))
    return np.maximum(raw, VAR_FLOOR), raw < VAR_FLOOR


def t10_series(raw: Any) -> dict[str, Any]:
    """The whole recipe over every session, without freshness checks: v, F, sigma, target, factor.

    ``factor`` is T10's: 1.0 where no target exists. For tests and research
    parity; production sizing goes through ``evaluate``. Raises on invalid bars.
    """
    a = _arrays(raw)
    _validate(a)
    v, floored = _variance(a)
    floor_hits = int(np.sum(floored))
    anchor = refit_anchor_index(a["ts"])
    f = forecast_series(v, anchor)
    sigma = np.sqrt(f)
    target = target_series(sigma)
    ok = np.isfinite(target) & np.isfinite(sigma) & (sigma > 0)
    factor = np.ones(len(v))
    factor[ok] = np.clip(target[ok] / sigma[ok], 0.0, MAX_FACTOR)
    return {"v": v, "F": f, "sigma": sigma, "target": target, "factor": factor, "anchor": anchor,
            "floor_hits": floor_hits}  # fmt: skip


def forecast_and_target(raw: Any) -> tuple[float, float, int, int, float]:
    """(forecast_vol, target_vol, sessions, floor_hits, last_ts) for the latest session. Raises on failure.

    The expensive part (at most five least-squares fits); it does not depend on
    ``now``, so a caller may cache it by the bars it was given.
    """
    a = _arrays(raw)
    _validate(a)
    v, floored = _variance(a)
    floor_hits = int(np.sum(floored))
    n = len(v)
    if floor_hits > MAX_FLOORED_FRACTION * n:
        raise VolTargetingUnavailable(f"too_many_floored_bars:{floor_hits}/{n}")
    recent = int(np.sum(floored[-RECENT_FLOOR_WINDOW:]))
    if recent:  # a dead feed's flat tail looks calm and would size up: refuse, 1.0
        raise VolTargetingUnavailable(f"floored_recent_bars:{recent}/{min(RECENT_FLOOR_WINDOW, n)}")
    if n < MIN_SESSIONS:
        raise VolTargetingUnavailable("short_history")
    last = n - 1
    f = forecast_series(v, refit_anchor_index(a["ts"]), origins=range(last - TARGET_WINDOW + 1, last + 1))
    sigma = np.sqrt(f)
    target = target_series(sigma)[last]
    if not math.isfinite(target):  # fewer than 252 forecasts: T10 sized at 1.0 here
        raise VolTargetingUnavailable("short_history")
    return float(sigma[last]), float(target), n, floor_hits, float(a["ts"][-1])


def decide(
    forecast: float, target: float, sessions: int, floor_hits: int, last_ts: float, now: float
) -> VolTargetDecision:
    """Freshness check plus the factor, from the output of ``forecast_and_target``. Never raises."""
    age = (float(now) - last_ts) / _DAY
    base = {
        "forecast_vol": forecast,
        "target_vol": target,
        "data_age_days": age,
        "sessions": sessions,
        "floor_hits": floor_hits,
    }
    if not math.isfinite(age) or age < -FUTURE_TOLERANCE_DAYS:
        return VolTargetDecision(state="fallback:bar_from_the_future", **base)
    if age > MAX_BAR_AGE_DAYS:
        return VolTargetDecision(state="fallback:stale_bars", **base)
    try:
        factor = clip_factor(target, forecast)
    except VolTargetingUnavailable as exc:
        return VolTargetDecision(state=f"fallback:{exc.reason}", **base)
    return VolTargetDecision(state="active", factor=factor, **base)


def evaluate(raw: Any, now: float) -> VolTargetDecision:
    """The whole recipe for the latest session. Never raises; a failure is ``fallback:<reason>`` with factor 1.0."""
    try:
        forecast, target, sessions, floor_hits, last_ts = forecast_and_target(raw)
    except VolTargetingUnavailable as exc:
        return VolTargetDecision(state=f"fallback:{exc.reason}")
    except (ArithmeticError, ValueError, TypeError, np.linalg.LinAlgError) as exc:
        return VolTargetDecision(state=f"fallback:error:{type(exc).__name__}")
    return decide(forecast, target, sessions, floor_hits, last_ts, now)
