# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Coverage for the live WebSocket and REST price feeds (no network).

The WebSocket transport and the aiohttp session are replaced by fakes; the
message handling, candle aggregation, reconnect and REST parsing logic is the
code under test.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

import data.real_time_price_engine as rtpe
from data.real_time_price_engine import OHLCV, RESTPriceFeed, Tick, WebSocketPriceFeed


def _ws_feed(**cfg) -> WebSocketPriceFeed:
    config = {"reconnect_delay": 0.0, "max_reconnect_delay": 0.0, "heartbeat_interval": 0.01}
    config.update(cfg)
    return WebSocketPriceFeed(["BTC-USD"], config)


def _ticker(**over) -> dict:
    msg = {
        "type": "ticker",
        "product_id": "BTC-USD",
        "time": "2026-10-09T10:00:00.000000Z",
        "best_bid": "100.0",
        "best_ask": "102.0",
        "volume_24h": "5",
        "bid_volume": "1",
        "ask_volume": "2",
    }
    msg.update(over)
    return msg


class _FakeSocket:
    """Async-iterable websocket double. Ends the stream and optionally stops the feed."""

    def __init__(self, messages=(), feed=None, is_open=True):
        self._messages = list(messages)
        self._feed = feed
        self.open = is_open
        self.send = AsyncMock()
        self.close = AsyncMock()

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for m in self._messages:
            yield m
        if self._feed is not None:
            self._feed._running = False


# ── WebSocket: message handling ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ticker_updates_last_price_buffers_and_callbacks():
    feed = _ws_feed()
    seen: list[Tick] = []
    feed.register_callback(seen.append)

    await feed._process_message(_ticker())

    last = feed.get_last_price("BTC-USD")
    assert last is not None
    assert last.mid == pytest.approx(101.0)
    assert last.spread == pytest.approx(2.0)
    assert last.volume == 5.0 and last.bid_volume == 1.0 and last.ask_volume == 2.0
    assert seen == [last]
    bars = await feed.get_ohlcv("BTC-USD", "1m")
    assert len(bars) == 1 and bars[0].open == bars[0].close == pytest.approx(101.0)


@pytest.mark.asyncio
async def test_ticker_for_an_unsubscribed_symbol_is_ignored():
    feed = _ws_feed()
    seen: list[Tick] = []
    feed.register_callback(seen.append)
    await feed._process_message(_ticker(product_id="ETH-USD"))
    assert feed.get_last_price("ETH-USD") is None
    assert seen == []


@pytest.mark.asyncio
async def test_feed_timestamp_is_used_and_a_bad_one_falls_back_to_local_clock():
    feed = _ws_feed()
    await feed._process_message(_ticker())
    expected = datetime(2026, 10, 9, 10, 0, 0, tzinfo=UTC).timestamp()
    assert feed.get_last_price("BTC-USD").timestamp == pytest.approx(expected)

    await feed._process_message(_ticker(time="not-a-time"))
    # Fallback is the local clock: it must be close to now, not the bad string.
    assert abs(feed.get_last_price("BTC-USD").timestamp - datetime.now(UTC).timestamp()) < 60


@pytest.mark.asyncio
async def test_a_missing_timestamp_uses_the_local_clock():
    feed = _ws_feed()
    msg = _ticker()
    del msg["time"]
    await feed._process_message(msg)
    assert abs(feed.get_last_price("BTC-USD").timestamp - datetime.now(UTC).timestamp()) < 60


@pytest.mark.asyncio
async def test_heartbeat_and_error_messages_are_handled_without_state_change():
    feed = _ws_feed()
    await feed._process_message({"type": "heartbeat"})
    await feed._process_message({"type": "error", "message": "bad subscribe"})
    assert feed.get_last_price("BTC-USD") is None


def test_candle_aggregation_updates_the_open_bucket_and_opens_a_new_one(monkeypatch):
    feed = _ws_feed()
    # Pin the wall clock inside one 1m bucket, then move to the next.
    base = datetime(2026, 10, 9, 10, 0, 10, tzinfo=UTC)
    clock = {"now": base}

    class _Clock:
        @staticmethod
        def now(tz=None):
            return clock["now"]

    monkeypatch.setattr(rtpe, "datetime", _Clock)

    feed._update_ohlcv_buffers("BTC-USD", Tick("BTC-USD", 0, 99, 101, 100.0, volume=1.0))
    feed._update_ohlcv_buffers("BTC-USD", Tick("BTC-USD", 0, 104, 106, 105.0, volume=2.0))
    feed._update_ohlcv_buffers("BTC-USD", Tick("BTC-USD", 0, 94, 96, 95.0, volume=3.0))
    one_min = list(feed._ohlcv_buffers["BTC-USD"]["1m"])
    assert len(one_min) == 1
    bar = one_min[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (100.0, 105.0, 95.0, 95.0)
    assert bar.volume == pytest.approx(6.0)

    clock["now"] = base.replace(minute=1)
    feed._update_ohlcv_buffers("BTC-USD", Tick("BTC-USD", 0, 109, 111, 110.0))
    assert len(feed._ohlcv_buffers["BTC-USD"]["1m"]) == 2


@pytest.mark.asyncio
async def test_get_ohlcv_limit_unknown_symbol_and_spread():
    feed = _ws_feed()
    assert await feed.get_ohlcv("NOPE", "1m") == []
    feed._ohlcv_buffers["BTC-USD"]["1m"].extend(
        OHLCV(timestamp=i, open=1, high=1, low=1, close=1, volume=0) for i in range(5)
    )
    assert [b.timestamp for b in await feed.get_ohlcv("BTC-USD", "1m", limit=2)] == [3, 4]
    assert await feed.get_ohlcv("BTC-USD", "9m") == []

    assert feed.get_spread("BTC-USD") is None
    await feed._process_message(_ticker())
    assert feed.get_spread("BTC-USD") == pytest.approx(2.0)


# ── WebSocket: receive loop, heartbeat, lifecycle ───────────────────────────


@pytest.mark.asyncio
async def test_receive_loop_survives_bad_json_and_processing_errors():
    feed = _ws_feed()
    feed._running = True
    seen: list[Tick] = []
    feed.register_callback(seen.append)
    feed._websocket = _FakeSocket(
        [
            "{not json",
            json.dumps({"type": "ticker"}),  # missing product_id -> ignored, no crash
            json.dumps(_ticker()),
        ]
    )
    await feed._receive_loop()
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_receive_loop_handles_a_transport_error_without_raising():
    feed = _ws_feed()

    class _Broken:
        def __aiter__(self):
            raise OSError("socket reset")

    feed._websocket = _Broken()
    await feed._receive_loop()  # must not raise


@pytest.mark.asyncio
async def test_heartbeat_loop_sends_only_while_the_socket_is_open():
    feed = _ws_feed(heartbeat_interval=0.001)
    feed._running = True
    sock = _FakeSocket(is_open=True)
    feed._websocket = sock
    task = asyncio.create_task(feed._heartbeat_loop())
    await asyncio.sleep(0.02)
    feed._running = False
    await task
    assert sock.send.await_count >= 1
    sent = json.loads(sock.send.await_args_list[0].args[0])
    assert sent == {"type": "heartbeat"}


@pytest.mark.asyncio
async def test_heartbeat_loop_skips_a_closed_socket_and_survives_send_failure():
    feed = _ws_feed(heartbeat_interval=0.001)
    feed._running = True
    closed = _FakeSocket(is_open=False)
    feed._websocket = closed
    task = asyncio.create_task(feed._heartbeat_loop())
    await asyncio.sleep(0.01)
    assert closed.send.await_count == 0

    failing = _FakeSocket(is_open=True)
    failing.send = AsyncMock(side_effect=OSError("gone"))
    feed._websocket = failing
    await asyncio.sleep(0.01)
    feed._running = False
    await task  # the send failure is logged, the loop keeps running and exits cleanly
    assert failing.send.await_count >= 1


@pytest.mark.asyncio
async def test_connect_subscribes_then_returns_when_the_stream_ends():
    feed = _ws_feed()
    sock = _FakeSocket(messages=[json.dumps(_ticker())], feed=feed)
    fake_lib = MagicMock()
    fake_lib.connect = AsyncMock(return_value=sock)
    original_available = rtpe.WEBSOCKETS_AVAILABLE
    rtpe.websockets = fake_lib  # type: ignore[attr-defined]
    rtpe.WEBSOCKETS_AVAILABLE = True
    try:
        await asyncio.wait_for(feed.connect(), timeout=5)
    finally:
        rtpe.WEBSOCKETS_AVAILABLE = original_available
    subscribe = json.loads(sock.send.await_args_list[0].args[0])
    assert subscribe["type"] == "subscribe"
    assert subscribe["product_ids"] == ["BTC-USD"]
    assert subscribe["channels"] == ["ticker", "heartbeat"]
    assert feed.get_last_price("BTC-USD") is not None


@pytest.mark.asyncio
async def test_connect_retries_after_a_failed_handshake(monkeypatch):
    feed = _ws_feed()
    sock = _FakeSocket(feed=feed)
    fake_lib = MagicMock()
    fake_lib.connect = AsyncMock(side_effect=[OSError("refused"), sock])
    monkeypatch.setattr(rtpe, "websockets", fake_lib, raising=False)
    monkeypatch.setattr(rtpe, "WEBSOCKETS_AVAILABLE", True)
    await asyncio.wait_for(feed.connect(), timeout=5)
    assert fake_lib.connect.await_count == 2
    assert feed._reconnect_attempts == 0  # reset by the successful handshake


@pytest.mark.asyncio
async def test_connect_requires_the_websockets_library(monkeypatch):
    monkeypatch.setattr(rtpe, "WEBSOCKETS_AVAILABLE", False)
    with pytest.raises(ImportError, match="websockets"):
        await _ws_feed().connect()


@pytest.mark.asyncio
async def test_disconnect_cancels_tasks_and_closes_the_socket():
    feed = _ws_feed()
    feed._running = True
    feed.active = True
    sock = _FakeSocket()
    feed._websocket = sock
    feed._heartbeat_task = asyncio.create_task(asyncio.sleep(60))
    feed._receive_task = asyncio.create_task(asyncio.sleep(60))
    await feed.disconnect()
    assert feed._running is False and feed.active is False
    sock.close.assert_awaited_once()
    await asyncio.sleep(0)
    assert feed._heartbeat_task.cancelled() and feed._receive_task.cancelled()


# ── REST feed ───────────────────────────────────────────────────────────────


def _rest_feed(**cfg) -> RESTPriceFeed:
    return RESTPriceFeed(["BTC-USD", "XAUUSD"], cfg)


class _Resp:
    def __init__(self, status=200, payload=None, text="body"):
        self.status = status
        self._payload = payload
        self._text = text

    async def json(self):
        return self._payload

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Session:
    def __init__(self, response=None, error=None):
        self._response = response
        self._error = error
        self.urls: list[str] = []
        self.closed = False

    def get(self, url):
        self.urls.append(url)
        if self._error is not None:
            raise self._error
        return self._response

    async def close(self):
        self.closed = True


def test_non_crypto_symbols_are_not_sent_to_coinbase():
    feed = _rest_feed()
    assert feed._is_coinbase_symbol("BTC-USD") is True
    assert feed._is_coinbase_symbol("eth/usd") is True
    assert feed._is_coinbase_symbol("XAUUSD") is False


@pytest.mark.asyncio
async def test_rest_connect_and_disconnect_manage_the_session(monkeypatch):
    feed = _rest_feed()
    fake_session = MagicMock()
    fake_session.close = AsyncMock()
    monkeypatch.setattr(rtpe, "AIOHTTP_AVAILABLE", True)
    monkeypatch.setattr(rtpe.aiohttp, "ClientSession", MagicMock(return_value=fake_session))
    await feed.connect()
    assert feed.active is True and feed._session is fake_session
    await feed.disconnect()
    fake_session.close.assert_awaited_once()
    assert feed.active is False


@pytest.mark.asyncio
async def test_rest_connect_requires_aiohttp(monkeypatch):
    monkeypatch.setattr(rtpe, "AIOHTTP_AVAILABLE", False)
    with pytest.raises(ImportError, match="aiohttp"):
        await _rest_feed().connect()


@pytest.mark.asyncio
async def test_rate_limited_request_returns_json_and_raises_on_http_error():
    feed = _rest_feed()
    feed._session = _Session(response=_Resp(200, payload={"ok": 1}))
    assert await feed._rate_limited_request("https://x/a") == {"ok": 1}

    feed._session = _Session(response=_Resp(429, text="slow down"))
    with pytest.raises(ValueError, match="HTTP 429: slow down"):
        await feed._rate_limited_request("https://x/b")


@pytest.mark.asyncio
async def test_rest_get_ohlcv_skips_non_crypto_without_a_request():
    feed = _rest_feed()
    feed._session = _Session(response=_Resp(200, payload=[]))
    assert await feed.get_ohlcv("XAUUSD", "1h") == []
    assert feed._session.urls == []


@pytest.mark.asyncio
async def test_rest_get_ohlcv_parses_legacy_list_chronologically():
    feed = _rest_feed()
    # Legacy Exchange rows are newest-first: [time, low, high, open, close, volume]
    rows = [
        [1700000300, 9, 12, 10, 11, 4],
        [1700000000, 8, 10, 9, 10, 3],
    ]
    feed._session = _Session(response=_Resp(200, payload=rows))
    bars = await feed.get_ohlcv("BTC-USD", "5m", limit=2)
    assert [b.timestamp for b in bars] == [1700000000, 1700000300]
    assert bars[0] == OHLCV(timestamp=1700000000, open=9, high=10, low=8, close=10, volume=3)
    assert "granularity=300" in feed._session.urls[0]


@pytest.mark.asyncio
async def test_rest_get_ohlcv_parses_advanced_trade_dict_and_caches():
    feed = _rest_feed()
    payload = {
        "candles": [{"start": "1700000060", "low": "1", "high": "3", "open": "2", "close": "2.5", "volume": "7"}]
    }
    feed._session = _Session(response=_Resp(200, payload=payload))
    first = await feed.get_ohlcv("BTC-USD", "1m", limit=1)
    assert first[0].timestamp == 1700000060 and first[0].volume == 7.0
    # Second call inside the TTL is served from cache: no new request.
    second = await feed.get_ohlcv("BTC-USD", "1m", limit=1)
    assert second == first
    assert len(feed._session.urls) == 1


@pytest.mark.asyncio
async def test_rest_get_ohlcv_degrades_to_empty_on_transport_error():
    feed = _rest_feed()
    feed._session = _Session(error=OSError("dns failure"))
    assert await feed.get_ohlcv("BTC-USD", "1h") == []
