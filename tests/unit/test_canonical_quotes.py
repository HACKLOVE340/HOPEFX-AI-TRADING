"""Canonical price regression: no futures swap, stale refresh or healthy missing key."""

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
    monkeypatch.setattr("data_layer.quotes.get_market_quote", lambda symbol: None)
    return PaperTradingBroker(namespace="pytest:canonical-quotes")


@pytest.mark.parametrize("source", ["yahoo", "yfinance", "yahoo_chart", "GC=F", "GLD"])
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
    monkeypatch.setattr("data_layer.quotes.get_market_quote", lambda symbol: canonical)
    engine = RealTimePriceEngine({"symbols": ["XAUUSD"]})
    engine._ws_feed._last_prices["XAUUSD"] = tick(mid=3300, bid=3299.7, ask=3300.3)
    safe_paper.set_price_feed(engine)
    assert engine.get_last_price("XAU/USD").mid == canonical.mid
    assert safe_paper._read_tick("XAUUSD").mid == canonical.mid
    display = get_display_quote("XAUUSD", price_engine=engine, broker=safe_paper)
    assert display.mid == canonical.mid and display.timestamp == canonical.timestamp
    assert display.market_live and not display.paper_only


def test_engine_does_not_serve_stale_buffer(monkeypatch):
    monkeypatch.setattr("data_layer.quotes.get_market_quote", lambda symbol: None)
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


def test_every_declared_symbol_is_diagnosed(monkeypatch):
    """The diagnostic covers exactly the symbols the feed config declares.

    This asserted a hardcoded `15`. That number is *derived*: the moment the
    platform traded more than the config's author counted — the three indices
    joined the fifteen, taking the universe to 17 — the assertion failed while
    the code was right. The expectation is read from the same config the
    platform ships, so it cannot drift again; this is the merge of main's
    quotes unification with the branch's symbol-universe work.
    """
    from data_feed.multi_source_feed import _load_config

    declared = set(_load_config()["multi_source_feed"]["symbols"])
    diagnostic = provider_configuration()

    assert set(diagnostic["symbols"]) == declared
    for symbol, entry in diagnostic["symbols"].items():
        assert set(entry) == {"serviceable_sources", "configured"}, symbol


def test_multi_source_rejects_stale_price_accessor():
    feed = MultiSourceTickFeed(symbols=["XAUUSD"])
    state = feed._states["XAUUSD"]
    state.current_price = 4201.5
    state.last_update = datetime.now(timezone.utc) - timedelta(minutes=10)
    assert feed.get_price("XAUUSD") is None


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


def test_an_engine_that_cannot_answer_is_not_a_crash():
    """`get_display_quote` is handed opaque objects.

    An engine that cannot read a price — one without `get_last_price` at all, or
    one whose read raises — must return None rather than raise out of the socket
    loop. `_FakeEngine` in test_ws_live_tick_source.py implements `get_status()`
    and nothing else, and that AttributeError reached the broadcast loop.
    """

    class _Incapable:
        def get_status(self):
            return {"simulated_active": False}

    class _Raising:
        def get_last_price(self, symbol):
            raise RuntimeError("feed thread died")

    assert get_display_quote("EURUSD", price_engine=_Incapable()) is None
    assert get_display_quote("EURUSD", price_engine=_Raising()) is None


def test_a_registered_feed_reader_is_the_multi_source_answer(monkeypatch):
    """The registry that replaced `data_layer` importing `data_feed`.

    `data_layer` sits BELOW the feed, so it may not import it; the feed publishes
    a reader instead and `core` wires it at startup. This is that seam, without
    either package importing the other.
    """
    from data_layer import quotes

    monkeypatch.setattr(quotes, "_LIVE_QUOTE_READERS", {})
    quotes.register_live_quote_reader("test-feed", lambda symbol: tick(symbol=symbol, source="twelve_data"))
    try:
        quote = quotes.get_multisource_quote("XAUUSD")
        assert quote is not None and quote.mid == 4201.5
    finally:
        quotes.unregister_live_quote_reader("test-feed")
    assert quotes.get_multisource_quote("XAUUSD") is None


def test_a_failing_reader_does_not_break_the_read(monkeypatch):
    """One feed's reader must not take the display read down with it."""
    from data_layer import quotes

    def _boom(symbol):
        raise RuntimeError("reader died")

    monkeypatch.setattr(quotes, "_LIVE_QUOTE_READERS", {})
    quotes.register_live_quote_reader("broken", _boom)
    try:
        assert quotes.get_multisource_quote("XAUUSD") is None
    finally:
        quotes.unregister_live_quote_reader("broken")
