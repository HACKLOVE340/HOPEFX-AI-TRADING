"""
WS live ticks must carry their provenance: simulated prices are badged.

The price engine's last-resort simulated feed labels every tick
``source="simulated"`` (see tests/support/simulated_feed.py). The /ws/live
broadcasters must carry that label to the frontend so model-generated prices
are never presented as live — on BOTH tick paths:

1. the EventBus path (``_eventbus_tick_once`` copies ``msg["source"]``), and
2. the 1-second poll path (``_make_tick`` asks ``_feed_source_label``).

Without the label the Trading terminal's price header would show a moving
number with a LIVE badge while the market is a simulation.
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
def _clean_state(monkeypatch):
    """Isolate module-level price state and app_state between tests."""
    from api import ws_live

    # NB: `core.app_state` resolves to the singleton instance (the package
    # attribute shadows the submodule), so import the instance directly.
    from core.app_state import app_state as singleton

    saved_symbols = dict(ws_live._SYMBOLS)
    saved_opens = dict(ws_live._open_prices)
    saved_seeded = ws_live._prices_seeded
    saved_engine = getattr(singleton, "price_engine", None)
    ws_live._SYMBOLS.clear()
    ws_live._open_prices.clear()
    ws_live._prices_seeded = True  # skip broker seeding
    monkeypatch.setattr(singleton, "price_engine", None, raising=False)
    yield ws_live, singleton
    ws_live._SYMBOLS.clear()
    ws_live._SYMBOLS.update(saved_symbols)
    ws_live._open_prices.clear()
    ws_live._open_prices.update(saved_opens)
    ws_live._prices_seeded = saved_seeded
    monkeypatch.setattr(singleton, "price_engine", saved_engine, raising=False)


class _FakeEngine:
    def __init__(self, simulated: bool):
        self._simulated = simulated

    def get_status(self):
        return {"simulated_active": self._simulated, "feed_mode": "auto"}


class TestFeedSourceLabel:
    def test_no_engine_means_no_label(self, _clean_state):
        ws_live, _ = _clean_state
        assert ws_live._feed_source_label() is None

    def test_live_engine_means_no_label(self, _clean_state):
        ws_live, singleton = _clean_state
        singleton.price_engine = _FakeEngine(simulated=False)
        assert ws_live._feed_source_label() is None

    def test_simulated_engine_is_labelled(self, _clean_state):
        ws_live, singleton = _clean_state
        singleton.price_engine = _FakeEngine(simulated=True)
        assert ws_live._feed_source_label() == "simulated"


class _Quote:
    """The shape _make_tick reads from the canonical quote service."""

    timestamp = 1791476000.0
    mid = 1.1
    paper_only = False

    def to_dict(self):
        return {"bid": 1.0999, "ask": 1.1001, "mid": 1.1}


class TestMakeTickCarriesSource:
    def test_poll_tick_is_labelled_simulated(self, _clean_state, monkeypatch):
        ws_live, singleton = _clean_state
        singleton.price_engine = _FakeEngine(simulated=True)
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: _Quote())

        tick = ws_live._make_tick("EUR/USD")

        assert tick is not None
        assert tick["data"]["mid"] == 1.1
        assert tick["data"]["source"] == "simulated"

    def test_poll_tick_from_a_live_feed_has_no_source_field(self, _clean_state, monkeypatch):
        ws_live, singleton = _clean_state
        singleton.price_engine = _FakeEngine(simulated=False)
        monkeypatch.setattr(_ORCH, "get_display_quote", lambda *a, **k: _Quote())

        tick = ws_live._make_tick("EUR/USD")

        assert tick is not None
        assert "source" not in tick["data"]


class TestEventbusTickCarriesSource:
    def test_source_is_copied_from_the_bus_message(self, monkeypatch):
        """_eventbus_tick_once must forward msg['source'] into the tick data."""
        from api import ws_live

        captured = {}

        class _Mgr:
            connection_count = 1

            async def broadcast(self, channel, msg):
                captured.setdefault("msgs", []).append(msg)

        async def run_once():
            # Drive ONE pass of the eventbus tick loop with a published message.
            from core.event_bus import bus

            monkeypatch.setattr(ws_live, "_manager", _Mgr())

            # Replace the bus subscription with a one-shot async generator.
            async def one_shot(*channels):
                yield {
                    "type": "tick",
                    "symbol": "EURUSD",
                    "bid": 1.0999,
                    "ask": 1.1001,
                    "mid": 1.1,
                    "timestamp": 1791476000.0,
                    "source": "simulated",
                }

            monkeypatch.setattr(bus, "subscribe", lambda *ch: one_shot(*ch))
            monkeypatch.setattr(bus, "connect", lambda: _noop())
            await ws_live._eventbus_tick_once(0)

        async def _noop():
            return None

        import asyncio

        asyncio.run(run_once())

        msgs = captured.get("msgs", [])
        assert msgs, "the tick must be broadcast"
        assert msgs[0]["type"] == "price_tick"
        assert msgs[0]["data"]["source"] == "simulated"
        assert msgs[0]["data"]["mid"] == pytest.approx(1.1)
