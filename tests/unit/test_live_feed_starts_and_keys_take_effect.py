# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Nothing was polling seven of the eight symbols, and a key could not fix it.

Two separate faults, one symptom — "I put the API key in and the prices still do
not move":

1. **The multi-symbol feed was never started.** `MultiSourceTickFeed`, its
   provider chain (Twelve Data → Alpha Vantage → Yahoo) and its per-symbol poll
   loops all existed. `data_layer.quotes.get_multisource_quote()` read its
   singleton on every quote request. Nothing ever constructed it, so
   `_feed_instance` was `None` for the life of the process and every symbol
   except gold had no live price *by construction*. Gold had a manager; the rest
   of the universe had a YAML file and a dormant class.

2. **Credentials were read once, at construction.** `GoldFeedBase.__init__` copied
   `os.getenv(key)`, and `_poll_symbol` decided which sources could price a symbol
   at startup and returned if the answer was "none". A key set after that — via
   settings, a mounted secret, an exported variable — changed neither, so the only
   fix was a restart nobody documented.

These tests pin the behaviour rather than the implementation: a feed is started,
a key that appears later is acted on without a restart, and a symbol with no
configured source waits for one instead of exiting for ever.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


# ── 1. the orchestrator starts the feed that prices the universe ────────────


def test_the_orchestrator_starts_the_multi_symbol_feed(monkeypatch):
    """The step that was missing: construct it, start it, keep it."""
    import data_feed.multi_source_feed as msf
    from data_layer.orchestrator import MarketDataOrchestrator

    started: list[bool] = []

    class FakeFeed:
        async def start(self):
            started.append(True)

        def status(self):
            return {"running": True, "healthy": True, "symbols": {}}

    monkeypatch.setattr(msf, "get_multi_source_feed", lambda *a, **k: FakeFeed())
    orch = MarketDataOrchestrator.__new__(MarketDataOrchestrator)

    assert asyncio.run(orch._start_multi_feed(5.0)) is True
    assert started == [True]
    assert orch._multi_feed is not None


def test_a_feed_that_cannot_start_is_reported_not_raised(monkeypatch):
    """Startup must not be blocked by a provider the deployment cannot reach."""
    import data_feed.multi_source_feed as msf
    from data_layer.orchestrator import MarketDataOrchestrator

    class SlowFeed:
        async def start(self):
            await asyncio.sleep(30)

    monkeypatch.setattr(msf, "get_multi_source_feed", lambda *a, **k: SlowFeed())
    orch = MarketDataOrchestrator.__new__(MarketDataOrchestrator)
    assert asyncio.run(orch._start_multi_feed(0.05)) is False


def test_a_broken_feed_does_not_take_startup_down(monkeypatch):
    import data_feed.multi_source_feed as msf
    from data_layer.orchestrator import MarketDataOrchestrator

    class BrokenFeed:
        async def start(self):
            raise RuntimeError("no such provider")

    monkeypatch.setattr(msf, "get_multi_source_feed", lambda *a, **k: BrokenFeed())
    orch = MarketDataOrchestrator.__new__(MarketDataOrchestrator)
    assert asyncio.run(orch._start_multi_feed(5.0)) is False


def test_the_feed_is_stopped_with_the_orchestrator():
    """A started feed holds HTTP sessions; leaking them on shutdown is a bug."""
    import inspect

    from data_layer.orchestrator import MarketDataOrchestrator

    body = inspect.getsource(MarketDataOrchestrator.stop)
    assert "_multi_feed.stop()" in body, "the orchestrator starts a feed it never stops"


# ── 2. a key that appears later takes effect ────────────────────────────────


def test_a_gold_key_set_after_construction_is_seen(monkeypatch):
    from data_layer.feeds.gold.goldapi import GoldAPIFeed

    monkeypatch.delenv("GOLDAPI_IO_KEY", raising=False)
    feed = GoldAPIFeed()
    assert feed.is_configured is False

    monkeypatch.setenv("GOLDAPI_IO_KEY", "set-after-startup")
    assert feed.is_configured is True, "a key set after startup must be visible"


def test_refresh_credentials_picks_up_the_key_for_request_headers(monkeypatch):
    from data_layer.feeds.gold.goldapi import GoldAPIFeed

    monkeypatch.delenv("GOLDAPI_IO_KEY", raising=False)
    feed = GoldAPIFeed()
    assert feed._api_key == ""
    monkeypatch.setenv("GOLDAPI_IO_KEY", "k-123")
    feed.refresh_credentials()
    assert feed._api_key == "k-123"


def test_the_gold_manager_watches_for_a_key_instead_of_returning(monkeypatch):
    """`start()` used to `return` when nothing was configured — for ever."""
    import inspect

    from data_layer.feeds.gold.manager import GoldFeedManager

    body = inspect.getsource(GoldFeedManager.start)
    assert "_await_configuration" in body, "nothing watches for a key configured after startup"
    watcher = inspect.getsource(GoldFeedManager._await_configuration)
    assert "_poll_loop" in watcher
    assert "is_configured" in watcher


def test_the_watcher_starts_a_loop_once_a_key_appears(monkeypatch):
    from data_layer.feeds.gold.manager import GoldFeedManager
    from data_layer.types import FeedSource

    monkeypatch.setenv("GOLD_FEED_CONFIG_POLL_S", "0.01")
    manager = GoldFeedManager()
    manager._running = True
    # Nothing configured: the watcher must not start anything on its first pass.
    feed = manager._feeds[FeedSource.GOLDAPI]
    monkeypatch.setattr(type(feed), "is_configured", property(lambda self: False))

    async def scenario():
        task = asyncio.create_task(manager._await_configuration())
        await asyncio.sleep(0.05)
        assert not [t for t in manager._tasks if t.get_name() == "gold_feed_goldapi"]
        monkeypatch.setattr(type(feed), "is_configured", property(lambda self: True))
        for _ in range(50):
            await asyncio.sleep(0.02)
            if [t for t in manager._tasks if t.get_name() == "gold_feed_goldapi"]:
                break
        started = [t for t in manager._tasks if t.get_name() == "gold_feed_goldapi"]
        manager._running = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for t in started:
            t.cancel()
        await asyncio.gather(*started, return_exceptions=True)
        return bool(started)

    assert asyncio.run(scenario()) is True


# ── 3. the multi-source feed rebuilds when credentials appear ───────────────


def test_sources_are_rebuilt_when_a_key_appears(monkeypatch):
    from data_feed.multi_source_feed import MultiSourceTickFeed

    monkeypatch.delenv("TWELVE_API_KEY", raising=False)
    monkeypatch.delenv("ALPHA_VANTAGE_KEY", raising=False)
    feed = MultiSourceTickFeed()
    # Pretend start() has run: a session exists and sources were built.
    feed._session = SimpleNamespace()
    feed._sources = feed._build_sources()
    assert feed._built_with_keys == ("", "")
    assert feed.refresh_sources_if_configured() is False, "no change, no rebuild"

    monkeypatch.setenv("TWELVE_API_KEY", "td-key")
    assert feed.refresh_sources_if_configured() is True
    assert feed._built_with_keys[1] == "td-key"
    # And it is idempotent: a second call with the same key must not churn.
    assert feed.refresh_sources_if_configured() is False


def test_a_symbol_with_no_source_waits_rather_than_exiting():
    import inspect

    from data_feed.multi_source_feed import MultiSourceTickFeed

    body = inspect.getsource(MultiSourceTickFeed._poll_symbol)
    assert "while self._running and not order" in body, (
        "the poll task still exits when no source is configured, so a key added later never starts it"
    )
    assert "refresh_sources_if_configured" in body


def test_the_health_monitor_rechecks_credentials():
    import inspect

    from data_feed.multi_source_feed import MultiSourceTickFeed

    assert "refresh_sources_if_configured" in inspect.getsource(MultiSourceTickFeed._health_monitor)


# ── 4. the orchestrator reports the feed, so silence is visible ─────────────


def test_health_reports_the_multi_symbol_feed_and_which_symbols_are_fresh():
    import inspect

    from data_layer.orchestrator import MarketDataOrchestrator

    body = inspect.getsource(MarketDataOrchestrator.health)
    assert "multi_source_feed" in body
    assert "fresh_symbols" in body
