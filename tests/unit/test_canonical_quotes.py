"""Canonical price regression: no futures swap, stale refresh or healthy missing key."""

import importlib
from types import SimpleNamespace

# The package attribute ``data_layer.orchestrator`` is the MarketDataOrchestrator
# instance, so a dotted monkeypatch string or ``import ... as`` would patch the
# wrong object. The module itself is what production code's ``from ... import``
# binds to, so the seam is the module object.
_ORCH = importlib.import_module("data_layer.orchestrator")
from datetime import datetime, timedelta, timezone
import time

import pytest

from data_layer.quotes import Quote, fresh_quote, get_display_quote
from data_layer.feeds.gold.yahoo import YahooGoldFeed
from data_feed.multi_source_feed import MultiSourceTickFeed, provider_configuration
from data.real_time_price_engine import RealTimePriceEngine, Tick
from brokers.paper_trading import PaperTradingBroker


def tick(**kwargs):
    values = dict(symbol="XAUUSD", timestamp=time.time(), bid=4201.2, ask=4201.8, mid=4201.5, source="goldapi")
    return Tick(**{**values, **kwargs})


@pytest.fixture
def safe_paper(monkeypatch):
    for name, value in {
        "APP_ENV": "test",
        "PAPER_TRADING": "true",
        "BROKER_TYPE": "paper",
        "LIVE_TRADING_ENABLED": "false",
        "FEATURE_LIVE_TRADING": "false",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(_ORCH, "get_market_quote", lambda symbol: None)
    return PaperTradingBroker(namespace="pytest:canonical-quotes")


@pytest.mark.parametrize("source", ["yahoo", "yfinance", "yahoo_chart", "GC=F", "GLD", "synthetic_preview"])
def test_proxy_sources_cannot_quote_spot_gold(source):
    assert fresh_quote(tick(source=source), "XAU/USD") is None


@pytest.mark.parametrize("offset", [-300, 60])
def test_stale_or_future_quotes_cannot_be_refreshed(offset):
    assert fresh_quote(tick(timestamp=time.time() + offset), "XAUUSD") is None


def test_wrong_instrument_is_refused():
    assert fresh_quote(tick(symbol="GC=F"), "XAUUSD") is None


def test_yahoo_gold_is_unsupported_not_healthy():
    feed = YahooGoldFeed()
    assert not feed.is_configured
    assert feed.health_summary()["status"] == "unsupported_instrument"


@pytest.mark.asyncio
async def test_yahoo_spot_fetch_never_requests_futures():
    with pytest.raises(RuntimeError, match="not spot"):
        await YahooGoldFeed().fetch_tick()


def test_paper_reference_matches_broker_without_fabricated_freshness(safe_paper):
    a = get_display_quote("XAU/USD", broker=safe_paper)
    b = get_display_quote("XAU_USD", broker=safe_paper)
    assert a.mid == b.mid == safe_paper.get_market_price("XAUUSD")
    assert a.source == "paper_reference" and a.paper_only and not a.market_live
    assert a.timestamp == b.timestamp == safe_paper._paper_reference_at
    assert a.to_dict()["stale"] is True


@pytest.mark.parametrize("flag", ["LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"])
def test_paper_reference_is_never_exposed_when_live_is_enabled(safe_paper, monkeypatch, flag):
    monkeypatch.setenv(flag, "true")
    assert get_display_quote("XAUUSD", broker=safe_paper) is None


def test_canonical_quote_wins_over_an_independent_buffer(safe_paper, monkeypatch):
    canonical = Quote("XAUUSD", time.time(), 4201.2, 4201.8, 4201.5, "goldapi")
    monkeypatch.setattr(_ORCH, "get_market_quote", lambda symbol: canonical)
    engine = RealTimePriceEngine({"symbols": ["XAUUSD"]})
    engine._ws_feed._last_prices["XAUUSD"] = tick(mid=3300, bid=3299.7, ask=3300.3)
    safe_paper.set_price_feed(engine)
    assert engine.get_last_price("XAU/USD").mid == canonical.mid
    assert safe_paper._read_tick("XAUUSD").mid == canonical.mid
    display = get_display_quote("XAUUSD", price_engine=engine, broker=safe_paper)
    assert display.mid == canonical.mid and display.timestamp == canonical.timestamp
    assert display.market_live and not display.paper_only


def test_engine_does_not_serve_stale_buffer(monkeypatch):
    monkeypatch.setattr(_ORCH, "get_market_quote", lambda symbol: None)
    engine = RealTimePriceEngine({"symbols": ["XAUUSD"]})
    engine._ws_feed._last_prices["XAUUSD"] = tick(timestamp=time.time() - 300)
    assert engine.get_last_price("XAUUSD") is None


def test_missing_keys_are_unconfigured_without_secrets(monkeypatch):
    for key in ["TWELVE_API_KEY", "ALPHA_VANTAGE_KEY", "ALPHA_VANTAGE_API_KEY", "FINNHUB_API_KEY", "POLYGON_API_KEY"]:
        monkeypatch.delenv(key, raising=False)
    diagnostic = provider_configuration()
    for provider in ["twelve_data", "alpha_vantage", "finnhub", "polygon"]:
        assert diagnostic["providers"][provider]["status"] == "unconfigured"
    assert diagnostic["symbols"]["XAUUSD"]["serviceable_sources"] == []
    assert diagnostic["configured_fallback_order"] == ["twelve_data", "alpha_vantage", "yfinance"]
    assert len(diagnostic["symbols"]) == 15


def test_multi_source_rejects_stale_price_accessor():
    feed = MultiSourceTickFeed(symbols=["XAUUSD"])
    state = feed._states["XAUUSD"]
    state.current_price = 4201.5
    state.last_update = datetime.now(timezone.utc) - timedelta(minutes=10)
    assert feed.get_price("XAUUSD") is None


@pytest.mark.asyncio
async def test_streamer_bridge_uses_the_last_accepted_quote(monkeypatch):
    from api import trading
    from core.app_state import app_state

    accepted_at = time.time() - 3

    class Streamer:
        @staticmethod
        def status():
            return {
                "last_price": 2025.0,
                "last_accepted_quote": {
                    "price": 2000.0,
                    "source": "polygon",
                    "timestamp": accepted_at - 1,
                    "received_at": accepted_at,
                },
                "consensus": {
                    "active_sources": {"finnhub": {"price": 2025.0, "age_s": 0.1}},
                },
            }

    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    monkeypatch.setattr(app_state, "nuclear_streamer", Streamer(), raising=False)
    # get_prices reads trading's own module-level app_state, which production
    # wires to this same singleton via trading.set_state(); the test must make
    # that wiring explicit or the bridge never sees the streamer.
    monkeypatch.setattr(trading, "app_state", app_state, raising=False)
    monkeypatch.setattr(trading, "_yf_ticker_map", lambda: {})
    monkeypatch.setattr(_ORCH, "get_display_quote", lambda *args, **kwargs: None)

    prices = await trading.get_prices(user=SimpleNamespace(sub="test-user"))
    quote = prices["XAUUSD"]

    assert quote["last"] == 2000.0
    assert quote["source"] == "NuclearStreamer:polygon"
    assert quote["timestamp"] == accepted_at
    assert quote["age_s"] == pytest.approx(time.time() - accepted_at, abs=0.1)
    assert quote["market_live"] is True
    assert quote["stale"] is False


@pytest.mark.asyncio
async def test_streamer_rejected_price_is_not_bridged_as_live(monkeypatch):
    from api import trading
    from core.app_state import app_state

    class Streamer:
        @staticmethod
        def status():
            return {
                "last_price": 2025.0,
                "consensus": {
                    "active_sources": {"finnhub": {"price": 2025.0, "age_s": 0.1}},
                },
            }

    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    monkeypatch.setattr(app_state, "nuclear_streamer", Streamer(), raising=False)
    monkeypatch.setattr(trading, "_yf_ticker_map", lambda: {})
    monkeypatch.setattr(_ORCH, "get_display_quote", lambda *args, **kwargs: None)

    monkeypatch.setattr(trading, "app_state", app_state, raising=False)

    prices = await trading.get_prices(user=SimpleNamespace(sub="test-user"))

    assert "XAUUSD" not in prices


@pytest.mark.asyncio
async def test_failover_tries_next_source_in_same_poll_cycle():
    feed = MultiSourceTickFeed(symbols=["XAUUSD"])
    feed._max_retries = 1
    feed._refresh_s = 0
    feed._running = True
    calls = []

    class Source:
        def __init__(self, name, price):
            self.name, self.price = name, price

        async def fetch(self, symbol, cfg):
            calls.append(self.name)
            return self.price

    feed._sources = {"twelve_data": Source("twelve_data", None), "alpha_vantage": Source("alpha_vantage", 4201.5)}

    async def done(symbol, price):
        feed._running = False

    feed._broadcast = done
    await feed._poll_symbol("XAUUSD")
    assert calls == ["twelve_data", "alpha_vantage"]
    assert feed.get_price("XAUUSD") == 4201.5
    assert feed._states["XAUUSD"].active_source == "alpha_vantage"
