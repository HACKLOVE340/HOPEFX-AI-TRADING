# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.

"""
Behavioural coverage for the I/O-facing paths of execution/paper_runner.py:
the OANDA REST poll (with a fake HTTP session), the clock and gate helpers,
the runner lifecycle, and the tick loop. The network and the event bus are
stubbed; nothing here reaches a broker.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import pytest

pytestmark = pytest.mark.unit


def _mod():
    import execution.paper_runner as pr

    return pr


class _Resp:
    def __init__(self, status: int, payload: dict | None = None):
        self.status = status
        self._payload = payload or {}

    async def json(self):
        return self._payload


class _Session:
    def __init__(self, resp: _Resp | None = None, raise_exc: Exception | None = None):
        self._resp = resp
        self._raise = raise_exc
        self.closed = False

    @asynccontextmanager
    async def get(self, url, params=None, timeout=None):
        if self._raise is not None:
            raise self._raise
        yield self._resp

    async def close(self):
        self.closed = True


def _price(bid: str, ask: str, stamp: str | None = None) -> dict:
    return {
        "prices": [{
            "bids": [{"price": bid}],
            "asks": [{"price": ask}],
            "time": stamp or datetime.now(timezone.utc).isoformat(),
        }]
    }


# ---------------------------------------------------------------------------
# OandaPricePoll
# ---------------------------------------------------------------------------


class TestOandaPricePoll:
    def test_environment_selects_practice_or_live_host(self, monkeypatch):
        pr = _mod()
        monkeypatch.setenv("OANDA_PRACTICE", "false")
        assert "api-fxtrade" in pr.OandaPricePoll("XAU/USD")._base_url
        monkeypatch.setenv("OANDA_PRACTICE", "true")
        assert "api-fxpractice" in pr.OandaPricePoll("XAU/USD")._base_url

    def test_instrument_name_uses_oanda_separator(self):
        assert _mod().OandaPricePoll("XAU/USD")._instrument == "XAU_USD"

    def test_no_session_fetch_is_none(self):
        poll = _mod().OandaPricePoll("XAU/USD")
        assert asyncio.run(poll.fetch()) is None

    def test_valid_quote_returns_bid_ask_mid(self):
        poll = _mod().OandaPricePoll("XAU/USD")
        poll._api_key = "k"
        poll._session = _Session(_Resp(200, _price("2000.0", "2000.4")))
        out = asyncio.run(poll.fetch())
        assert out["bid"] == pytest.approx(2000.0)
        assert out["ask"] == pytest.approx(2000.4)
        assert out["mid"] == pytest.approx(2000.2)
        assert abs(out["timestamp"] - time.time()) < 5

    def test_missing_or_stale_provider_timestamp_is_unavailable(self):
        pr = _mod()
        poll = pr.OandaPricePoll("XAU/USD")
        poll._api_key = "k"
        poll._session = _Session(_Resp(200, {"prices": [{"bids": [{"price": "2000"}], "asks": [{"price": "2001"}]}]}))
        assert asyncio.run(poll.fetch()) is None

        old = (datetime.now(timezone.utc) - timedelta(seconds=300)).isoformat()
        poll._session = _Session(_Resp(200, _price("2000", "2001", old)))
        assert asyncio.run(poll.fetch()) is None

    def test_http_error_is_none(self):
        poll = _mod().OandaPricePoll("XAU/USD")
        poll._api_key = "k"
        poll._session = _Session(_Resp(503))
        assert asyncio.run(poll.fetch()) is None

    def test_empty_or_zero_quote_is_none(self):
        poll = _mod().OandaPricePoll("XAU/USD")
        poll._api_key = "k"
        poll._session = _Session(_Resp(200, {"prices": []}))
        assert asyncio.run(poll.fetch()) is None
        poll._session = _Session(_Resp(200, _price("0", "2000")))
        assert asyncio.run(poll.fetch()) is None

    def test_transport_exception_is_none(self):
        poll = _mod().OandaPricePoll("XAU/USD")
        poll._api_key = "k"
        poll._session = _Session(raise_exc=ConnectionError("dns"))
        assert asyncio.run(poll.fetch()) is None

    def test_context_without_key_stays_offline(self, monkeypatch):
        for var in ("OANDA_API_KEY", "BROKER_OANDA_TOKEN", "OANDA_ACCESS_TOKEN"):
            monkeypatch.delenv(var, raising=False)

        async def _go():
            async with _mod().OandaPricePoll("XAU/USD") as poll:
                return poll._session, await poll.fetch()

        assert asyncio.run(_go()) == (None, None)

    def test_context_with_key_opens_and_closes_session(self, monkeypatch):
        monkeypatch.setenv("OANDA_API_KEY", "secret-token")
        sess = _Session()

        async def _go():
            poll = _mod().OandaPricePoll("XAU/USD")
            with mock.patch("aiohttp.ClientSession", return_value=sess):
                async with poll:
                    assert poll._session is sess
            return sess.closed

        assert asyncio.run(_go()) is True


# ---------------------------------------------------------------------------
# Clock and gate helpers
# ---------------------------------------------------------------------------


class TestClockHelpers:
    def test_clock_started_when_unstamped(self, monkeypatch):
        monkeypatch.setenv("PAPER_TRADING", "true")
        monkeypatch.setenv("OANDA_ACCOUNT_ID", "101-001")
        monkeypatch.setenv("OANDA_PRACTICE", "true")
        clock = mock.Mock()
        clock.status.return_value = {"started": False}
        with mock.patch("brokers.oanda_paper_clock.get_clock", return_value=clock):
            _mod().PaperRunner._ensure_clock_started()
        clock.maybe_start.assert_called_once_with(account_id="101-001", environment="practice")

    def test_clock_not_restarted_when_already_stamped(self):
        clock = mock.Mock()
        clock.status.return_value = {"started": True}
        with mock.patch("brokers.oanda_paper_clock.get_clock", return_value=clock):
            _mod().PaperRunner._ensure_clock_started()
        clock.maybe_start.assert_not_called()

    def test_live_environment_is_labelled_live(self, monkeypatch):
        monkeypatch.setenv("OANDA_PRACTICE", "false")
        clock = mock.Mock()
        clock.status.return_value = {"started": False}
        with mock.patch("brokers.oanda_paper_clock.get_clock", return_value=clock):
            _mod().PaperRunner._ensure_clock_started()
        assert clock.maybe_start.call_args.kwargs["environment"] == "live"

    def test_clock_failure_is_logged_not_raised(self):
        with mock.patch("brokers.oanda_paper_clock.get_clock", side_effect=RuntimeError("no disk")):
            _mod().PaperRunner._ensure_clock_started()

    def test_fill_recorder_init_clock_and_gate(self):
        rec = _mod().FillRecorder()
        clock = object()
        with mock.patch("brokers.oanda_paper_clock.get_clock", return_value=clock):
            rec._init_clock()
        assert rec._clock is clock
        rec._init_gate()
        # The gate module either loads or logs; either way the attribute is set.
        assert hasattr(rec, "_gate")

    def test_fill_recorder_init_clock_failure_is_tolerated(self):
        rec = _mod().FillRecorder()
        with mock.patch("brokers.oanda_paper_clock.get_clock", side_effect=RuntimeError("x")):
            rec._init_clock()
        assert rec._clock is None


# ---------------------------------------------------------------------------
# Lifecycle and tick loop
# ---------------------------------------------------------------------------


class TestRunnerLifecycle:
    def test_run_starts_tasks_and_shuts_down_on_stop(self, monkeypatch):
        pr = _mod()
        monkeypatch.setenv("PAPER_TRADING", "true")
        runner = pr.PaperRunner()
        router = mock.Mock()
        router.start = mock.AsyncMock()
        router.stop = mock.AsyncMock()
        router.metrics = lambda: {}
        runner._router = router

        async def _fast_tick_loop():
            runner._stop_event.set()

        async def _fast_recorder_run(stop):
            await stop.wait()

        bus = mock.Mock()
        bus.connect = mock.AsyncMock()
        bus.close = mock.AsyncMock()

        with (
            mock.patch.object(runner, "_ensure_clock_started"),
            mock.patch.object(runner, "_build_router", return_value=router),
            mock.patch.object(runner, "_tick_loop", side_effect=_fast_tick_loop),
            mock.patch.object(runner._fill_recorder, "run", side_effect=_fast_recorder_run),
            mock.patch("core.event_bus.bus", new=bus),
        ):
            asyncio.run(runner.run())

        bus.connect.assert_awaited_once()
        router.start.assert_awaited_once()
        router.stop.assert_awaited_once()
        bus.close.assert_awaited_once()

    def test_run_refuses_without_paper_mode(self, monkeypatch):
        monkeypatch.delenv("PAPER_TRADING", raising=False)
        with pytest.raises(SystemExit):
            asyncio.run(_mod().PaperRunner().run())

    def test_stop_sets_the_event(self):
        runner = _mod().PaperRunner()
        asyncio.run(runner.stop())
        assert runner._stop_event.is_set()


class TestTickLoop:
    def _runner(self, pr, *, fills: int = 0):
        runner = pr.PaperRunner()
        runner._fill_recorder = SimpleNamespace(fill_count=fills)
        runner._stop_event = asyncio.Event()
        return runner

    def test_loop_publishes_tick_and_routes_signal_to_orders(self):
        pr = _mod()
        runner = self._runner(pr)
        signal = {
            "direction": "BUY",
            "confidence": 0.9,
            "timestamp": 1.0,
            "probability": None,
        }
        runner._signal_engine = mock.Mock(on_tick=mock.Mock(return_value=signal))
        publish_tick = mock.AsyncMock()
        publish_signal = mock.AsyncMock()
        publish = mock.AsyncMock()
        bus = SimpleNamespace(publish_tick=publish_tick, publish_signal=publish_signal, publish=publish)

        calls = {"n": 0}
        quote_ts = time.time() - 5

        async def _fetch(self_):
            calls["n"] += 1
            if calls["n"] >= 2:
                runner._stop_event.set()
            return {"bid": 2000.0, "ask": 2000.2, "mid": 2000.1, "timestamp": quote_ts}

        with (
            mock.patch.object(pr.OandaPricePoll, "fetch", _fetch),
            mock.patch.object(pr, "_TICK_INTERVAL_S", 0),
            mock.patch("core.event_bus.bus", new=bus),
        ):
            asyncio.run(runner._tick_loop())

        assert publish_tick.await_count >= 1
        assert publish_tick.await_args_list[0].args[0]["timestamp"] == quote_ts
        assert publish_tick.await_args_list[0].args[0]["source"] == "oanda_rest_poll"
        publish_signal.assert_awaited()
        order_call = publish.await_args_list[0]
        assert order_call.args[1]["type"] == "order_request"
        assert order_call.args[1]["direction"] == "BUY"
        assert order_call.args[1]["price_timestamp"] == quote_ts

    def test_loop_does_not_signal_from_a_stale_quote(self, monkeypatch):
        pr = _mod()
        runner = self._runner(pr)
        runner._signal_engine = mock.Mock()
        calls = {"n": 0}
        stale_ts = time.time() - 300

        async def _fetch(self_):
            calls["n"] += 1
            if calls["n"] >= 2:
                runner._stop_event.set()
            return {"bid": 2000.0, "ask": 2000.2, "mid": 2000.1, "timestamp": stale_ts}

        monkeypatch.setattr(pr, "_PRICE_STALE_SECONDS", 120)
        with (
            mock.patch.object(pr.OandaPricePoll, "fetch", _fetch),
            mock.patch.object(pr, "_TICK_INTERVAL_S", 0),
        ):
            asyncio.run(runner._tick_loop())

        runner._signal_engine.on_tick.assert_not_called()

    def test_loop_idles_when_no_quote_and_no_offline_price(self):
        pr = _mod()
        runner = self._runner(pr)
        runner._signal_engine = mock.Mock()
        calls = {"n": 0}

        async def _fetch(self_):
            calls["n"] += 1
            if calls["n"] >= 2:
                runner._stop_event.set()

        with (
            mock.patch.object(pr.OandaPricePoll, "fetch", _fetch),
            mock.patch.object(runner, "_offline_tick", return_value=None),
            mock.patch.object(pr, "_TICK_INTERVAL_S", 0),
        ):
            asyncio.run(runner._tick_loop())
        runner._signal_engine.on_tick.assert_not_called()

    def test_loop_stops_at_max_fills(self):
        pr = _mod()
        runner = self._runner(pr, fills=5)
        runner._signal_engine = mock.Mock(on_tick=mock.Mock(return_value=None))
        bus = SimpleNamespace(publish_tick=mock.AsyncMock(), publish_signal=mock.AsyncMock(), publish=mock.AsyncMock())

        async def _fetch(self_):
            return {"bid": 1.0, "ask": 1.0, "mid": 1.0, "timestamp": time.time()}

        with (
            mock.patch.object(pr.OandaPricePoll, "fetch", _fetch),
            mock.patch.object(pr, "_MAX_FILLS", 5),
            mock.patch.object(pr, "_TICK_INTERVAL_S", 0),
            mock.patch("core.event_bus.bus", new=bus),
        ):
            asyncio.run(runner._tick_loop())
        assert runner._stop_event.is_set()
