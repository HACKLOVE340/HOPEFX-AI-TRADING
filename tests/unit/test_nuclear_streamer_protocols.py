# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Wire-protocol tests for the Finnhub, Twelve Data and Polygon stream loops.

`tests/unit/test_nuclear_streamer.py` covers the tick path and the back-off
wrapper. These cover the three WebSocket loops themselves: the subscribe and
auth handshakes, every message type each provider sends, timestamp
normalisation, and the error frames that must raise.

No network is used. `websockets.connect` is replaced with a scripted socket.
A scripted frame is either a message or an exception. When the script runs
out the socket clears the streamer's ``_running`` flag and raises
``TimeoutError``, which the loops treat as a quiet socket and exit on.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")

pytestmark = pytest.mark.unit


class _ScriptedWS:
    def __init__(self, owner, frames):
        self._owner = owner
        self._frames = list(frames)
        self.sent: list[str] = []
        self.pings = 0

    async def recv(self):
        if not self._frames:
            self._owner._running = False
            raise TimeoutError
        item = self._frames.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def send(self, msg):
        self.sent.append(msg)

    async def ping(self):
        self.pings += 1


class _FakeConnect:
    def __init__(self, ws):
        self._ws = ws

    async def __aenter__(self):
        return self._ws

    async def __aexit__(self, *exc):
        return False


def _streamer():
    from data_feed.nuclear_streamer import NuclearStreamer

    s = NuclearStreamer(prometheus_port=0)
    s._running = True
    s.process_tick = AsyncMock()
    s._finnhub_key = "fh-key"
    s._twelve_key = "td-key"
    s._polygon_key = "pg-key"
    return s


@pytest.fixture
def wire(monkeypatch):
    """Return a function that installs a scripted socket for one stream call."""
    import data_feed.nuclear_streamer as ns

    def install(streamer, frames):
        ws = _ScriptedWS(streamer, frames)
        monkeypatch.setattr(ns.websockets, "connect", lambda *a, **k: _FakeConnect(ws))
        return ws

    return install


def _json(obj) -> str:
    return json.dumps(obj)


# ── Finnhub ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_finnhub_subscribes_to_spot_gold_after_the_hello_frame(wire):
    s = _streamer()
    ws = wire(s, [_json({"type": "hello"})])
    await s._finnhub_stream()
    assert json.loads(ws.sent[0]) == {"type": "subscribe", "symbol": "OANDA:XAU_USD"}


@pytest.mark.asyncio
async def test_finnhub_trade_frame_delivers_each_priced_trade_in_seconds(wire):
    s = _streamer()
    frames = [
        _json({"type": "hello"}),
        _json(
            {
                "type": "trade",
                "data": [
                    {"p": 2340.5, "t": 1_700_000_000_000},
                    {"p": None, "t": 1_700_000_001_000},  # no price: skipped
                    {"p": 2341.0, "t": None},  # no time: skipped
                    {"p": 2342.25, "t": 1_700_000_002_500},
                ],
            }
        ),
    ]
    wire(s, frames)
    await s._finnhub_stream()
    assert s.process_tick.await_args_list == [
        ((2340.5, 1_700_000_000.0, "finnhub"),),
        ((2342.25, 1_700_000_002.5, "finnhub"),),
    ]


@pytest.mark.asyncio
async def test_finnhub_trade_frame_with_no_data_delivers_nothing(wire):
    s = _streamer()
    wire(s, [_json({"type": "hello"}), _json({"type": "trade"})])
    await s._finnhub_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_finnhub_answers_a_server_ping_with_a_pong(wire):
    s = _streamer()
    ws = wire(s, [_json({"type": "hello"}), _json({"type": "ping"})])
    await s._finnhub_stream()
    assert json.loads(ws.sent[-1]) == {"type": "pong"}


@pytest.mark.asyncio
async def test_finnhub_ignores_unknown_message_types(wire):
    s = _streamer()
    wire(s, [_json({"type": "hello"}), _json({"type": "news", "x": 1})])
    await s._finnhub_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_finnhub_error_frame_raises_with_the_server_message(wire):
    s = _streamer()
    wire(s, [_json({"type": "hello"}), _json({"type": "error", "msg": "invalid token"})])
    with pytest.raises(RuntimeError, match="invalid token"):
        await s._finnhub_stream()


@pytest.mark.asyncio
async def test_finnhub_quiet_socket_is_pinged_and_keeps_listening(wire):
    s = _streamer()
    ws = wire(s, [_json({"type": "hello"})])
    await s._finnhub_stream()
    # The script ends with a TimeoutError: the loop pings once, then exits.
    assert ws.pings == 1


# ── Twelve Data ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_twelve_data_sends_the_xauusd_subscription(wire):
    s = _streamer()
    ws = wire(s, [])
    await s._twelve_stream()
    assert json.loads(ws.sent[0]) == {"action": "subscribe", "params": {"symbols": "XAU/USD"}}


@pytest.mark.asyncio
async def test_twelve_data_millisecond_timestamp_is_normalised_to_seconds(wire):
    s = _streamer()
    wire(
        s,
        [
            _json({"event": "subscribe-status", "status": "ok"}),
            _json({"event": "price", "price": 2350.1, "timestamp": 1_700_000_000_000}),
        ],
    )
    await s._twelve_stream()
    s.process_tick.assert_awaited_once_with(2350.1, 1_700_000_000.0, "twelvedata")


@pytest.mark.asyncio
async def test_twelve_data_second_timestamp_is_used_as_is(wire):
    s = _streamer()
    wire(s, [_json({"event": "price", "price": 2351.0, "timestamp": 1_700_000_000})])
    await s._twelve_stream()
    s.process_tick.assert_awaited_once_with(2351.0, 1_700_000_000.0, "twelvedata")


@pytest.mark.asyncio
async def test_twelve_data_naive_iso_timestamp_is_read_as_utc(wire):
    s = _streamer()
    wire(s, [_json({"event": "price", "price": 2352.0, "timestamp": "2026-10-27T10:00:00"})])
    await s._twelve_stream()
    expected = datetime(2026, 10, 27, 10, 0, 0, tzinfo=timezone.utc).timestamp()
    ((_, ts, _),) = [c.args for c in s.process_tick.await_args_list]
    assert ts == pytest.approx(expected)


@pytest.mark.asyncio
async def test_twelve_data_aware_iso_timestamp_keeps_its_offset(wire):
    s = _streamer()
    wire(s, [_json({"event": "price", "price": 2352.0, "timestamp": "2026-10-27T11:00:00+01:00"})])
    await s._twelve_stream()
    expected = datetime(2026, 10, 27, 10, 0, 0, tzinfo=timezone.utc).timestamp()
    ((_, ts, _),) = [c.args for c in s.process_tick.await_args_list]
    assert ts == pytest.approx(expected)


@pytest.mark.asyncio
async def test_twelve_data_unparseable_timestamp_falls_back_to_now(wire):
    s = _streamer()
    before = time.time()
    wire(s, [_json({"event": "price", "price": 2353.0, "timestamp": "not-a-time"})])
    await s._twelve_stream()
    ((_, ts, _),) = [c.args for c in s.process_tick.await_args_list]
    assert before <= ts <= time.time()


@pytest.mark.asyncio
async def test_twelve_data_price_without_price_or_timestamp_is_skipped(wire):
    s = _streamer()
    wire(
        s,
        [
            _json({"event": "price", "timestamp": 1_700_000_000}),
            _json({"event": "price", "price": 2354.0}),
        ],
    )
    await s._twelve_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_twelve_data_heartbeat_is_accepted_without_a_tick(wire):
    s = _streamer()
    wire(s, [_json({"event": "heartbeat"})])
    await s._twelve_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_twelve_data_rejected_subscription_raises(wire):
    s = _streamer()
    wire(s, [_json({"event": "subscribe-status", "status": "error", "message": "no plan"})])
    with pytest.raises(RuntimeError, match="subscribe error"):
        await s._twelve_stream()


@pytest.mark.asyncio
async def test_twelve_data_error_event_raises_with_the_server_message(wire):
    s = _streamer()
    wire(s, [_json({"event": "error", "message": "rate limited"})])
    with pytest.raises(RuntimeError, match="rate limited"):
        await s._twelve_stream()


@pytest.mark.asyncio
async def test_twelve_data_quiet_socket_is_pinged(wire):
    s = _streamer()
    ws = wire(s, [])
    await s._twelve_stream()
    assert ws.pings == 1


# ── Polygon ───────────────────────────────────────────────────────────────────


def _polygon_frames(*data_frames):
    return [
        _json([{"status": "connected"}]),
        _json([{"status": "auth_success"}]),
        _json([{"status": "success", "message": "subscribed to C.XAU/USD"}]),
        *data_frames,
    ]


@pytest.mark.asyncio
async def test_polygon_authenticates_with_the_key_then_subscribes(wire):
    s = _streamer()
    ws = wire(s, _polygon_frames())
    await s._polygon_stream()
    assert json.loads(ws.sent[0]) == {"action": "auth", "params": "pg-key"}
    assert json.loads(ws.sent[1]) == {"action": "subscribe", "params": "C.XAU/USD"}


@pytest.mark.asyncio
async def test_polygon_quote_is_the_mid_price_when_bid_and_ask_are_present(wire):
    s = _streamer()
    wire(s, _polygon_frames(_json([{"ev": "C", "b": 2340.0, "a": 2342.0, "t": 1_700_000_000_000}])))
    await s._polygon_stream()
    s.process_tick.assert_awaited_once_with(2341.0, 1_700_000_000.0, "polygon")


@pytest.mark.asyncio
async def test_polygon_quote_uses_the_ask_when_there_is_no_bid(wire):
    s = _streamer()
    wire(s, _polygon_frames(_json([{"ev": "C", "a": 2343.0, "t": 1_700_000_000_000}])))
    await s._polygon_stream()
    s.process_tick.assert_awaited_once_with(2343.0, 1_700_000_000.0, "polygon")


@pytest.mark.asyncio
async def test_polygon_quote_without_an_ask_or_a_time_is_skipped(wire):
    s = _streamer()
    wire(
        s,
        _polygon_frames(
            _json([{"ev": "C", "b": 2340.0, "t": 1_700_000_000_000}]),  # no ask
            _json([{"ev": "C", "a": 2344.0}]),  # no time
        ),
    )
    await s._polygon_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_polygon_single_object_frame_is_treated_as_a_one_item_batch(wire):
    s = _streamer()
    wire(s, _polygon_frames(_json({"ev": "C", "a": 2345.0, "t": 1_700_000_000_000})))
    await s._polygon_stream()
    s.process_tick.assert_awaited_once_with(2345.0, 1_700_000_000.0, "polygon")


@pytest.mark.asyncio
async def test_polygon_status_events_are_not_ticks(wire):
    s = _streamer()
    wire(s, _polygon_frames(_json([{"ev": "status", "status": "ok"}])))
    await s._polygon_stream()
    s.process_tick.assert_not_awaited()


@pytest.mark.asyncio
async def test_polygon_auth_failure_raises_with_the_server_reply(wire):
    s = _streamer()
    wire(s, [_json([{"status": "auth_failed", "message": "bad key"}])])
    with pytest.raises(RuntimeError, match="auth failed"):
        await s._polygon_stream()


@pytest.mark.asyncio
async def test_polygon_auth_with_no_reply_raises_a_timeout(wire):
    s = _streamer()
    wire(s, [_json([{"status": "connected"}]), TimeoutError()])
    with pytest.raises(RuntimeError, match="auth timed out"):
        await s._polygon_stream()


@pytest.mark.asyncio
async def test_polygon_rejected_subscription_raises(wire):
    s = _streamer()
    wire(
        s,
        [
            _json([{"status": "auth_success"}]),
            _json([{"status": "error", "message": "unknown symbol"}]),
        ],
    )
    with pytest.raises(RuntimeError, match="subscribe failed"):
        await s._polygon_stream()


@pytest.mark.asyncio
async def test_polygon_subscription_with_no_reply_raises_a_timeout(wire):
    s = _streamer()
    wire(s, [_json([{"status": "auth_success"}]), TimeoutError()])
    with pytest.raises(RuntimeError, match="subscribe timed out"):
        await s._polygon_stream()


@pytest.mark.asyncio
async def test_polygon_quiet_socket_is_pinged(wire):
    s = _streamer()
    ws = wire(s, _polygon_frames())
    await s._polygon_stream()
    assert ws.pings == 1


# ── preamble helper ───────────────────────────────────────────────────────────


class _Frames:
    def __init__(self, frames):
        self._frames = list(frames)

    async def recv(self):
        if not self._frames:
            await asyncio.sleep(3600)  # never answers: the caller's timeout must end it
        return self._frames.pop(0)


@pytest.mark.asyncio
async def test_recv_status_returns_an_unexpected_status_so_the_caller_can_raise():
    from data_feed.nuclear_streamer import _polygon_recv_status

    frame = await _polygon_recv_status(_Frames([_json([{"status": "auth_failed"}])]), expected="auth_success")
    assert frame == {"status": "auth_failed"}


@pytest.mark.asyncio
async def test_recv_status_accepts_any_of_several_expected_statuses():
    from data_feed.nuclear_streamer import _polygon_recv_status

    frame = await _polygon_recv_status(_Frames([_json({"status": "subscribed"})]), expected=("success", "subscribed"))
    assert frame == {"status": "subscribed"}


@pytest.mark.asyncio
async def test_recv_status_returns_none_when_nothing_arrives_in_time():
    from data_feed.nuclear_streamer import _polygon_recv_status

    assert await _polygon_recv_status(_Frames([]), expected="auth_success", timeout=0.05) is None
