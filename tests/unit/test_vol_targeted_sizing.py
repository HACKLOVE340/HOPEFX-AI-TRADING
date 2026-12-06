# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Volatility-targeted position sizing (owner decision 2026-12-06; trial T10's recipe).

    vol_f = clip(target / forecast, 0, 2.0)

* forecast: Log-HAR h=1 on the daily Garman-Klass variance WITH the overnight-gap
  term, floored at 1e-8; purged expanding walk-forward refitted every 63
  sessions (embargo 5, at least 250 training rows), Duan smearing, level floor
  at the smallest training target — exactly T10 (``PREREG_ADDENDUM_T10.md`` §4-5);
* target:   median of the 252 most recent forecast volatilities, the current
  one INCLUDED;
* applied in ``RiskManager.size_order`` as one more factor in the chain, BEFORE
  the position cap and the risk-at-stop cap, which still bind;
* switch ``RISK_VOL_TARGETING_ENABLED``, default FALSE: off is byte-for-byte
  today's sizing (pinned against a baseline recorded on the pre-change tree);
* switch on but no usable forecast: never size up — factor 1.0, ERROR log, the
  reason on the result. That includes a dead feed: any bar floored at 1e-8 among
  the 22 sessions the latest forecast reads gives ``fallback:floored_recent_bars``.

T10 ran on 2026-12-06 and FAILED (net max drawdown 27.2% vs 26.5% unsized), so
the switch stays off. These tests pin that the code IS the recipe that was
pre-registered and failed: every recipe value is checked against
``_reference_t10`` below, an independent per-origin transcription of the
addendum's text (it imports nothing from ``risk`` or ``scripts/research``).

Every manager-level case goes through the real ``size_order``.
"""

from __future__ import annotations

import json
import logging
import math
import time
from datetime import UTC, datetime

import numpy as np
import pytest

from tests.unit import _vol_sizing_grid as grid

DAY = 86_400.0
ANCHOR_2012 = datetime(2012, 1, 1, tzinfo=UTC).timestamp()


# ── synthetic daily bars ──────────────────────────────────────────────────────


def _bars(vols, *, end_ts: float | None = None, seed: int = 7, start: float = 2000.0, gap: float = 0.0):
    """Daily OHLC bars whose per-session volatility follows ``vols``.

    ``gap`` scales an overnight jump between the previous close and this open
    (0 = each open equals the previous close). The last bar is stamped one day
    before ``end_ts`` (default: now), so the series is fresh unless a test says
    otherwise.
    """
    rng = np.random.default_rng(seed)
    end_ts = time.time() if end_ts is None else end_ts
    n = len(vols)
    out = []
    px = start
    for i, s in enumerate(vols):
        o = px * math.exp(rng.normal(0.0, gap * s)) if gap else px
        c = o * math.exp(rng.normal(0.0, s))
        hi = max(o, c) * math.exp(abs(rng.normal(0.0, s)) * 0.6)
        lo = min(o, c) * math.exp(-abs(rng.normal(0.0, s)) * 0.6)
        out.append({"ts": end_ts - (n - i) * DAY, "open": o, "high": hi, "low": lo, "close": c})
        px = c
    return out


def _calm(n=700):  # long history at 1%, the last month at 0.3%: forecast < target
    return _bars([0.01] * (n - 30) + [0.003] * 30)


def _rough(n=700):  # long history at 1%, the last month at 3%: forecast > target
    return _bars([0.01] * (n - 30) + [0.03] * 30)


def _violent(n=700):  # the last month at 25x: factor near zero
    return _bars([0.01] * (n - 30) + [0.25] * 30)


def _regimes(n, seed=11):
    """Volatility that wanders between regimes, with overnight gaps: exercises every term."""
    rng = np.random.default_rng(seed)
    lv = np.empty(n)
    lv[0] = math.log(0.01)
    for i in range(1, n):
        lv[i] = 0.97 * lv[i - 1] + 0.03 * math.log(0.01) + rng.normal(0.0, 0.12)
    return np.exp(lv)


def _anchored(n, a0, seed=11, gap=0.4):
    """n bars of which exactly ``a0`` are stamped before 2012-01-01 (the refit anchor)."""
    bars = _bars(list(_regimes(n, seed)), end_ts=ANCHOR_2012 + (n - a0) * DAY + 0.5 * DAY, seed=seed, gap=gap)
    assert sum(b["ts"] < ANCHOR_2012 for b in bars) == a0
    return bars


# ── the independent reference: PREREG_ADDENDUM_T10.md §4-5, one origin at a time ──


def _reference_t10(bars):
    """T10 transcribed from the addendum's text. Returns per-session (v, F, target, factor).

    Deliberately written unlike the production module: python loops, explicit
    windows, one fit per origin (no block cache), sorted-list median.
    """
    o = [b["open"] for b in bars]
    h = [b["high"] for b in bars]
    lo = [b["low"] for b in bars]
    c = [b["close"] for b in bars]
    n = len(bars)
    k = 2.0 * math.log(2.0) - 1.0
    v = []
    for t in range(n):
        g = 0.0 if t == 0 else math.log(o[t]) - math.log(c[t - 1])
        raw = g * g + 0.5 * (math.log(h[t]) - math.log(lo[t])) ** 2 - k * (math.log(c[t]) - math.log(o[t])) ** 2
        v.append(max(raw, 1e-8))

    feats = [None] * n  # (log v_t, log mean5 v, log mean22 v); None before 22 sessions exist
    for t in range(21, n):
        feats[t] = [math.log(v[t]), math.log(sum(v[t - 4 : t + 1]) / 5.0), math.log(sum(v[t - 21 : t + 1]) / 22.0)]

    a0 = sum(1 for b in bars if b["ts"] < ANCHOR_2012)
    F = [float("nan")] * n
    floored = [False] * n
    for t in range(a0, n):
        a = a0 + 63 * ((t - a0) // 63)  # the refit block this origin belongs to
        rows = [i for i in range(n) if i + 1 + 5 < a and feats[i] is not None]  # purge 1 + embargo 5
        if len(rows) < 250:
            continue
        X = np.array([[1.0, *feats[i]] for i in rows])
        y = np.array([v[i + 1] for i in rows])
        beta = np.linalg.lstsq(X, np.log(y), rcond=None)[0]
        smear = float(np.mean(y / np.exp(X @ beta)))
        mu = float(np.array([1.0, *feats[t]]) @ beta)
        floored[t] = math.exp(mu) * smear < float(np.min(y))
        F[t] = max(math.exp(mu) * smear, float(np.min(y)))
    sigma = [math.sqrt(f) if math.isfinite(f) else float("nan") for f in F]
    target = [float("nan")] * n
    factor = [1.0] * n
    for t in range(251, n):
        w = sigma[t - 251 : t + 1]  # the 252 most recent forecasts, t INCLUDED
        if all(math.isfinite(s) for s in w):
            s = sorted(w)
            target[t] = 0.5 * (s[125] + s[126])
            factor[t] = min(max(target[t] / sigma[t], 0.0), 2.0)
    return v, F, target, factor, floored


# ═════════════════════════════════════════════════════════════════════════════
# The pure module
# ═════════════════════════════════════════════════════════════════════════════


class TestEstimator:
    def test_matches_the_formula_by_hand_with_the_overnight_gap(self):
        from risk.vol_targeting import gk_gap_variance

        o, h, lo, c, pc = 100.0, 103.0, 98.0, 101.0, 99.0
        expected = math.log(o / pc) ** 2 + 0.5 * math.log(h / lo) ** 2 - (2 * math.log(2) - 1) * math.log(c / o) ** 2
        got = gk_gap_variance(*(np.array([x]) for x in (o, h, lo, c, pc)))
        assert got[0] == pytest.approx(expected, rel=1e-12)

    def test_no_previous_close_means_no_gap_term(self):
        from risk.vol_targeting import gk_gap_variance

        o, h, lo, c = 100.0, 103.0, 98.0, 101.0
        expected = 0.5 * math.log(h / lo) ** 2 - (2 * math.log(2) - 1) * math.log(c / o) ** 2
        got = gk_gap_variance(*(np.array([x]) for x in (o, h, lo, c)), np.array([np.nan]))
        assert got[0] == pytest.approx(expected, rel=1e-12)

    def test_a_flat_bar_with_no_gap_is_floored_at_one_basis_point_squared(self):
        from risk.vol_targeting import VAR_FLOOR, gk_gap_variance

        assert VAR_FLOOR == 1e-8
        px = np.array([1900.0])
        assert gk_gap_variance(px, px, px, px, px)[0] == 1e-8

    def test_is_positive_on_consistent_bars(self):
        from risk.vol_targeting import gk_gap_variance

        bars = _bars(list(_regimes(300)), gap=0.4)
        a = {k: np.array([b[k] for b in bars]) for k in ("open", "high", "low", "close")}
        pc = np.r_[np.nan, a["close"][:-1]]
        assert np.all(gk_gap_variance(a["open"], a["high"], a["low"], a["close"], pc) > 0)


class TestRecipeIsT10:
    """Production's series against the independent transcription of the addendum."""

    @pytest.mark.parametrize("n, a0", [(640, 0), (700, 25), (760, 140)])
    def test_variance_forecast_target_and_factor_match_the_reference(self, n, a0):
        from risk.vol_targeting import t10_series

        bars = _anchored(n, a0)
        v_ref, f_ref, tg_ref, fac_ref = (np.array(x) for x in _reference_t10(bars)[:4])
        got = t10_series(bars)
        np.testing.assert_allclose(got["v"], v_ref, rtol=1e-12)
        assert np.array_equal(np.isfinite(got["F"]), np.isfinite(f_ref))
        assert np.isfinite(f_ref).sum() > 300, "the comparison must not be vacuous"
        np.testing.assert_allclose(got["F"], f_ref, rtol=1e-9, equal_nan=True)
        assert np.array_equal(np.isfinite(got["target"]), np.isfinite(tg_ref))
        np.testing.assert_allclose(got["target"], tg_ref, rtol=1e-9, equal_nan=True)
        assert np.sum(fac_ref != 1.0) > 50
        np.testing.assert_allclose(got["factor"], fac_ref, rtol=1e-9, atol=0)

    def test_evaluate_on_every_prefix_around_a_refit_boundary_matches_the_reference(self):
        from risk.vol_targeting import REFIT_EVERY, evaluate

        bars = _anchored(760, 25)
        _, f_ref, tg_ref, fac_ref, _ = _reference_t10(bars)
        boundaries = [25 + REFIT_EVERY * k for k in range(1, 13) if 25 + REFIT_EVERY * k < 759]
        checked = 0
        for b in boundaries:
            for t in (b - 1, b, b + 1):
                if not math.isfinite(tg_ref[t]):
                    continue
                d = evaluate(bars[: t + 1], now=bars[t]["ts"] + DAY)
                assert d.state == "active", (t, d.state)
                assert d.forecast_vol == pytest.approx(math.sqrt(f_ref[t]), rel=1e-9)
                assert d.target_vol == pytest.approx(tg_ref[t], rel=1e-9)
                assert d.factor == pytest.approx(fac_ref[t], rel=1e-9)
                checked += 1
        assert checked >= 9

    def test_the_level_floor_binds_on_a_calm_tail(self):
        """exp(mu) x smear below the smallest training target is raised to it (§5)."""
        from risk.vol_targeting import t10_series

        # persistent ranges (so the fit extrapolates), then a tail far calmer than any training day,
        # all after the last refit: exp(mu) x smear falls below the smallest training target
        rng = np.random.default_rng(4)
        lr = [math.log(0.02)]
        for _ in range(579):
            lr.append(0.95 * lr[-1] + 0.05 * math.log(0.02) + rng.normal(0.0, 0.1))
        ranges = [math.exp(x) for x in lr] + [0.001] * 40
        end = time.time()
        bars = [
            {
                "ts": end - (620 - i) * DAY,
                "open": 2000.0,
                "close": 2000.0,
                "high": 2000.0 * math.exp(r / 2),
                "low": 2000.0 * math.exp(-r / 2),
            }
            for i, r in enumerate(ranges)
        ]
        _, f_ref, _, _, floored = _reference_t10(bars)
        got = t10_series(bars)
        t = len(bars) - 1
        assert floored[t], "the test must reach the level floor"
        assert got["F"][t] == pytest.approx(f_ref[t], rel=1e-12)

    def test_the_window_includes_the_current_forecast(self):
        from risk.vol_targeting import TARGET_WINDOW, target_series

        assert TARGET_WINDOW == 252
        sig = np.arange(1.0, 600.0)
        tg = target_series(sig)
        t = 400
        assert tg[t] == pytest.approx(float(np.median(sig[t - 251 : t + 1])))
        assert np.isnan(tg[250]) and math.isfinite(tg[251])

    def test_refits_every_63_sessions_from_the_anchor(self):
        """Between refits the coefficients are frozen; the anchor is the first bar on/after 2012-01-01."""
        from risk.vol_targeting import EMBARGO, MIN_TRAIN_ROWS, REFIT_EVERY, refit_anchor_index, refit_block_start

        assert (REFIT_EVERY, EMBARGO, MIN_TRAIN_ROWS) == (63, 5, 250)
        bars = _anchored(700, 25)
        ts = np.array([b["ts"] for b in bars])
        assert refit_anchor_index(ts) == 25
        assert refit_anchor_index(ts[30:]) == 0  # history starting after the anchor: anchored at its first bar
        assert [refit_block_start(t, 25) for t in (25, 87, 88, 150, 151)] == [25, 25, 88, 88, 151]


class TestBarValidation:
    @pytest.mark.parametrize(
        "mutate, reason",
        [
            (lambda b: b.__setitem__("close", float("nan")), "invalid_bars"),
            (lambda b: b.__setitem__("high", float("inf")), "invalid_bars"),
            (lambda b: b.__setitem__("low", -1.0), "invalid_bars"),
            (lambda b: b.__setitem__("high", b["low"] * 0.5), "invalid_bars"),
            (lambda b: b.__setitem__("open", b["high"] * 1.1), "invalid_bars"),
        ],
    )
    def test_a_malformed_bar_refuses_the_series(self, mutate, reason):
        from risk.vol_targeting import evaluate

        bars = _calm()
        mutate(bars[-5])
        d = evaluate(bars, now=time.time())
        assert d.state.startswith(f"fallback:{reason}")
        assert d.factor == 1.0

    def test_non_increasing_timestamps_refuse(self):
        from risk.vol_targeting import evaluate

        bars = _calm()
        bars[-3]["ts"] = bars[-4]["ts"]
        d = evaluate(bars, now=time.time())
        assert d.state.startswith("fallback:invalid_bars")
        assert d.factor == 1.0

    @pytest.mark.parametrize("bad", [float("nan"), 0.0, -5.0, float("inf")])
    def test_a_malformed_previous_close_refuses_the_series(self, bad):
        from risk.vol_targeting import evaluate

        bars = _calm()
        for b, prev in zip(bars[1:], bars[:-1], strict=True):
            b["prev_close"] = prev["close"]
        bars[0]["prev_close"] = bars[0]["open"]
        bars[-2]["prev_close"] = bad
        d = evaluate(bars, now=time.time())
        assert d.state.startswith("fallback:invalid_bars")
        assert d.factor == 1.0

    def test_a_supplied_previous_close_is_used_for_the_gap(self):
        """T10's C_prev is the previous session in TIME (a weekend stub included), which a
        provider may know when the series it hands over does not contain that session."""
        from risk.vol_targeting import evaluate

        bars = _bars(list(_regimes(700)), gap=0.4)
        plain = evaluate(bars, now=time.time())
        for b, prev in zip(bars[1:], bars[:-1], strict=True):
            b["prev_close"] = prev["close"]
        bars[0]["prev_close"] = bars[0]["open"]  # gap 0, as with no previous bar
        same = evaluate(bars, now=time.time())
        assert (same.factor, same.forecast_vol, same.target_vol) == (plain.factor, plain.forecast_vol, plain.target_vol)
        bars[-1]["prev_close"] = bars[-1]["open"] * 1.03  # a 3% gap the series alone does not show
        moved = evaluate(bars, now=time.time())
        assert moved.state == "active"
        assert moved.forecast_vol > plain.forecast_vol

    def test_flat_bars_are_floored_and_counted_not_dropped(self):
        """O=H=L=C rows (63 in the committed XAUUSD series since 2020) are kept, at v = 1e-8."""
        from risk.vol_targeting import evaluate

        bars = _calm()
        for i in (50, 120, 200):
            px = bars[i - 1]["close"]
            bars[i].update(open=px, high=px, low=px, close=px)
        d = evaluate(bars, now=time.time())
        assert d.state == "active"
        assert d.floor_hits == 3
        assert d.sessions == len(bars)
        assert math.isfinite(d.forecast_vol) and math.isfinite(d.target_vol)

    def test_too_many_floored_bars_fall_back(self):
        from risk.vol_targeting import evaluate

        bars = _calm()
        for i in range(1, len(bars), 5):
            px = bars[i - 1]["close"]
            bars[i].update(open=px, high=px, low=px, close=px)
        d = evaluate(bars, now=time.time())
        assert d.state.startswith("fallback:too_many_floored_bars")
        assert d.factor == 1.0

    @pytest.mark.parametrize("tail", [1, 3, 10])
    def test_a_trailing_run_of_flat_bars_falls_back_to_one(self, tail):
        """A dead feed's flat tail is floored at 1e-8 and looks calm. Unguarded, that SIZES UP
        (the research function below has no guard, and reaches the 2.0 cap at 10 bars); with
        the guard, any floored bar the latest forecast reads gives the 1.0 fallback."""
        from risk.vol_targeting import evaluate, t10_series

        bars = _calm()
        unfloored = t10_series(bars)["factor"][-1]
        px = bars[-tail - 1]["close"]
        for b in bars[-tail:]:
            b.update(open=px, high=px, low=px, close=px)
        assert t10_series(bars)["factor"][-1] > max(unfloored, 1.0), "precondition: unguarded, this tail sizes up"
        d = evaluate(bars, now=time.time())
        assert d.state.startswith("fallback:floored_recent_bars"), d.state
        assert d.factor == 1.0

    @staticmethod
    def _one_flat_bar(position):
        """``_calm()`` with ONE flat bar ``position`` sessions from the end (1 = the latest); the
        later bars are rescaled with it, so the flattening adds no gap and every other bar's
        variance is unchanged."""
        bars = _calm()
        i = len(bars) - position
        px = bars[i - 1]["close"]
        scale = px / bars[i]["close"]
        bars[i].update(open=px, high=px, low=px, close=px)
        for b in bars[i + 1 :]:
            for k in ("open", "high", "low", "close"):
                b[k] *= scale
        return bars

    def test_a_floored_bar_anywhere_in_the_forecasts_window_falls_back(self):
        """The latest forecast reads v[t-21..t] (HAR_MONTHLY = 22 sessions): oldest one included."""
        from risk.vol_targeting import HAR_MONTHLY, evaluate

        for position in (1, 5, HAR_MONTHLY):
            d = evaluate(self._one_flat_bar(position), now=time.time())
            assert d.state.startswith("fallback:floored_recent_bars"), (position, d.state)
            assert d.factor == 1.0

    def test_a_floored_bar_just_outside_the_window_does_not_trigger_the_guard(self):
        """Control (passes without the guard too): one session past the window is history only."""
        from risk.vol_targeting import HAR_MONTHLY, evaluate

        for position in (HAR_MONTHLY + 1, 200):
            d = evaluate(self._one_flat_bar(position), now=time.time())
            assert d.state == "active", (position, d.state)
            assert d.floor_hits == 1

    def test_the_guard_also_holds_on_the_cached_path(self):
        """``forecast_and_target`` is the documented cacheable half; it must refuse too."""
        from risk.vol_targeting import VolTargetingUnavailable, forecast_and_target

        with pytest.raises(VolTargetingUnavailable, match="floored_recent_bars"):
            forecast_and_target(self._one_flat_bar(1))


class TestFactorClip:
    def test_calm_is_capped_at_two(self):
        from risk.vol_targeting import MAX_FACTOR, clip_factor

        assert MAX_FACTOR == 2.0
        assert clip_factor(0.02, 0.001) == 2.0

    def test_rough_scales_down_proportionally(self):
        from risk.vol_targeting import clip_factor

        assert clip_factor(0.01, 0.04) == pytest.approx(0.25)

    def test_never_below_zero(self):
        from risk.vol_targeting import clip_factor

        assert clip_factor(1e-12, 1.0) >= 0.0

    @pytest.mark.parametrize(
        "target, forecast",
        [
            (0.01, 0.0),
            (0.01, -0.01),
            (0.0, 0.01),
            (float("nan"), 0.01),
            (0.01, float("nan")),
            (float("inf"), 0.01),
            (0.01, float("inf")),
            (1e300, 1e-300),
        ],
    )
    def test_a_ratio_that_is_not_a_finite_positive_number_refuses_instead_of_clipping(self, target, forecast):
        """clip(inf) is 2.0: a forecast of zero would otherwise be a silent 2x size-up."""
        from risk.vol_targeting import VolTargetingUnavailable, clip_factor

        with pytest.raises(VolTargetingUnavailable):
            clip_factor(target, forecast)


class TestRegimes:
    def test_calm_market_sizes_up_but_never_past_two(self):
        from risk.vol_targeting import evaluate

        d = evaluate(_calm(), now=time.time())
        assert d.state == "active"
        assert d.forecast_vol < d.target_vol
        assert 1.0 < d.factor <= 2.0

    def test_rough_market_sizes_down(self):
        from risk.vol_targeting import evaluate

        d = evaluate(_rough(), now=time.time())
        assert d.state == "active"
        assert d.forecast_vol > d.target_vol
        assert 0.0 <= d.factor < 1.0

    def test_records_what_it_measured(self):
        from risk.vol_targeting import evaluate

        now = time.time()
        d = evaluate(_rough(), now=now)
        det = d.as_details()
        for k in ("state", "factor", "forecast_vol", "target_vol", "data_age_days", "sessions", "floor_hits"):
            assert k in det
        assert det["data_age_days"] == pytest.approx(1.0, abs=1e-6)


class TestFallbacks:
    def test_below_the_hard_minimum_refuses_without_fitting(self):
        from risk.vol_targeting import MIN_SESSIONS, evaluate

        assert MIN_SESSIONS == 529  # first block with 250 training rows (277) + 252 forecasts
        d = evaluate(_calm()[-(MIN_SESSIONS - 1) :], now=time.time())
        assert d.state == "fallback:short_history"
        assert d.factor == 1.0

    def test_history_after_the_anchor_needs_567_sessions(self):
        """Anchored at its first bar, the first block with 250 training rows starts at 315
        (5 x 63), so 252 forecasts exist only from session 567."""
        from risk.vol_targeting import evaluate

        bars = _calm()
        assert evaluate(bars[-566:], now=time.time()).state == "fallback:short_history"
        assert evaluate(bars[-567:], now=time.time()).state == "active"

    def test_the_hard_minimum_is_enough_when_a_block_starts_at_277(self):
        from risk.vol_targeting import MIN_SESSIONS, evaluate

        bars = _anchored(MIN_SESSIONS, 25)  # 25 + 4 x 63 = 277
        assert evaluate(bars[:-1], now=bars[-2]["ts"] + DAY).state == "fallback:short_history"
        assert evaluate(bars, now=bars[-1]["ts"] + DAY).state == "active"

    def test_stale_bars(self):
        from risk.vol_targeting import MAX_BAR_AGE_DAYS, evaluate

        bars = _calm()
        now = bars[-1]["ts"] + (MAX_BAR_AGE_DAYS + 0.5) * DAY
        d = evaluate(bars, now=now)
        assert d.state == "fallback:stale_bars"
        assert d.factor == 1.0
        assert d.data_age_days == pytest.approx(MAX_BAR_AGE_DAYS + 0.5)

    def test_a_weekend_is_not_stale(self):
        from risk.vol_targeting import evaluate

        bars = _calm()
        d = evaluate(bars, now=bars[-1]["ts"] + 3.9 * DAY)  # Friday bar, Monday evening
        assert d.state == "active"

    def test_a_bar_from_the_future_refuses(self):
        from risk.vol_targeting import evaluate

        bars = _calm()
        d = evaluate(bars, now=bars[-1]["ts"] - 2 * DAY)
        assert d.state.startswith("fallback:")
        assert d.factor == 1.0

    def test_empty_or_unreadable_input(self):
        from risk.vol_targeting import evaluate

        for raw in (None, [], "bars", [{"ts": 1.0}], 42):
            d = evaluate(raw, now=time.time())
            assert d.state.startswith("fallback:")
            assert d.factor == 1.0

    def test_dataframe_input_is_accepted(self):
        import pandas as pd

        from risk.vol_targeting import evaluate

        bars = _rough()
        frame = pd.DataFrame(bars)
        assert evaluate(frame, now=time.time()).factor == pytest.approx(evaluate(bars, now=time.time()).factor)


class TestNoLookAhead:
    """Appending future bars must never change a value already computed for the past."""

    def test_variance_forecast_and_target_are_prefix_stable(self):
        from risk.vol_targeting import t10_series

        full = _anchored(760, 25, seed=3)
        n = 640
        p, f = t10_series(full[:n]), t10_series(full)
        for k in ("v", "F", "target", "factor"):
            np.testing.assert_array_equal(p[k], f[k][:n])
        assert np.isfinite(p["target"]).sum() > 50  # not vacuous

    def test_evaluate_on_a_prefix_equals_evaluate_before_the_future_arrived(self):
        from risk.vol_targeting import evaluate

        full = _bars([0.01] * 640 + [0.04] * 60, seed=5)
        now = full[639]["ts"] + DAY
        a = evaluate(full[:640], now=now)
        future_regime = evaluate(full, now=full[-1]["ts"] + DAY)
        assert a.state == "active"
        assert future_regime.factor != a.factor  # the future really is different
        again = evaluate(full[:640], now=now)
        assert (again.factor, again.forecast_vol, again.target_vol) == (a.factor, a.forecast_vol, a.target_vol)


class TestPurity:
    def test_module_does_no_io_and_imports_no_ml(self):
        import ast
        import pathlib

        import risk.vol_targeting as m

        tree = ast.parse(pathlib.Path(m.__file__).read_text())
        banned = {"os", "io", "socket", "requests", "urllib", "pathlib", "subprocess", "ml", "brokers", "logging"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            assert not banned.intersection(names), names
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not {"open", "print", "input"} & called


# ═════════════════════════════════════════════════════════════════════════════
# RiskManager.size_order
# ═════════════════════════════════════════════════════════════════════════════


def _case(**over):
    c = {"equity": 100_000.0, "prob": 0.55, "conf": 0.7, "mid": 3300.0, "stop": None, "direction": "long"}
    c.update(over)
    return c


@pytest.fixture
def off(monkeypatch):
    monkeypatch.delenv("RISK_VOL_TARGETING_ENABLED", raising=False)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("RISK_VOL_TARGETING_ENABLED", "true")


def _rm(provider=None):
    from risk.manager import RiskManager

    return RiskManager(initial_balance=100_000.0, daily_bar_provider=provider)


def _off_result(case):
    """Today's sizing for ``case``: the switch is forced off for this one call."""
    import os

    from risk.manager import RiskManager

    saved = os.environ.pop("RISK_VOL_TARGETING_ENABLED", None)
    try:
        return grid.size(RiskManager(initial_balance=100_000.0), case)
    finally:
        if saved is not None:
            os.environ["RISK_VOL_TARGETING_ENABLED"] = saved


class TestSwitchOff:
    @pytest.mark.parametrize("value", [None, "false", "0", "no", "", "maybe"])
    def test_sizing_is_byte_identical_to_the_recorded_pre_change_baseline(self, monkeypatch, value):
        if value is None:
            monkeypatch.delenv("RISK_VOL_TARGETING_ENABLED", raising=False)
        else:
            monkeypatch.setenv("RISK_VOL_TARGETING_ENABLED", value)
        recorded = json.loads(grid.BASELINE.read_text())
        assert len(recorded) == 810
        now = grid.record()
        mismatched = [k for k in recorded if recorded[k] != now[k]]
        assert not mismatched, mismatched[:5]

    def test_the_provider_is_never_called_and_nothing_is_multiplied(self, off):
        calls = []

        def provider(symbol):
            calls.append(symbol)
            return _violent()

        r = grid.size(_rm(provider), _case())
        assert calls == []
        assert r.vol_f == 1.0
        assert r.vol_targeting.get("state") == "off"
        assert r.notional_usd == _off_result(_case()).notional_usd


class TestSwitchOn:
    def test_calm_sizes_up_never_above_two_x(self, on):
        case = _case(prob=0.55, conf=0.3)  # $1,250 off: 2x stays under the $5,000 position cap
        base = _off_result(case)
        r = grid.size(_rm(lambda s: _calm()), case)
        assert r.vol_targeting["state"] == "active"
        assert 1.0 < r.vol_f <= 2.0
        assert r.notional_usd > base.notional_usd
        assert r.notional_usd <= 2.0 * base.notional_usd + 0.01
        assert r.notional_usd == pytest.approx(base.notional_usd * r.vol_f, abs=0.02)

    def test_calm_never_passes_the_position_cap(self, on):
        from risk.manager import RiskManager

        case = _case(prob=0.9, conf=0.95)
        cap = RiskManager(initial_balance=100_000.0).effective_position_cap_pct()[0]
        base = _off_result(case)
        assert base.notional_usd == pytest.approx(case["equity"] * cap, abs=0.01), "case must start at the cap"
        r = grid.size(_rm(lambda s: _calm()), case)
        assert r.vol_f > 1.0
        assert r.notional_usd <= case["equity"] * cap + 0.01

    def test_calm_never_passes_the_loss_at_stop_cap(self, on):
        from risk.manager import RiskManager

        case = _case(prob=0.7, stop=0.5)  # 50% stop: the loss-at-stop cap binds
        cap = RiskManager(initial_balance=100_000.0).effective_position_cap_pct()[0]
        r = grid.size(_rm(lambda s: _calm()), case)
        assert r.vol_f > 1.0
        assert r.risk_usd <= case["equity"] * cap + 0.01

    def test_rough_sizes_down(self, on):
        case = _case()
        base = _off_result(case)
        r = grid.size(_rm(lambda s: _rough()), case)
        assert r.vol_targeting["state"] == "active"
        assert r.vol_f < 1.0
        assert r.notional_usd < base.notional_usd

    def test_the_minimum_position_refusal_still_fires_when_sized_down(self, on):
        case = _case(prob=0.55, conf=0.3)  # $1,250 off; the minimum is $100
        assert _off_result(case).approved
        r = grid.size(_rm(lambda s: _violent()), case)
        assert r.quantity == 0.0
        assert r.reason.startswith("below_min_position:")
        assert r.risk_approval_token == ""
        assert r.vol_targeting["state"] == "active" and r.vol_targeting["factor"] < 0.1

    def test_details_and_log_line(self, on, caplog):
        caplog.set_level(logging.INFO, logger="risk.manager")
        r = grid.size(_rm(lambda s: _rough()), _case())
        d = r.vol_targeting
        assert d["factor"] == r.vol_f
        assert d["forecast_vol"] > d["target_vol"] > 0
        assert d["data_age_days"] == pytest.approx(1.0, abs=0.01)
        sized = [m for m in caplog.messages if m.startswith("SIZED ")]
        assert sized and "vol=" in sized[-1] and "vol_state=active" in sized[-1]

    def test_a_later_refusal_still_reports_the_vol_state(self, on):
        # tick_mid_unavailable is decided after the factor was computed: the
        # refusal must say what the factor was, not "off".
        r = grid.size(_rm(lambda s: _rough()), _case(mid=float("nan")))
        assert r.quantity == 0.0
        assert r.reason == "tick_mid_unavailable"
        assert r.vol_targeting["state"] == "active"
        assert r.vol_targeting["factor"] < 1.0

    def test_the_provider_is_asked_for_the_signals_symbol(self, on):
        seen = []
        grid.size(_rm(lambda s: seen.append(s) or _rough()), _case())
        assert seen == ["XAU_USD"]


class TestSwitchOnFallbacks:
    """Never size up when the forecast cannot be computed; log ERROR; say why."""

    def _assert_fallback(self, r, caplog, reason_prefix):
        base = _off_result(_case())
        assert r.vol_f == 1.0
        assert r.vol_targeting["state"].startswith(f"fallback:{reason_prefix}"), r.vol_targeting
        assert r.notional_usd == base.notional_usd
        assert r.quantity == base.quantity
        errors = [rec for rec in caplog.records if rec.levelno >= logging.ERROR and "vol" in rec.getMessage().lower()]
        assert errors, "a fallback must be logged at ERROR"
        assert reason_prefix in errors[-1].getMessage()

    def test_no_provider_wired(self, on, caplog):
        self._assert_fallback(grid.size(_rm(None), _case()), caplog, "no_provider")

    def test_provider_raises(self, on, caplog):
        def boom(symbol):
            raise ConnectionError("redis down")

        self._assert_fallback(grid.size(_rm(boom), _case()), caplog, "provider_error")

    def test_short_history(self, on, caplog):
        self._assert_fallback(grid.size(_rm(lambda s: _calm()[-100:]), _case()), caplog, "short_history")

    def test_stale_bars(self, on, caplog):
        stale = _bars([0.01] * 670 + [0.003] * 30, end_ts=time.time() - 30 * DAY)
        self._assert_fallback(grid.size(_rm(lambda s: stale), _case()), caplog, "stale_bars")

    @pytest.mark.parametrize("tail", [1, 3, 10])
    def test_a_dead_feeds_flat_tail_is_sized_at_one_never_up(self, on, caplog, tail):
        bars = _calm()
        px = bars[-tail - 1]["close"]
        for b in bars[-tail:]:
            b.update(open=px, high=px, low=px, close=px)
        self._assert_fallback(grid.size(_rm(lambda s: bars), _case()), caplog, "floored_recent_bars")

    def test_nan_bars(self, on, caplog):
        bars = _calm()
        bars[-1]["close"] = float("nan")
        self._assert_fallback(grid.size(_rm(lambda s: bars), _case()), caplog, "invalid_bars")

    def test_a_fallback_from_the_module_that_claims_more_than_one_is_clamped(self, on, caplog, monkeypatch):
        """Mutation guard: the manager's min(1.0, ...) must hold whatever evaluate returns."""
        import risk.vol_targeting as vt

        monkeypatch.setattr(
            vt, "evaluate", lambda bars, now: vt.VolTargetDecision(state="fallback:injected", factor=1.7)
        )
        r = grid.size(_rm(lambda s: _calm()), _case())
        assert r.vol_f <= 1.0
        assert r.notional_usd <= _off_result(_case()).notional_usd

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -0.5, 2.5])
    def test_a_non_finite_or_out_of_range_active_factor_never_reaches_the_notional(self, on, caplog, monkeypatch, bad):
        import risk.vol_targeting as vt

        monkeypatch.setattr(
            vt,
            "evaluate",
            lambda bars, now: vt.VolTargetDecision(state="active", factor=bad, forecast_vol=0.01, target_vol=0.01),
        )
        r = grid.size(_rm(lambda s: _calm()), _case())
        assert math.isfinite(r.notional_usd)
        assert r.vol_f == 1.0
        assert r.vol_targeting["state"].startswith("fallback:")
        assert r.notional_usd == _off_result(_case()).notional_usd

    def test_evaluate_raising_is_a_fallback_not_a_crash(self, on, caplog, monkeypatch):
        import risk.vol_targeting as vt

        def kaboom(bars, now):
            raise RuntimeError("bug")

        monkeypatch.setattr(vt, "evaluate", kaboom)
        self._assert_fallback(grid.size(_rm(lambda s: _calm()), _case()), caplog, "error")
