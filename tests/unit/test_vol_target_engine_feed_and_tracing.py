# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The shared engine's vol target gets bars and a book; both engine paths size through the cap.

Three things are proven here (ADR 0072; design T6 and s.14):

* ``core/vol_target_engine_feed.py`` gives ``RiskManager.size_order`` daily bars
  from a cache (never a network call while sizing) and the shared paper book.
  A symbol with fresh bars is sized; gold, whose only daily history is the frozen
  export, keeps refusing ``vol_target:stale:XAUUSD``. Nothing adds a gold source.
* ``core/signal_engine.py::_assess_risk_and_size`` sizes through
  ``RiskManager.calculate_position_size`` and so through the cap, and returns
  ``None`` (no order) when the cap refuses.
* ``hopefx_engine.HopeFXEngine._execute_decision`` sizes through
  ``RiskManager.size_order``: a refusal sends nothing to the execution engine,
  and an allowed order is sent at the capped quantity.

Every test here fails on the tree before this commit (the feed module did not
exist; the tracing tests import it for their bar provider).
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import math
import time
from types import SimpleNamespace

import pytest

from risk import vol_target as vt

# Builds PaperTradingBrokers and writes broker.positions directly: in-memory only.
pytestmark = pytest.mark.usefixtures("paper_broker_in_memory")

DAY = 86400.0


def _bars(vol: float, n: int = 300, *, end: float | None = None, start: float = 100.0):
    """Alternating +d/-d log returns: EWMA vol is exactly ``vol`` (annualised 252)."""
    end = time.time() if end is None else end
    last = math.floor(end / DAY) * DAY
    d = vol / math.sqrt(252)
    price, out = start, []
    for k in range(n):
        out.append({"timestamp": last - (n - 1 - k) * DAY, "close": price})
        price *= math.exp(d if k % 2 == 0 else -d)
    return out


class _Store:
    def __init__(self, value=None, available=True):
        self.value, self.available = value, available

    def read_with_status(self, key):
        return self.value, self.available


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    for name in (vt.FLAG, vt.TRIM_FLAG, "RISK_VOL_TARGETING_ENABLED", "LIVE_TRADING_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vt, "_default_store", lambda: _Store({}))
    vt.reset_for_testing()
    yield
    vt.reset_for_testing()


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(vt.FLAG, "true")
    monkeypatch.setenv("TRADING_MODE", "paper")


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ── the bar cache ───────────────────────────────────────────────────────────


class TestDailyBarCache:
    def test_a_miss_answers_none_then_is_fetched_on_the_next_refresh(self):
        from core.vol_target_engine_feed import DailyBarCache

        fetched = []

        async def fetch(sym):
            fetched.append(sym)
            return _bars(0.1)

        cache = DailyBarCache(fetch)
        assert cache.provider("EUR_USD") is None  # never waits on the network
        assert fetched == []
        assert cache.watched == {"EURUSD"}
        assert _run(cache.refresh_once()) == {"EURUSD": "ok"}
        assert fetched == ["EURUSD"]
        assert len(cache.provider("EURUSD")) == 300

    def test_entries_older_than_the_cache_limit_are_not_served(self, monkeypatch):
        from core import vol_target_engine_feed as feed

        async def fetch(sym):
            return _bars(0.1)

        cache = feed.DailyBarCache(fetch, ["EURUSD"])
        _run(cache.refresh_once())
        real = time.monotonic()
        monkeypatch.setattr(feed.time, "monotonic", lambda: real + feed.MAX_CACHE_AGE_S + 1)
        assert cache.provider("EURUSD") is None

    def test_a_failed_or_empty_fetch_is_reported_and_serves_nothing(self):
        from core.vol_target_engine_feed import DailyBarCache

        async def fetch(sym):
            if sym == "ETHUSD":
                raise TimeoutError("feed down")
            return []

        cache = DailyBarCache(fetch, ["ETHUSD", "BTCUSD"])
        assert _run(cache.refresh_once()) == {"BTCUSD": "empty", "ETHUSD": "error:TimeoutError"}
        assert cache.provider("ETHUSD") is None and cache.provider("BTCUSD") is None

    def test_the_refresher_fetches_nothing_while_the_flag_is_off(self, monkeypatch):
        from core import vol_target_engine_feed as feed

        fetched = []

        async def fetch(sym):
            fetched.append(sym)
            return _bars(0.1)

        sleeps = []

        async def fake_sleep(s):
            sleeps.append(s)
            if len(sleeps) >= 3:
                raise asyncio.CancelledError

        monkeypatch.setattr(feed.asyncio, "sleep", fake_sleep)
        cache = feed.DailyBarCache(fetch, ["EURUSD", "XAUUSD"])
        with pytest.raises(asyncio.CancelledError):
            _run(cache.loop())
        assert fetched == []
        assert sleeps == [feed.REFRESH_S] * 3

    def test_the_refresher_fetches_while_the_flag_is_on(self, monkeypatch, on):
        from core import vol_target_engine_feed as feed

        fetched = []

        async def fetch(sym):
            fetched.append(sym)
            return _bars(0.1)

        async def stop(_s):
            raise asyncio.CancelledError

        monkeypatch.setattr(feed.asyncio, "sleep", stop)
        cache = feed.DailyBarCache(fetch, ["EURUSD", "XAUUSD"])
        with pytest.raises(asyncio.CancelledError):
            _run(cache.loop())
        assert fetched == ["EURUSD", "XAUUSD"]


# ── the shared book ─────────────────────────────────────────────────────────


def _paper_broker():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker()
    # Positions are placed straight into the in-memory book below. With a reachable
    # Redis (CI has one) the shared book is read through the Redis snapshot, which
    # never held them, so every test saw an empty book. The book reader is under
    # test here, not persistence.
    broker._redis_state = None
    return broker


def _put(broker, symbol, side, qty, entry):
    from brokers.base import Position

    broker.positions[symbol] = Position(
        id=symbol,
        symbol=symbol,
        side=side,
        quantity=qty,
        entry_price=entry,
        current_price=entry,
        unrealized_pnl=0.0,
    )
    broker.market_prices[symbol] = entry


class TestSharedBook:
    def test_long_and_short_positions_are_read_with_their_sign(self):
        from core.vol_target_engine_feed import shared_book_provider

        broker = _paper_broker()
        _put(broker, "EURUSD", "BUY", 1000.0, 1.10)
        _put(broker, "BTCUSD", "SELL", 0.5, 60000.0)
        book = sorted(shared_book_provider(lambda: broker)(), key=lambda b: b.symbol)
        assert [(b.symbol, b.signed_quantity) for b in book] == [("BTCUSD", -0.5), ("EURUSD", 1000.0)]
        assert all(b.price > 0 for b in book)

    def test_an_empty_paper_book_is_an_empty_list(self):
        from core.vol_target_engine_feed import shared_book_provider

        assert shared_book_provider(_paper_broker)() == []

    @pytest.mark.parametrize("broker", [None, object(), SimpleNamespace(_get_positions_sync=lambda: [])])
    def test_anything_but_the_paper_broker_refuses(self, broker):
        from core.vol_target_engine_feed import shared_book_provider

        with pytest.raises(vt.VolTargetRefusal) as exc:
            shared_book_provider(lambda: broker)()
        assert exc.value.reason == "vol_target:book_unmeasured"

    def test_a_broken_read_refuses(self, monkeypatch):
        from core.vol_target_engine_feed import shared_book_provider

        broker = _paper_broker()

        def boom():
            raise RuntimeError("state lost")

        monkeypatch.setattr(broker, "_get_positions_sync", boom)
        with pytest.raises(vt.VolTargetRefusal) as exc:
            shared_book_provider(lambda: broker)()
        assert exc.value.reason == "vol_target:book_unmeasured"


# ── RiskManager with the cache: what the engine actually sees ───────────────


def _signal(symbol, mid, direction="long"):
    from risk.manager import _MinimalSignal

    return _MinimalSignal(
        symbol=symbol,
        direction=direction,
        confidence=0.95,
        probability=0.9,
        tick_mid=mid,
        data_quality=1.0,
        tick_ts=time.time(),
        stop_loss_price=None,
        take_profit_price=None,
    )


def _repo_like_fetch():
    """Stands in for ``api.trading._vol_target_daily_bars``: EURUSD is fresh, gold only has the frozen export."""

    async def fetch(sym):
        if sym == "XAUUSD":
            return _bars(0.15, end=time.mktime((2024, 7, 9, 0, 0, 0, 0, 0, 0)))
        return _bars(0.40, start=1.10)

    return fetch


def _wired_rm(broker):
    from core.vol_target_engine_feed import DailyBarCache, shared_book_provider
    from risk.manager import RiskManager

    cache = DailyBarCache(_repo_like_fetch(), ["EURUSD", "XAUUSD"])
    _run(cache.refresh_once())
    rm = RiskManager(initial_balance=100_000.0)
    rm.set_vol_target_providers(bars=cache.provider, book=shared_book_provider(lambda: broker))
    return rm


class TestEngineSizingWithTheFeed:
    def test_a_symbol_with_fresh_bars_is_sized_and_capped(self, on):
        rm = _wired_rm(_paper_broker())
        r = rm.size_order(_signal("EUR_USD", 1.10), equity_override=100_000.0)
        assert r.quantity > 0, r.reason
        pvt = r.vol_targeting["portfolio_vol_target"]
        assert pvt["binding"] in ("position_budget", "portfolio_target")
        assert float(pvt["requested_quantity"]) > r.quantity

    def test_gold_keeps_refusing_as_stale(self, on):
        rm = _wired_rm(_paper_broker())
        r = rm.size_order(_signal("XAU_USD", 3300.0), equity_override=100_000.0)
        assert (r.quantity, r.reason) == (0, "vol_target:stale:XAUUSD")
        assert not r.risk_approval_token

    def test_a_held_position_without_bars_refuses_the_new_order(self, on):
        broker = _paper_broker()
        _put(broker, "ETHUSD", "BUY", 1.0, 3000.0)  # the cache never fetched ETHUSD
        rm = _wired_rm(broker)
        r = rm.size_order(_signal("EUR_USD", 1.10), equity_override=100_000.0)
        assert r.quantity == 0
        assert r.reason == "vol_target:insufficient_history:ETHUSD"

    def test_with_the_flag_off_the_feed_is_never_read(self, monkeypatch):
        from risk.manager import RiskManager

        calls = []
        rm = RiskManager(initial_balance=100_000.0)
        rm.set_vol_target_providers(bars=lambda s: calls.append(s), book=lambda: calls.append("book"))
        r = rm.size_order(_signal("EUR_USD", 1.10), equity_override=100_000.0)
        assert calls == []
        assert "portfolio_vol_target" not in (r.vol_targeting or {})


class TestWire:
    def test_wire_installs_both_providers_and_starts_the_refresher(self):
        pytest.importorskip("fastapi")
        from core.vol_target_engine_feed import DailyBarCache, wire
        from risk.manager import RiskManager

        async def go():
            s = SimpleNamespace(risk_manager=RiskManager(initial_balance=100_000.0), broker=None, background_tasks=[])
            cache = wire(s)
            try:
                assert isinstance(cache, DailyBarCache) and s.vol_target_bar_cache is cache
                assert "XAUUSD" in cache.watched
                assert len(s.background_tasks) == 1
            finally:
                for t in s.background_tasks:
                    t.cancel()

        _run(go())

    def test_wire_without_a_risk_manager_does_nothing(self):
        from core.vol_target_engine_feed import wire

        assert wire(SimpleNamespace(risk_manager=None)) is None


# ── T6: the two engine paths size through the cap ───────────────────────────


class TestSignalEnginePath:
    def test_assess_risk_and_size_calls_calculate_position_size(self):
        from core import signal_engine

        tree = ast.parse(inspect.getsource(signal_engine._assess_risk_and_size))
        calls = [
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
            if n.func.value.id == "risk_manager"
        ]
        assert "calculate_position_size" in calls

    def test_calculate_position_size_runs_the_cap(self, monkeypatch, on):
        rm = _wired_rm(_paper_broker())
        seen = []
        real = rm._apply_portfolio_vol_target

        def spy(*a, **k):
            seen.append(a[0] if a else k.get("symbol"))
            return real(*a, **k)

        monkeypatch.setattr(rm, "_apply_portfolio_vol_target", spy)
        r = rm.calculate_position_size(
            symbol="XAU_USD", entry_price=3300.0, account_equity=100_000.0, data_quality=1.0, tick_ts=time.time()
        )
        assert seen, "calculate_position_size did not reach the portfolio vol target"
        assert r.quantity == 0 and r.reason == "vol_target:stale:XAUUSD"

    def test_a_refused_cap_means_no_order_from_the_signal_engine(self, monkeypatch, on):
        from core import signal_engine

        broker = _paper_broker()
        rm = _wired_rm(broker)
        reached = []
        real = rm.calculate_position_size

        def spy(**kw):
            kw.setdefault("data_quality", 1.0)  # the orchestrator is not wired in a unit test
            r = real(**kw)
            reached.append(r)
            return r

        monkeypatch.setattr(rm, "calculate_position_size", spy)
        monkeypatch.setattr(rm, "assess_risk", lambda *a, **k: SimpleNamespace(can_trade=True, messages=[]))
        monkeypatch.setattr(signal_engine, "_run_signal_filter", lambda *a, **k: True)
        monkeypatch.setattr(signal_engine, "_resolve_execution_sl_tp", lambda *a, **k: (None, None))
        monkeypatch.setattr(signal_engine, "_compute_signal_strength", lambda *a, **k: 0.9)
        monkeypatch.setattr(signal_engine, "_estimate_annualised_volatility", lambda *a, **k: 0.15)

        async def account_info():
            return {"equity": 100_000.0}

        async def positions():
            return []

        monkeypatch.setattr(broker, "get_account_info", account_info)
        monkeypatch.setattr(broker, "get_positions", positions)
        qty = _run(signal_engine._assess_risk_and_size(broker, rm, "XAU_USD", "long", {"entry_price": 3300.0}, None))
        assert qty is None
        assert reached and reached[0].reason == "vol_target:stale:XAUUSD"


class TestShortsAreSizedAsShorts:
    """Both engines sized every decision as long; the cap, the stop and the token now see the real side."""

    def _signal_engine_kwargs(self, monkeypatch, direction):
        from core import signal_engine

        seen = {}

        def calc(**kw):
            seen.update(kw)
            return SimpleNamespace(approved=False, reason="test stop")

        rm = SimpleNamespace(
            assess_risk=lambda *a, **k: SimpleNamespace(can_trade=True, messages=[]),
            calculate_position_size=calc,
        )
        monkeypatch.setattr(signal_engine, "_run_signal_filter", lambda *a, **k: True)
        monkeypatch.setattr(signal_engine, "_resolve_execution_sl_tp", lambda *a, **k: (None, None))
        monkeypatch.setattr(signal_engine, "_compute_signal_strength", lambda *a, **k: 0.9)
        monkeypatch.setattr(signal_engine, "_estimate_annualised_volatility", lambda *a, **k: 0.15)

        async def account_info():
            return {"equity": 100_000.0}

        async def positions():
            return []

        broker = SimpleNamespace(get_account_info=account_info, get_positions=positions)
        _run(signal_engine._assess_risk_and_size(broker, rm, "EUR_USD", direction, {"entry_price": 1.1}, None))
        return seen

    @pytest.mark.parametrize("direction", ["BUY", "SELL"])
    def test_the_signal_engine_passes_its_side(self, monkeypatch, direction):
        assert self._signal_engine_kwargs(monkeypatch, direction)["direction"] == direction

    def test_a_short_added_to_a_short_book_is_capped_not_waved_through(self, on):
        broker = _paper_broker()
        _put(broker, "EURUSD", "SELL", 20_000.0, 1.10)
        rm = _wired_rm(broker)

        def size(direction):
            return rm.calculate_position_size(
                symbol="EUR_USD",
                entry_price=1.10,
                account_equity=100_000.0,
                direction=direction,
                data_quality=1.0,
                tick_ts=time.time(),
            )

        as_long = size("long")  # what both engines asked for before: read as reducing the short
        assert as_long.vol_targeting["portfolio_vol_target"]["binding"] == "reducing"
        short = size("SELL")
        assert short.quantity < as_long.quantity
        if short.quantity:
            assert short.vol_targeting["portfolio_vol_target"]["binding"] in ("position_budget", "portfolio_target")
        else:
            assert short.reason.startswith("vol_target:")

    def test_the_root_engine_sizes_a_short_decision_as_a_sell(self, monkeypatch, on):
        broker = _paper_broker()
        rm = _wired_rm(broker)
        sides = []
        real = rm.size_order

        def spy(sig, *a, **k):
            sides.append(getattr(sig, "direction", None))
            return real(sig, equity_override=100_000.0)

        monkeypatch.setattr(rm, "size_order", spy)
        decision = _decision("EUR_USD", 1.10)
        decision.action = "short"
        eng = _engine(rm, broker)
        _run(eng._execute_decision(decision, 1.10, "EURUSD"))
        assert sides == ["SELL"]
        (req,) = eng._execution_engine.requests
        assert req.side == "SELL"


class _Executor:
    def __init__(self, broker):
        self._broker = broker
        self.requests = []

    async def execute(self, req):
        self.requests.append(req)
        return SimpleNamespace(status=SimpleNamespace(name="REJECTED", value="rejected"), message="test stop")


def _engine(rm, broker):
    from hopefx_engine import HopeFXEngine

    eng = HopeFXEngine.__new__(HopeFXEngine)
    eng.trading_mode = "paper"
    eng._broker = broker
    eng._execution_engine = _Executor(broker)
    eng._risk_manager = rm
    eng._trade_logger = SimpleNamespace(log_fill=lambda **k: None)
    return eng


def _decision(symbol, mid):
    """A brain decision as size_order reads it: the signal's fields plus ``action``."""
    sig = _signal(symbol, mid)
    fields = ("symbol", "direction", "confidence", "probability", "tick_mid", "data_quality", "tick_ts")
    return SimpleNamespace(
        action="long",
        reason="test",
        stop_loss_price=None,
        take_profit_price=None,
        **{f: getattr(sig, f) for f in fields},
    )


class TestHopeFXEnginePath:
    def test_a_refused_cap_sends_nothing_to_the_execution_engine(self, on):
        broker = _paper_broker()
        eng = _engine(_wired_rm(broker), broker)
        decision = _decision("XAU_USD", 3300.0)
        _run(eng._execute_decision(decision, 3300.0, "XAUUSD"))
        assert eng._execution_engine.requests == []

    def test_an_allowed_order_is_sent_at_the_capped_quantity(self, monkeypatch, on):
        broker = _paper_broker()
        rm = _wired_rm(broker)
        decision = _decision("EUR_USD", 1.10)
        monkeypatch.delenv(vt.FLAG)
        uncapped = rm.size_order(_signal("EUR_USD", 1.10), equity_override=100_000.0).quantity
        monkeypatch.setenv(vt.FLAG, "true")
        sized = []
        real = rm.size_order

        def spy(sig, *a, **k):
            r = real(sig, equity_override=100_000.0)
            sized.append(r)
            return r

        monkeypatch.setattr(rm, "size_order", spy)
        eng = _engine(rm, broker)
        _run(eng._execute_decision(decision, 1.10, "EURUSD"))
        assert len(sized) == 1 and sized[0].vol_targeting["portfolio_vol_target"]["binding"] != "reducing"
        (req,) = eng._execution_engine.requests
        assert req.quantity == min(sized[0].quantity, eng.MAX_PAPER_POSITION_SIZE)
        assert sized[0].quantity < uncapped
