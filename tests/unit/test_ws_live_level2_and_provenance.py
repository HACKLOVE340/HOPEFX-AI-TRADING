"""Level-2 broker prices and the poll path's fallbacks in ``api/ws_live``.

Covers the branches the canonical-quote tests do not reach:

* ``_fed_broker_price`` serves only a price a feed has written. The paper
  broker's seed table, a zero price, and a broker that reports the symbol as
  unfed must all yield ``None``.
* ``_feed_source_label`` tolerates an engine with no status surface, and an
  engine whose status raises, without taking the tick down.
* ``_make_tick`` never invents gold: XAU/USD without a canonical quote is
  dropped, while other symbols may fall back to the chain.
"""

from __future__ import annotations

import importlib

# The package attribute ``data_layer.orchestrator`` is the MarketDataOrchestrator
# instance, so a dotted monkeypatch string or ``import ... as`` would patch the
# wrong object. The module itself is what production code's ``from ... import``
# binds to, so the seam is the module object.
_ORCH = importlib.import_module("data_layer.orchestrator")
import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def _state(monkeypatch):
    from api import ws_live
    from core.app_state import app_state as singleton

    saved_symbols = dict(ws_live._SYMBOLS)
    saved_opens = dict(ws_live._open_prices)
    saved_seeded = ws_live._prices_seeded
    ws_live._SYMBOLS.clear()
    ws_live._open_prices.clear()
    ws_live._prices_seeded = True  # skip broker seeding
    monkeypatch.setattr(singleton, "price_engine", None, raising=False)
    monkeypatch.setattr(singleton, "broker", None, raising=False)
    yield ws_live, singleton
    ws_live._SYMBOLS.clear()
    ws_live._SYMBOLS.update(saved_symbols)
    ws_live._open_prices.clear()
    ws_live._open_prices.update(saved_opens)
    ws_live._prices_seeded = saved_seeded


class _Broker:
    def __init__(self, prices, fed=True):
        self.market_prices = prices
        self._fed = fed

    def has_live_price(self, _symbol):
        return self._fed


class _BrokerWithoutChecker:
    def __init__(self, prices):
        self.market_prices = prices


class _BrokenChecker:
    market_prices = {"EURUSD": 1.2}

    def has_live_price(self, _symbol):
        raise RuntimeError("feed registry unavailable")


class _EngineWithoutStatus:
    pass


class _EngineWhoseStatusRaises:
    def get_status(self):
        raise RuntimeError("status unavailable")


class _Quote:
    timestamp = 1791476000.0
    mid = 1.1
    paper_only = False

    def to_dict(self):
        return {"bid": 1.0999, "ask": 1.1001, "mid": 1.1}


# ── _fed_broker_price ─────────────────────────────────────────────────────────


class TestFedBrokerPrice:
    def test_a_price_the_feed_has_written_is_served(self, _state):
        ws_live, singleton = _state
        singleton.broker = _Broker({"EURUSD": 1.2345}, fed=True)
        assert ws_live._fed_broker_price("EURUSD") == 1.2345

    def test_a_symbol_the_feed_has_not_written_is_not_served(self, _state):
        ws_live, singleton = _state
        singleton.broker = _Broker({"EURUSD": 1.2345}, fed=False)
        assert ws_live._fed_broker_price("EURUSD") is None

    def test_a_zero_or_missing_price_is_not_served(self, _state):
        ws_live, singleton = _state
        singleton.broker = _Broker({"EURUSD": 0.0}, fed=True)
        assert ws_live._fed_broker_price("EURUSD") is None
        assert ws_live._fed_broker_price("GBPUSD") is None

    def test_a_broker_without_a_feed_checker_is_treated_as_fed(self, _state):
        ws_live, singleton = _state
        singleton.broker = _BrokerWithoutChecker({"EURUSD": 1.5})
        assert ws_live._fed_broker_price("EURUSD") == 1.5

    def test_no_broker_means_no_price(self, _state):
        ws_live, _ = _state
        assert ws_live._fed_broker_price("EURUSD") is None

    def test_a_failing_feed_checker_is_contained_and_yields_no_price(self, _state):
        ws_live, singleton = _state
        singleton.broker = _BrokenChecker()
        assert ws_live._fed_broker_price("EURUSD") is None


# ── _feed_source_label resilience ─────────────────────────────────────────────


class TestFeedSourceLabelResilience:
    def test_an_engine_without_a_status_surface_is_not_labelled(self, _state):
        ws_live, singleton = _state
        singleton.price_engine = _EngineWithoutStatus()
        assert ws_live._feed_source_label() is None

    def test_an_engine_whose_status_raises_is_not_labelled_and_does_not_raise(self, _state):
        ws_live, singleton = _state
        singleton.price_engine = _EngineWhoseStatusRaises()
        assert ws_live._feed_source_label() is None


# ── _make_tick fallbacks ──────────────────────────────────────────────────────


class TestMakeTickFallbacks:
    def test_gold_without_a_canonical_quote_is_dropped_not_invented(self, _state, monkeypatch):
        ws_live, _ = _state
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: None)
        monkeypatch.setattr(ws_live, "_get_live_price", lambda _s: 2000.0)
        assert ws_live._make_tick("XAU/USD") is None

    def test_a_non_gold_symbol_falls_back_to_the_price_chain(self, _state, monkeypatch):
        ws_live, singleton = _state
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: None)
        monkeypatch.setattr(ws_live, "_get_live_price", lambda _s: 1.25)
        tick = ws_live._make_tick("EUR/USD")
        assert tick is not None
        assert tick["data"]["mid"] == 1.25
        assert "source" not in tick["data"]

    def test_the_fallback_is_labelled_simulated_when_the_engine_is_simulated(self, _state, monkeypatch):
        ws_live, singleton = _state

        class _Simulated:
            def get_status(self):
                return {"simulated_active": True}

        singleton.price_engine = _Simulated()
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: None)
        monkeypatch.setattr(ws_live, "_get_live_price", lambda _s: 1.25)
        tick = ws_live._make_tick("EUR/USD")
        assert tick is not None
        assert tick["data"]["source"] == "simulated"

    def test_no_price_anywhere_yields_no_tick(self, _state, monkeypatch):
        ws_live, _ = _state
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: None)
        monkeypatch.setattr(ws_live, "_get_live_price", lambda _s: None)
        assert ws_live._make_tick("EUR/USD") is None

    def test_a_canonical_quote_is_used_before_the_chain(self, _state, monkeypatch):
        ws_live, _ = _state
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: _Quote())
        monkeypatch.setattr(ws_live, "_get_live_price", lambda _s: 9999.0)
        tick = ws_live._make_tick("EUR/USD")
        assert tick is not None
        assert tick["data"]["mid"] == 1.1
