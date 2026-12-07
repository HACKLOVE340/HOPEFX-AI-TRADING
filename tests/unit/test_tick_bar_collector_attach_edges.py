# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Edge behaviour of `TickBarCollector.attach()` and the bar timestamp fallbacks.

Companion to test_tick_bar_collector_attaches_to_the_orchestrator.py: an orchestrator
that cannot deliver ticks must leave the collector detached (so the chart says it is
frozen) rather than pretending to be attached, and a bar with no usable time must carry
`None`, never an invented one.
"""

from __future__ import annotations

from datetime import UTC, datetime

from data_layer.tick_bars import TickBarCollector, _bar_to_dict


class _Fake:
    def __init__(self) -> None:
        self.subscribed: list[str] = []

    def subscribe_ticks(self, name, callback) -> None:
        self.subscribed.append(name)


class _NoSubscribe:
    pass


class _RaisingSubscribe:
    def subscribe_ticks(self, name, callback) -> None:
        raise RuntimeError("bus down")


def test_attach_is_idempotent_and_does_not_subscribe_twice():
    fake = _Fake()
    collector = TickBarCollector()
    assert collector.attach(fake) is True
    assert collector.attach(fake) is True
    assert fake.subscribed == ["ohlcv_tick_bars"]


def test_an_orchestrator_without_a_tick_subscription_is_refused_not_faked():
    collector = TickBarCollector()
    assert collector.attach(_NoSubscribe()) is False
    assert collector._subscribed is False


def test_a_subscription_that_raises_leaves_the_collector_detached():
    collector = TickBarCollector()
    assert collector.attach(_RaisingSubscribe()) is False
    assert collector._subscribed is False


def test_bar_timestamp_falls_back_from_close_to_open_and_never_invents_one():
    class _Bar:
        open = 1.0

    closed = _Bar()
    closed.close_time = datetime(2026, 1, 1, tzinfo=UTC)
    assert _bar_to_dict(closed)["timestamp"] == datetime(2026, 1, 1, tzinfo=UTC).timestamp()

    opened = _Bar()
    opened.bar_open_ts = 0
    # bar_open_ts == 0 is falsy; the epoch fallback must still not crash or invent a time
    assert _bar_to_dict(opened)["timestamp"] in (None, 0.0)

    later = _Bar()
    later.bar_open_ts = 1_700_000_000
    assert _bar_to_dict(later)["timestamp"] == 1_700_000_000.0  # epoch seconds, as OHLCVBar declares

    assert _bar_to_dict(_Bar())["timestamp"] is None
