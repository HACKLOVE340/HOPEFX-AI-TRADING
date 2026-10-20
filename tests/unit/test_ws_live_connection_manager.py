"""LiveConnectionManager: connection lifecycle, subscriptions and fan-out.

Pinned behaviour:

* privileged channels are refused to roles outside their allow-list, and the
  refusal is returned to the caller rather than silently dropped, while the rest
  of the request still goes through;
* a private channel is never delivered to a client that merely has no
  subscriptions (the "empty set = everything" firehose);
* a socket that stops accepting data is cut loose instead of stalling the
  shared fan-out, and a send error disconnects only that client;
* every broadcast carries a per-channel sequence number.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from api import ws_live


class _Socket:
    def __init__(self, *, delay: float = 0.0, fail: bool = False) -> None:
        self.delay = delay
        self.fail = fail
        self.accepted = False
        self.sent: list[str] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_text(self, payload: str) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise OSError("socket gone")
        self.sent.append(payload)


@pytest.fixture()
def manager():
    return ws_live.LiveConnectionManager()


async def _connect(manager, ws=None):
    ws = ws or _Socket()
    cid = await manager.connect(ws)
    return cid, ws


@pytest.mark.asyncio
async def test_connect_registers_an_unauthenticated_connection(manager):
    cid, ws = await _connect(manager)
    assert ws.accepted is True
    assert manager.is_authenticated(cid) is False
    assert manager.get_user_id(cid) is None
    assert manager.role_for(cid) is None


@pytest.mark.asyncio
async def test_authenticate_records_user_and_role(manager):
    cid, _ = await _connect(manager)
    manager.authenticate(cid, "user-1", role="admin")
    assert manager.is_authenticated(cid) is True
    assert manager.get_user_id(cid) == "user-1"
    assert manager.role_for(cid) == "admin"


@pytest.mark.asyncio
async def test_disconnect_drops_every_trace_of_the_connection(manager):
    cid, _ = await _connect(manager)
    manager.authenticate(cid, "user-1", role="superadmin")
    manager.disconnect(cid)
    assert manager.is_authenticated(cid) is False
    # A reused id must not inherit an operator's role.
    assert manager.role_for(cid) is None
    assert manager.subscribe(cid, ["prices"]) == []  # unknown id: nothing recorded


@pytest.mark.asyncio
async def test_privileged_channel_is_refused_to_a_user_and_the_rest_still_subscribes(manager):
    cid, _ = await _connect(manager)
    manager.authenticate(cid, "user-1", role="trader")
    refused = manager.subscribe(cid, ["prices", "support_queue"])
    assert refused == ["support_queue"]
    assert "prices" in manager._subscriptions[cid]
    assert "support_queue" not in manager._subscriptions[cid]


@pytest.mark.asyncio
async def test_privileged_channel_is_granted_to_an_admin(manager):
    cid, _ = await _connect(manager)
    manager.authenticate(cid, "ops-1", role="admin")
    assert manager.subscribe(cid, ["support_queue"]) == []
    assert "support_queue" in manager._subscriptions[cid]


@pytest.mark.asyncio
async def test_unsubscribe_removes_channels(manager):
    cid, _ = await _connect(manager)
    manager.subscribe(cid, ["prices", "signals"])
    manager.unsubscribe(cid, ["prices"])
    assert manager._subscriptions[cid] == {"signals"}
    manager.unsubscribe("no-such-conn", ["prices"])  # unknown id is a no-op


@pytest.mark.asyncio
async def test_heartbeat_miss_counter_resets_on_pong(manager):
    cid, _ = await _connect(manager)
    assert manager.record_hb_miss(cid) == 1
    assert manager.record_hb_miss(cid) == 2
    manager.record_pong(cid)
    assert manager.record_hb_miss(cid) == 1


@pytest.mark.asyncio
async def test_stamp_is_a_copy_with_a_per_channel_sequence(manager):
    original = {"price": 1.0}
    first = manager._stamp("prices", original)
    second = manager._stamp("prices", original)
    other = manager._stamp("signals", original)
    assert first == {"price": 1.0, "channel": "prices", "seq": 1}
    assert second["seq"] == 2
    assert other["seq"] == 1
    assert "seq" not in original  # the caller's dict is never mutated


@pytest.mark.asyncio
async def test_slow_consumer_is_reported_as_not_delivered(manager, monkeypatch):
    monkeypatch.setattr(ws_live, "_SEND_TIMEOUT_S", 0.01)
    ok = await manager._send_bounded("c", _Socket(delay=1.0), "{}")
    assert ok is False


@pytest.mark.asyncio
async def test_a_send_error_disconnects_only_that_client(manager):
    healthy_cid, healthy = await _connect(manager)
    broken_cid, _ = await _connect(manager, _Socket(fail=True))
    await manager.send(broken_cid, {"type": "x"})
    assert broken_cid not in manager._connections
    await manager.send(healthy_cid, {"type": "ok"})
    assert json.loads(healthy.sent[-1]) == {"type": "ok"}


@pytest.mark.asyncio
async def test_broadcast_reaches_subscribers_and_implicit_all_but_not_private_channels(manager):
    subscribed_cid, subscribed = await _connect(manager)
    manager.subscribe(subscribed_cid, ["prices"])
    implicit_cid, implicit = await _connect(manager)  # empty set: receives public channels
    private_channel = next(iter(manager._PRIVATE_CHANNELS))

    await manager.broadcast("prices", {"symbol": "XAU/USD"})
    assert [json.loads(p)["channel"] for p in subscribed.sent] == ["prices"]
    assert [json.loads(p)["seq"] for p in implicit.sent] == [1]

    await manager.broadcast(private_channel, {"secret": True})
    assert all(json.loads(p).get("channel") != private_channel for p in implicit.sent)
    assert all(json.loads(p).get("channel") != private_channel for p in subscribed.sent)
    assert implicit_cid in manager._connections


@pytest.mark.asyncio
async def test_broadcast_disconnects_only_the_client_that_failed(manager):
    healthy_cid, healthy = await _connect(manager)
    broken_cid, _ = await _connect(manager, _Socket(fail=True))
    manager.subscribe(healthy_cid, ["prices"])
    manager.subscribe(broken_cid, ["prices"])
    await manager.broadcast("prices", {"symbol": "XAU/USD"})
    assert broken_cid not in manager._connections
    assert healthy_cid in manager._connections
    assert len(healthy.sent) == 1


@pytest.mark.asyncio
async def test_broadcast_signal_reaches_signal_subscribers_even_if_social_feed_fails(manager, monkeypatch):
    cid, ws = await _connect(manager)
    manager.subscribe(cid, ["signals"])

    async def _social_down(signal):
        raise RuntimeError("social feed offline")

    monkeypatch.setattr("api.social_feed._social_feed_broadcast", _social_down)
    await manager.broadcast_signal("XAU/USD", {"side": "BUY"})  # must not raise
    message = json.loads(ws.sent[-1])
    assert message["type"] == "signal"
    assert message["data"] == {"side": "BUY"}


@pytest.mark.asyncio
async def test_no_live_feed_notice_is_sent_to_connected_clients_then_repeats(monkeypatch):
    sent: list[tuple[str, dict]] = []

    class _Recorder:
        connection_count = 1

        async def broadcast(self, channel, msg):
            sent.append((channel, msg))

    class _Stop(Exception):
        pass

    async def _sleep_once_then_stop(_seconds):
        if len(sent) >= 2:
            raise _Stop

    monkeypatch.setattr(ws_live, "_manager", _Recorder())
    monkeypatch.setattr(ws_live.asyncio, "sleep", _sleep_once_then_stop)
    with pytest.raises(_Stop):
        await ws_live._broadcast_no_live_feed()
    assert [channel for channel, _ in sent] == ["prices", "prices"]
    assert sent[0][1]["type"] == "no_live_feed"
    assert "Connect a broker" in sent[0][1]["message"]


# ── Live price chain: _get_live_price ─────────────────────────────────────


class _PriceEngine:
    def __init__(self, tick=None):
        self._tick = tick

    def get_last_price(self, _key):
        return self._tick


class _Broker:
    def __init__(self, prices=None, fed=()):
        self.market_prices = dict(prices or {})
        self._fed = set(fed)

    def has_live_price(self, key):
        return key in self._fed


@pytest.fixture()
def offline_price_chain(monkeypatch):
    """Levels 1-4 with no live app state, no Redis, and an empty last-known cache."""
    import importlib

    state = importlib.import_module("core.app_state").app_state
    monkeypatch.setattr(state, "price_engine", None, raising=False)
    monkeypatch.setattr(state, "broker", None, raising=False)

    class _NoRedis:
        def __init__(self, _client):
            pass

        def get_latest_tick(self, _key):
            return None

    monkeypatch.setattr("market_data.redis_cache.MarketDataCache", _NoRedis)
    monkeypatch.setattr("cache.redis_pool.get_sync_client", lambda: None)
    monkeypatch.setattr(ws_live, "_last_mid", {})
    # Generic chain mechanics run on EUR/USD. Gold is canonical-only (see the
    # gold tests below), so it must not be the symbol these levels are tested on.
    monkeypatch.setitem(ws_live._BROKER_KEY, "EUR/USD", "EURUSD")
    return state


def test_price_chain_prefers_the_price_engine_mid(offline_price_chain, monkeypatch):
    tick = SimpleNamespace(mid=2350.5, bid=0.0, ask=0.0)
    monkeypatch.setattr(offline_price_chain, "price_engine", _PriceEngine(tick), raising=False)
    assert ws_live._get_live_price("EUR/USD") == 2350.5


def test_price_chain_derives_mid_from_bid_and_ask_when_mid_is_absent(offline_price_chain, monkeypatch):
    tick = SimpleNamespace(mid=None, bid=2350.0, ask=2352.0)
    monkeypatch.setattr(offline_price_chain, "price_engine", _PriceEngine(tick), raising=False)
    assert ws_live._get_live_price("EUR/USD") == pytest.approx(2351.0)


def test_paper_broker_seed_is_never_served_as_a_live_price(offline_price_chain, monkeypatch):
    # 3300.0 is the paper broker's hard-coded seed, not a quote.
    broker = _Broker(prices={"EURUSD": 3300.0}, fed=())
    monkeypatch.setattr(offline_price_chain, "broker", broker, raising=False)
    assert ws_live._get_live_price("EUR/USD") is None


def test_fed_broker_price_is_served_at_level_two(offline_price_chain, monkeypatch):
    broker = _Broker(prices={"EURUSD": 2401.25}, fed={"EURUSD"})
    monkeypatch.setattr(offline_price_chain, "broker", broker, raising=False)
    assert ws_live._get_live_price("EUR/USD") == 2401.25


def test_last_known_price_is_the_final_fallback(offline_price_chain, monkeypatch):
    monkeypatch.setitem(ws_live._last_mid, "EUR/USD", 2399.0)
    assert ws_live._get_live_price("EUR/USD") == 2399.0


def test_no_price_at_any_level_returns_none_rather_than_a_fabrication(offline_price_chain):
    assert ws_live._get_live_price("EUR/USD") is None


# ── Gold: the canonical quote is authoritative ───────────────────────────


class _Quote:
    def __init__(self, mid):
        self.mid = mid


def test_gold_never_falls_through_to_the_legacy_caches(offline_price_chain, monkeypatch):
    """Gold must not be served from the price engine or the last-known cache.

    Those held the removed GC=F spot swap, so a stale gold number from either
    would be a wrong price, not a missing one."""
    from data_layer import quotes

    monkeypatch.setattr(quotes, "get_market_quote", lambda _key: None)
    offline_price_chain.price_engine = _PriceEngine(SimpleNamespace(mid=2350.5))
    monkeypatch.setitem(ws_live._last_mid, "XAU/USD", 2399.0)

    assert ws_live._get_live_price("XAU/USD") is None


def test_gold_prefers_the_canonical_quote_over_everything_else(offline_price_chain, monkeypatch):
    import importlib

    # ws_live resolves the canonical quote through the public orchestrator seam.
    seam = importlib.import_module("data_layer.orchestrator")

    monkeypatch.setattr(seam, "get_market_quote", lambda _key: _Quote(2410.0))
    offline_price_chain.price_engine = _PriceEngine(SimpleNamespace(mid=2350.5))

    assert ws_live._get_live_price("XAU/USD") == 2410.0
