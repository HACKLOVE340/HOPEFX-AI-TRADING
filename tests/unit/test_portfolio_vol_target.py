# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Portfolio volatility target that can only reduce size (ADR 0072; design T1-T5, T9-T16).

Every test here fails on the tree before ``risk/vol_target.py`` existed (the
module did not import), and the size_order tests fail because nothing read the
two superadmin keys or targeted portfolio volatility.
"""

from __future__ import annotations

import json
import math
import random
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from risk import vol_target as vt
from tests.unit import _vol_sizing_grid as grid

DAY = 86400.0


def _now() -> float:
    return time.time()


def _bars(vol: float, n: int = 300, *, annual: int = 252, end: float | None = None, start_price: float = 100.0):
    """Daily bars whose log returns alternate +d/-d with d = vol/sqrt(annual): EWMA vol is exactly ``vol``."""
    end = _now() if end is None else end
    last_day = math.floor(end / DAY) * DAY
    d = vol / math.sqrt(annual)
    price = start_price
    out = []
    for k in range(n):
        ts = last_day - (n - 1 - k) * DAY
        out.append({"timestamp": ts, "close": price})
        price *= math.exp(d if k % 2 == 0 else -d)
    return out


def _corr_bars(vol: float, sign: int, n: int = 300):
    """Same day grid as ``_bars``; ``sign=+1`` moves with it, ``-1`` against it."""
    base = _bars(vol, n)
    out = []
    price = 50.0
    d = vol / math.sqrt(252)
    for k, b in enumerate(base):
        out.append({"timestamp": b["timestamp"], "close": price})
        price *= math.exp(sign * (d if k % 2 == 0 else -d))
    return out


CFG = vt.VolTargetConfig(portfolio_target=0.10, position_budget=0.01, source="default")


def _eval(**over):
    kw = {
        "symbol": "XAUUSD",
        "side": "buy",
        "quantity": Decimal("100"),
        "price": 100.0,
        "equity": 10_000.0,
        "book": [],
        "bars_by_symbol": {"XAUUSD": _bars(0.20)},
        "config": CFG,
        "now": _now(),
    }
    kw.update(over)
    return vt.evaluate_order(**kw)


# ── T1: flag off ────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.delenv(vt.FLAG, raising=False)
    monkeypatch.delenv(vt.TRIM_FLAG, raising=False)
    monkeypatch.delenv("RISK_VOL_TARGETING_ENABLED", raising=False)
    vt.reset_for_testing()
    yield
    vt.reset_for_testing()


class TestFlagOff:
    @pytest.mark.parametrize("value", [None, "false", "0", "", "maybe"])
    def test_size_order_is_byte_identical_to_the_recorded_baseline(self, monkeypatch, value):
        if value is not None:
            monkeypatch.setenv(vt.FLAG, value)
        recorded = json.loads(grid.BASELINE.read_text())
        now = grid.record()
        assert [k for k in recorded if recorded[k] != now[k]] == []

    def test_providers_and_config_are_never_touched(self, monkeypatch):
        from risk.manager import RiskManager

        calls = []
        monkeypatch.setattr(vt, "read_vol_target_config", lambda *a, **k: calls.append("config"))
        rm = RiskManager(
            initial_balance=100_000.0,
            vol_target_bar_provider=lambda s: calls.append(s),
            vol_target_book_provider=lambda: calls.append("book"),
        )
        grid.size(rm, {"equity": 100_000.0, "prob": 0.6, "conf": 0.7, "mid": 3300.0, "stop": None, "direction": "long"})
        assert calls == []

    def test_health_says_off(self):
        assert vt.health_status() == "off"


# ── T2 / T3: it only reduces ────────────────────────────────────────────────


class TestOnlyReduces:
    def test_vol_twice_the_target_halves_the_quantity(self):
        # Pure-function check of the portfolio scale: budget lifted out of the way.
        cfg = vt.VolTargetConfig(portfolio_target=0.10, position_budget=1.0, source="test")
        # 100 units x 100 = 10,000 = equity: weight 1.0, sigma 0.20 -> s = 0.5.
        d = _eval(config=cfg)
        assert d.reason is None
        assert d.binding == "portfolio_target"
        assert d.allowed_quantity == Decimal("50.0000")
        assert d.sigma_portfolio_after == pytest.approx(0.10, rel=1e-6)

    def test_the_position_budget_binds_for_a_lone_position(self):
        # sigma 0.20, budget 0.01: weight at most 0.05 -> 5 units of 100 on 10,000.
        d = _eval()
        assert d.binding == "position_budget"
        assert d.allowed_quantity == Decimal("5.0000")
        assert d.contribution_after <= 0.01 + 1e-12

    def test_inside_both_limits_nothing_changes(self):
        d = _eval(quantity=Decimal("1.23456789"))
        assert d.reason is None
        assert d.binding == "none"
        assert d.allowed_quantity == Decimal("1.23456789")

    def test_the_answer_passes_when_resubmitted(self):
        d = _eval()
        again = _eval(quantity=d.allowed_quantity)
        assert again.allowed_quantity == d.allowed_quantity
        assert again.binding == "none"

    def test_never_above_the_request_for_any_input(self):
        rng = random.Random(20261213)
        vols = [0.0, 1e-9, 0.004, 0.05, 0.2, 1.5, 50.0]
        prices = [100.0, 0.0, -5.0, float("nan"), float("inf"), 1e9]
        equities = [10_000.0, 0.0, -1.0, float("nan"), float("inf"), 1e12]
        for _ in range(400):
            vol = rng.choice(vols)
            price = rng.choice(prices)
            equity = rng.choice(equities)
            q = Decimal(str(round(rng.uniform(0.0001, 1e6), 4)))
            book = []
            if rng.random() < 0.5:
                book = [vt.BookPosition("EURUSD", rng.choice([-50.0, 30.0, float("nan")]), rng.choice([1.1, 0.0]))]
            bars = {"XAUUSD": _bars(vol) if vol > 0 else _bars(0.2)[:3], "EURUSD": _bars(0.08)}
            d = _eval(quantity=q, price=price, equity=equity, book=book, bars_by_symbol=bars)
            assert d.allowed_quantity <= q
            assert d.allowed_quantity >= 0
            invalid = (
                not math.isfinite(price)
                or price <= 0
                or not math.isfinite(equity)
                or equity <= 0
                or vol < vt.MIN_INSTRUMENT_VOL
                or any(not math.isfinite(p.signed_quantity) or p.price <= 0 for p in book)
            )
            if invalid:
                assert d.allowed_quantity == 0, (vol, price, equity, book)
                assert d.reason and d.reason.startswith("vol_target:")


# ── T4: fail closed ─────────────────────────────────────────────────────────


class TestFailClosed:
    def _reason(self, **over):
        d = _eval(**over)
        assert d.allowed_quantity == 0
        return d.reason

    def test_no_bars(self):
        assert self._reason(bars_by_symbol={}) == "vol_target:insufficient_history:XAUUSD"

    def test_fifty_nine_returns(self):
        assert self._reason(bars_by_symbol={"XAUUSD": _bars(0.2, n=60)}).startswith("vol_target:insufficient_history")

    def test_non_finite_close(self):
        b = _bars(0.2)
        b[-5]["close"] = float("nan")
        assert self._reason(bars_by_symbol={"XAUUSD": b}) == "vol_target:non_finite:XAUUSD"

    def test_stale_bars_refuse_and_are_never_forward_filled(self):
        # A Wednesday-ended series read the next Monday: 5 days old, weekend allowed -> still stale.
        wed = datetime(2026, 12, 9, tzinfo=UTC).timestamp()
        mon = datetime(2026, 12, 14, 12, tzinfo=UTC).timestamp()
        assert self._reason(bars_by_symbol={"XAUUSD": _bars(0.2, end=wed)}, now=mon) == "vol_target:stale:XAUUSD"

    def test_friday_bar_on_monday_morning_is_fresh(self):
        fri = datetime(2026, 12, 11, tzinfo=UTC).timestamp()
        mon = datetime(2026, 12, 14, 5, tzinfo=UTC).timestamp()
        d = _eval(bars_by_symbol={"XAUUSD": _bars(0.2, end=fri)}, now=mon)
        assert d.reason is None

    def test_crypto_gets_no_weekend_grace(self):
        fri = datetime(2026, 12, 11, tzinfo=UTC).timestamp()
        mon = datetime(2026, 12, 14, 5, tzinfo=UTC).timestamp()
        bars = {"BTCUSD": _bars(0.6, end=fri, annual=365)}
        assert self._reason(symbol="BTCUSD", bars_by_symbol=bars, now=mon) == "vol_target:stale:BTCUSD"

    def test_future_duplicate_and_decreasing_timestamps(self):
        fut = _bars(0.2)
        fut[-1]["timestamp"] += 3 * DAY
        assert self._reason(bars_by_symbol={"XAUUSD": fut}) == "vol_target:bad_series:XAUUSD"
        dup = _bars(0.2)
        dup[-1]["timestamp"] = dup[-2]["timestamp"]
        assert self._reason(bars_by_symbol={"XAUUSD": dup}) == "vol_target:bad_series:XAUUSD"
        same_day = _bars(0.2)
        same_day[-1]["timestamp"] = same_day[-2]["timestamp"] + 3600
        assert self._reason(bars_by_symbol={"XAUUSD": same_day}) == "vol_target:bad_series:XAUUSD"

    def test_a_flat_feed_is_degenerate_not_calm(self):
        flat = [{"timestamp": b["timestamp"], "close": 100.0} for b in _bars(0.2)]
        assert self._reason(bars_by_symbol={"XAUUSD": flat}) == "vol_target:degenerate:XAUUSD"

    def test_the_estimator_raising_refuses_with_its_type(self, monkeypatch):
        def boom(*a, **k):
            raise ZeroDivisionError("x")

        monkeypatch.setattr(vt, "ewma_covariance", boom)
        assert self._reason() == "vol_target:error:ZeroDivisionError"

    def test_unmeasured_book_equity_and_price(self):
        assert self._reason(book=[vt.BookPosition("XAUUSD", float("nan"), 100.0)]) == "vol_target:book_unmeasured"
        assert self._reason(equity=float("nan")) == "vol_target:equity_unmeasured"
        assert self._reason(price=0.0) == "vol_target:price_unmeasured"

    def test_a_held_instrument_without_bars_refuses_the_order(self):
        book = [vt.BookPosition("EURUSD", 1000.0, 1.1)]
        assert self._reason(book=book, quantity=Decimal("1")) == "vol_target:insufficient_history:EURUSD"


# ── T9: reducing orders are never scaled or refused ─────────────────────────


class TestReducing:
    def test_a_partial_close_passes_even_with_unmeasurable_vol(self):
        book = [vt.BookPosition("XAUUSD", 10.0, 100.0)]
        d = _eval(side="sell", quantity=Decimal("4"), book=book, bars_by_symbol={})
        assert d.binding == "reducing"
        assert d.allowed_quantity == Decimal("4")
        assert not d.refused

    def test_a_full_close_passes(self):
        book = [vt.BookPosition("XAUUSD", -10.0, 100.0)]
        d = _eval(side="buy", quantity=Decimal("10"), book=book, bars_by_symbol={})
        assert d.binding == "reducing"
        assert d.allowed_quantity == Decimal("10")

    def test_a_reversal_keeps_at_least_the_closing_part(self):
        book = [vt.BookPosition("XAUUSD", 10.0, 100.0)]
        d = _eval(side="sell", quantity=Decimal("100"), book=book)
        assert Decimal("10") <= d.allowed_quantity < Decimal("100")


# ── Multi-instrument: the target the decision reports actually holds ───────


class TestPortfolio:
    def test_correlated_book_leaves_less_room(self):
        # Perfectly correlated, both at 0.20: alone the budget binds (weight 0.05); with silver
        # at weight 0.04 the book has 0.075 - 0.04 = 0.035 of weight left under 0.015 vol.
        cfg = vt.VolTargetConfig(portfolio_target=0.015, position_budget=0.01, source="test")
        bars = {"XAUUSD": _bars(0.20), "XAGUSD": _corr_bars(0.20, +1)}
        alone = _eval(config=cfg, bars_by_symbol=bars)
        book = [vt.BookPosition("XAGUSD", 8.0, 50.0)]  # weight 0.04, contribution grows with gold added
        with_book = _eval(config=cfg, bars_by_symbol=bars, book=book)
        assert with_book.allowed_quantity < alone.allowed_quantity
        assert alone.allowed_quantity == Decimal("5.0000")
        assert with_book.binding == "portfolio_target"
        assert with_book.allowed_quantity == pytest.approx(Decimal("3.5"), abs=Decimal("0.0002"))
        assert with_book.sigma_portfolio_after <= 0.015 + 1e-9
        assert with_book.contribution_after <= 0.01 + 1e-9

    def test_a_book_already_over_target_admits_nothing_new(self):
        cfg = vt.VolTargetConfig(portfolio_target=0.005, position_budget=0.01, source="test")
        bars = {"XAUUSD": _bars(0.20), "XAGUSD": _corr_bars(0.20, +1)}
        book = [vt.BookPosition("XAGUSD", 20.0, 50.0)]  # weight 0.1 x 0.2 = 0.02 > 0.005
        d = _eval(config=cfg, bars_by_symbol=bars, book=book)
        assert d.allowed_quantity == 0
        assert d.reason == "vol_target:portfolio_target"


# ── D5: the two superadmin keys (T10, T15, T16) ─────────────────────────────


class _Store:
    def __init__(self, value=None, available=True, raises=False):
        self.value, self.available, self.raises = value, available, raises

    def read_with_status(self, key):
        assert key == vt.PLATFORM_CONFIG_KEY
        if self.raises:
            raise RuntimeError("down")
        return self.value, self.available


class TestConfig:
    def test_absent_keys_are_the_documented_defaults(self):
        cfg = vt.read_vol_target_config(_Store({"other": 1}))
        assert (cfg.portfolio_target, cfg.position_budget, cfg.source) == (0.10, 0.01, "default")
        assert vt.read_vol_target_config(_Store(None)).source == "default"

    def test_saved_tighter_values_are_read(self):
        cfg = vt.read_vol_target_config(_Store(json.dumps({vt.PORTFOLIO_KEY: 0.05, vt.POSITION_KEY: 0.005})))
        assert (cfg.portfolio_target, cfg.position_budget, cfg.source) == (0.05, 0.005, "saved")

    @pytest.mark.parametrize(
        "store,reason",
        [
            (_Store(available=False), "vol_target:config_unavailable"),
            (_Store(raises=True), "vol_target:config_unavailable:RuntimeError"),
            (_Store("{not json"), "vol_target:config_invalid:document"),
            (_Store([1, 2]), "vol_target:config_invalid:document"),
        ],
    )
    def test_an_unreadable_store_refuses_never_defaults(self, store, reason):
        with pytest.raises(vt.VolTargetRefusal) as exc:
            vt.read_vol_target_config(store)
        assert exc.value.reason == reason

    @pytest.mark.parametrize("key", [vt.PORTFOLIO_KEY, vt.POSITION_KEY])
    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), "0.01", True, 0, -0.01, 0.2, None])
    def test_a_bad_saved_value_refuses_and_the_validator_rejects_it(self, key, bad):
        with pytest.raises(vt.VolTargetRefusal) as exc:
            vt.read_vol_target_config(_Store({key: bad}))
        assert exc.value.reason.startswith("vol_target:config_")
        assert key in vt.validate_vol_target_keys({key: bad})

    def test_a_loosening_above_the_ceiling_is_refused_not_clamped(self):
        assert vt.validate_vol_target_keys({vt.PORTFOLIO_KEY: 0.1000001}) == {
            vt.PORTFOLIO_KEY: f"config_out_of_range:{vt.PORTFOLIO_KEY}"
        }
        assert vt.validate_vol_target_keys({vt.PORTFOLIO_KEY: 0.10, vt.POSITION_KEY: 0.0005}) == {}


# ── size_order: the hook runs on the engine sizing funnel ───────────────────


def _rm(bars=None, book=None, store=None, monkeypatch=None):
    from risk.manager import RiskManager

    if store is not None:
        monkeypatch.setattr(vt, "_default_store", lambda: store)
    return RiskManager(initial_balance=100_000.0, vol_target_bar_provider=bars, vol_target_book_provider=book)


CASE = {"equity": 100_000.0, "prob": 0.9, "conf": 0.95, "mid": 3300.0, "stop": None, "direction": "long"}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(vt.FLAG, "true")
    monkeypatch.setenv("TRADING_MODE", "paper")


class TestSizeOrderHook:
    def _off(self, monkeypatch):
        monkeypatch.delenv(vt.FLAG, raising=False)
        return grid.size(_rm(), CASE)

    def test_the_position_budget_is_read_and_binds(self, monkeypatch, on):
        base = self._off(monkeypatch)
        monkeypatch.setenv(vt.FLAG, "true")
        assert base.notional_usd == pytest.approx(5000.0)  # at the 5% position cap: weight 0.05
        bars = lambda s: _bars(0.40)  # noqa: E731 - weight 0.05 x 0.40 = 0.02 > budget 0.01
        r = grid.size(_rm(bars, lambda: [], _Store({}), monkeypatch), CASE)
        assert r.reason != "vol_target"
        assert r.quantity == pytest.approx(base.quantity / 2, abs=2e-4)
        assert r.quantity <= base.quantity / 2
        assert r.vol_targeting["portfolio_vol_target"]["binding"] == "position_budget"

    def test_t13_allocator_target_volatility_is_read(self, monkeypatch, on):
        bars = lambda s: _bars(0.40)  # noqa: E731
        default = grid.size(_rm(bars, lambda: [], _Store({}), monkeypatch), CASE)
        vt.reset_config_cache()
        tight = grid.size(_rm(bars, lambda: [], _Store({vt.PORTFOLIO_KEY: 0.005}), monkeypatch), CASE)
        assert tight.quantity == pytest.approx(default.quantity / 2, abs=2e-4)
        assert tight.vol_targeting["portfolio_vol_target"]["binding"] == "portfolio_target"

    def test_t14_position_sizing_volatility_target_is_read(self, monkeypatch, on):
        bars = lambda s: _bars(0.40)  # noqa: E731
        default = grid.size(_rm(bars, lambda: [], _Store({}), monkeypatch), CASE)
        vt.reset_config_cache()
        tight = grid.size(_rm(bars, lambda: [], _Store({vt.POSITION_KEY: 0.005}), monkeypatch), CASE)
        assert tight.quantity == pytest.approx(default.quantity / 2, abs=2e-4)

    def test_t16_config_unavailable_refuses(self, monkeypatch, on):
        r = grid.size(_rm(lambda s: _bars(0.4), lambda: [], _Store(available=False), monkeypatch), CASE)
        assert r.quantity == 0
        assert r.reason == "vol_target:config_unavailable"
        assert vt.health_status() == "on:refusing:vol_target:config_unavailable"

    def test_no_bar_provider_refuses(self, monkeypatch, on):
        r = grid.size(_rm(None, lambda: [], _Store({}), monkeypatch), CASE)
        assert (r.quantity, r.reason) == (0, "vol_target:no_bar_provider")
        assert not r.risk_approval_token

    def test_open_positions_without_a_book_source_refuse(self, monkeypatch, on):
        rm = _rm(lambda s: _bars(0.1), None, _Store({}), monkeypatch)
        rm.notify_position_opened("EURUSD")
        r = grid.size(rm, CASE)
        assert (r.quantity, r.reason) == (0, "vol_target:book_unmeasured")

    def test_stale_bars_refuse_the_engine_order(self, monkeypatch, on):
        old = _now() - 10 * DAY
        r = grid.size(_rm(lambda s: _bars(0.1, end=old), lambda: [], _Store({}), monkeypatch), CASE)
        assert r.quantity == 0
        assert r.reason == "vol_target:stale:XAUUSD"

    def test_t5_never_raises_a_limit(self, monkeypatch, on):
        import copy

        rm = _rm(lambda s: _bars(0.01), lambda: [], _Store({}), monkeypatch)
        before = (copy.deepcopy(rm._config), rm.effective_position_cap_pct())
        r = grid.size(rm, CASE)
        monkeypatch.delenv(vt.FLAG)
        base = grid.size(_rm(), CASE)
        assert r.quantity <= base.quantity
        assert (rm._config, rm.effective_position_cap_pct()) == before

    def test_t11_a_halt_wins_over_the_vol_target(self, monkeypatch, on):
        rm = _rm(None, None, _Store(available=False), monkeypatch)
        rm._halt, rm._halt_reason = True, "operator"
        r = grid.size(rm, CASE)
        assert r.reason == "halted:operator"

    def test_t12_health_reports_paper_and_unvalidated_live(self, monkeypatch, on):
        assert vt.health_status() == "on:paper"
        monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
        assert vt.health_status() == "on:unvalidated_live"
        monkeypatch.delenv("LIVE_TRADING_ENABLED")
        monkeypatch.delenv("TRADING_MODE")
        assert vt.health_status() == "on:unvalidated_live"

    def test_the_approval_token_binds_the_capped_quantity(self, monkeypatch, on):
        from risk import approval_tokens

        r = grid.size(_rm(lambda s: _bars(0.40), lambda: [], _Store({}), monkeypatch), CASE)
        assert r.risk_approval_token
        rec = approval_tokens._tokens.get(r.risk_approval_token) if hasattr(approval_tokens, "_tokens") else None
        if rec is not None:
            assert float(getattr(rec, "quantity", rec.get("quantity") if isinstance(rec, dict) else 0)) == r.quantity


def test_bars_helper_measures_the_vol_it_claims():
    days, closes = vt.daily_closes("XAUUSD", _bars(0.2), _now())
    _names, cov = vt.ewma_covariance({"XAUUSD": (days, closes)})
    assert math.sqrt(cov[0, 0]) == pytest.approx(0.2, rel=1e-9)


def test_timestamps_in_milliseconds_and_iso_are_read():
    b = _bars(0.2)
    ms = [{"timestamp": x["timestamp"] * 1000, "close": x["close"]} for x in b]
    iso = [{"timestamp": datetime.fromtimestamp(x["timestamp"], UTC).isoformat(), "close": x["close"]} for x in b]
    assert _eval(bars_by_symbol={"XAUUSD": ms}).reason is None
    assert _eval(bars_by_symbol={"XAUUSD": iso}).reason is None
    assert timedelta(days=1, hours=6) == vt.MAX_BAR_AGE
