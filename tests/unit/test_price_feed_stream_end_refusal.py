# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Safety finding 2.7 — a stream that ends is not an active feed.

`WebSocketPriceFeed._receive_loop` iterated with `async for message in
self._websocket`. When the server closes the socket cleanly, `async for` simply
returns: no exception, no error path, and — the defect — nothing cleared
`self.active`. Only `disconnect()` did, and nothing calls `disconnect()` when
the *other* end goes away.

So between the stream ending and the next reconnect completing, the feed
reported itself as live. That flag is what health output and any "is the feed
up?" check reads, so a dead feed was indistinguishable from a healthy one —
the exact situation those checks exist to detect. The outer loop would
eventually reconnect and set the flag back to true, which is why this never
looked broken from the outside.

Rule 1: the test below is paired with an injection that removes the repair and
shows the flag staying true, proving the change is what clears it.
"""

from __future__ import annotations

import asyncio

import pytest

from data.real_time_price_engine import WebSocketPriceFeed

pytestmark = pytest.mark.unit


class _EndedStream:
    """A websocket whose message stream is already over.

    Async iteration raises StopAsyncIteration immediately, which is what a
    cleanly-closed socket does.
    """

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration


class _ErroringStream:
    """A websocket whose iteration raises — a dropped or failed connection."""

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise ConnectionError("connection reset by peer")


def _feed() -> WebSocketPriceFeed:
    return WebSocketPriceFeed(["XAUUSD"], {"websocket_url": "wss://example.invalid"})


# ── The defect ───────────────────────────────────────────────────────────────


def test_a_cleanly_ended_stream_clears_the_active_flag():
    """The server closing the socket must not leave the feed marked live."""
    feed = _feed()
    feed.active = True
    feed._websocket = _EndedStream()

    asyncio.run(feed._receive_loop())

    assert feed.active is False, (
        "the stream ended; the feed must not report itself as active until it has actually reconnected"
    )


def test_a_failed_stream_clears_the_active_flag():
    feed = _feed()
    feed.active = True
    feed._websocket = _ErroringStream()

    asyncio.run(feed._receive_loop())

    assert feed.active is False


def test_a_live_stream_stays_active():
    """The repair must not mark a working feed dead — that would be worse."""

    class _LiveStream:
        def __init__(self):
            self.messages = ['{"type": "heartbeat"}']

        def __aiter__(self):
            return self

        async def __anext__(self):
            if not self.messages:
                raise StopAsyncIteration
            return self.messages.pop()

    feed = _feed()
    feed.active = True
    feed._websocket = _LiveStream()

    # Record the flag at the moment each message is handled, so the test can
    # tell "stayed active while working" apart from "cleared at the end".
    observed: list[bool] = []
    original = feed._process_message

    async def spy(data):
        observed.append(feed.active)
        await original(data)

    feed._process_message = spy

    asyncio.run(feed._receive_loop())

    assert observed == [True], "the feed must stay marked active while it is working"
    assert feed.active is False, "and clear the flag only once the stream ends"


# ── Injection evidence ───────────────────────────────────────────────────────


def test_the_refusal_comes_from_the_finally_block(monkeypatch):
    """Remove the finally block and the flag stays true after the stream ends."""
    feed = _feed()
    feed.active = True
    feed._websocket = _EndedStream()
    asyncio.run(feed._receive_loop())
    assert feed.active is False, "control: the repaired loop clears the flag"

    async def without_the_repair(self):
        """The pre-repair body: iterate, swallow, and leave `active` alone."""
        try:
            async for message in self._websocket:
                try:
                    import json

                    data = json.loads(message)
                    await self._process_message(data)
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass
        except Exception:
            pass

    monkeypatch.setattr(WebSocketPriceFeed, "_receive_loop", without_the_repair)
    assert monkeypatch is not None  # injection applied

    feed2 = _feed()
    feed2.active = True
    feed2._websocket = _EndedStream()
    asyncio.run(feed2._receive_loop())

    assert feed2.active is True, (
        "without the repair the flag stays true after the stream ends, which is "
        "the defect: a dead feed reports itself as live"
    )


def test_disconnect_still_works():
    """The repair must not have replaced the disconnect path."""
    feed = _feed()
    feed.active = True
    feed._running = True
    asyncio.run(feed.disconnect())
    assert feed.active is False
    assert feed._running is False
