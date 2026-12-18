# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""data/market_ingest.py: streaming loops, staleness, lifecycle.

Fire-and-forget conversion of `MarketIngest.start` needs this module covered
first (see tests/unit/test_background_task_references_only_fall.py). Everything
here runs without a network or a real exchange: the exchange object, the aiohttp
session and the EventBus are fakes.
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest

from data import market_ingest as mi

pytestmark = pytest.mark.unit


class _Bus:
    def __init__(self) -> None:
        self.ticks: list[dict] = []
        self.breaches: list[dict] = []
        self.connected = 0

    async def connect(self) -> None:
        self.connected += 1

    async def publish_tick(self, tick: dict) -> None:
        self.ticks.append(tick)

    async def publish_breach(self, payload: dict) -> None:
        self.breaches.append(payload)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    bus = _Bus()
    monkeypatch.setattr(mi, "bus", bus)
    monkeypatch.setattr(mi, "_INGEST_RUNNING", False)
    monkeypatch.setattr(mi, "STALE_TIMEOUT_S", 10.0)
    monkeypatch.setattr(mi, "REST_POLL_S", 0.0)
    monkeypatch.setattr(mi, "WS_RECONNECT_BASE", 0.0)
    monkeypatch.setattr(mi, "WS_RECONNECT_MAX", 0.0)
    return bus


def _ingest() -> mi.MarketIngest:
    return mi.MarketIngest()


# ── staleness guard ───────────────────────────────────────────────────────────


async def test_staleness_fires_once_when_no_tick_arrives(_isolated, monkeypatch):
    guard = mi._StalenessGuard()
    guard._last_tick_ts -= 60.0  # 60 s of silence against a 10 s limit

    await guard.check()
    await guard.check()  # second check must not publish again

    assert len(_isolated.breaches) == 1
    breach = _isolated.breaches[0]
    assert breach["reason"] == "stale_feed"
    assert breach["symbol"] == mi.SYMBOL
    assert breach["age_s"] >= 60.0


async def test_a_fresh_tick_rearms_the_staleness_breach(_isolated):
    guard = mi._StalenessGuard()
    guard._last_tick_ts -= 60.0
    await guard.check()
    guard.touch()
    guard._last_tick_ts -= 60.0
    await guard.check()

    assert len(_isolated.breaches) == 2


async def test_no_breach_while_ticks_are_recent(_isolated):
    guard = mi._StalenessGuard()
    await guard.check()
    assert _isolated.breaches == []


# ── tick validation and emission ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("bid", "ask"),
    [(0.0, 1.0), (1.0, 0.0), (-1.0, 1.0), (2.0, 1.0), (1.0, 1.0)],
)
def test_validator_rejects_non_positive_and_inverted(bid, ask):
    assert mi._validate_tick(bid, ask, "XAU/USD") is False


@pytest.mark.parametrize("bid,ask", [(float("nan"), 2000.0), (2000.0, float("nan")), (float("inf"), float("inf"))])
def test_validator_rejects_nonfinite_quotes(bid, ask):
    assert mi._validate_tick(bid, ask, "XAU/USD") is False


def test_validator_rejects_a_spread_over_the_limit(monkeypatch):
    monkeypatch.setattr(mi, "MAX_SPREAD_USD", 5.0)
    assert mi._validate_tick(100.0, 106.0, "XAU/USD") is False
    assert mi._validate_tick(100.0, 105.0, "XAU/USD") is True


async def test_emit_publishes_a_valid_tick_with_its_derived_fields(_isolated):
    ingest = _ingest()
    await ingest._emit_tick(2000.0, 2000.4, extra={"last": None, "volume": 7.0})

    assert len(_isolated.ticks) == 1
    tick = _isolated.ticks[0]
    assert tick["bid"] == 2000.0 and tick["ask"] == 2000.4
    assert tick["mid"] == 2000.2
    assert tick["spread"] == pytest.approx(0.4)
    assert tick["seq"] == 1
    assert tick["volume"] == 7.0
    assert "last" not in tick  # None extras are dropped
    assert ingest.tick_count == 1
    assert ingest.last_tick is tick


async def test_extra_fields_cannot_replace_validated_tick_fields(_isolated):
    ingest = _ingest()
    await ingest._emit_tick(
        2000.0,
        2000.4,
        extra={
            "symbol": "BTCUSD",
            "bid": -1,
            "ask": -2,
            "mid": float("nan"),
            "timestamp": "bad",
            "seq": 999,
            "volume": 7,
        },
    )
    tick = _isolated.ticks[0]
    assert tick["symbol"] == mi.SYMBOL and tick["bid"] == 2000.0 and tick["ask"] == 2000.4
    assert tick["mid"] == 2000.2 and tick["timestamp"] != "bad" and tick["seq"] == 1
    assert tick["volume"] == 7


async def test_emit_drops_an_invalid_tick_and_counts_nothing(_isolated):
    ingest = _ingest()
    await ingest._emit_tick(2000.0, 1999.0)

    assert _isolated.ticks == []
    assert ingest.tick_count == 0
    assert ingest.last_tick is None


async def test_emit_does_not_reset_staleness_for_a_rejected_tick(_isolated):
    ingest = _ingest()
    ingest._staleness._last_tick_ts -= 60.0
    await ingest._emit_tick(0.0, 0.0)
    await ingest._staleness.check()

    assert len(_isolated.breaches) == 1


async def test_a_tick_rejected_by_the_lookahead_guard_is_not_published(_isolated, monkeypatch):
    class FutureTimestampError(Exception):
        pass

    class StaleDataError(Exception):
        pass

    class _RefusingGuard:
        strict = True

        def __init__(self, **_kwargs) -> None:
            pass

        def validate_tick(self, _tick, symbol):
            raise FutureTimestampError("tick is from the future")

    fake = types.ModuleType("risk.lookahead_guard")
    fake.LiveTradingGuard = _RefusingGuard
    fake.FutureTimestampError = FutureTimestampError
    fake.StaleDataError = StaleDataError
    monkeypatch.setitem(sys.modules, "risk.lookahead_guard", fake)

    ingest = _ingest()
    await ingest._emit_tick(2000.0, 2000.4)

    assert _isolated.ticks == []
    assert ingest.tick_count == 0


async def test_an_unavailable_lookahead_guard_does_not_publish_or_reset_staleness(_isolated, monkeypatch):
    broken = types.ModuleType("risk.lookahead_guard")

    class _Broken:
        def __init__(self, **_kwargs) -> None:
            raise OSError("guard backend down")

    broken.LiveTradingGuard = _Broken
    broken.FutureTimestampError = type("FutureTimestampError", (Exception,), {})
    broken.StaleDataError = type("StaleDataError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "risk.lookahead_guard", broken)

    ingest = _ingest()
    ingest._staleness._last_tick_ts -= 60.0
    await ingest._emit_tick(2000.0, 2000.4)
    await ingest._staleness.check()

    assert _isolated.ticks == []
    assert ingest.tick_count == 0 and ingest.last_tick is None
    assert len(_isolated.breaches) == 1


async def test_non_strict_lookahead_guard_does_not_publish(_isolated):
    from risk.lookahead_guard import LiveTradingGuard

    ingest = _ingest()
    ingest._live_guard = LiveTradingGuard(strict=False)
    await ingest._emit_tick(2000.0, 2000.4)
    assert _isolated.ticks == [] and ingest.tick_count == 0


@pytest.mark.parametrize("bid,ask", [(float("nan"), 2000.0), (2000.0, float("nan"))])
async def test_nonfinite_quote_does_not_publish_or_reset_staleness(_isolated, bid, ask):
    ingest = _ingest()
    ingest._staleness._last_tick_ts -= 60.0
    await ingest._emit_tick(bid, ask)
    await ingest._staleness.check()
    assert _isolated.ticks == [] and ingest.tick_count == 0
    assert len(_isolated.breaches) == 1


async def test_every_hundredth_tick_is_logged(_isolated, caplog):
    ingest = _ingest()
    caplog.set_level("INFO", logger=mi.logger.name)
    for _ in range(100):
        await ingest._emit_tick(2000.0, 2000.4)

    assert ingest.tick_count == 100
    assert any("Tick #100" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "ticker",
    [
        {"last": 2000.0},
        {"bid": 1999.0, "last": 2000.0},
        {"ask": 2001.0, "last": 2000.0},
        {"bid": 0, "ask": 2001.0, "last": 2000.0},
        {"bid": 1999.0, "ask": None, "last": 2000.0},
        {"bid": "bad", "ask": 2001.0, "last": 2000.0},
        {"bid": True, "ask": 2.0, "last": 1.5},
    ],
)
async def test_handle_ticker_rejects_missing_or_invalid_sides_without_last_fallback(_isolated, ticker):
    ingest = _ingest()
    ingest._staleness._last_tick_ts -= 60.0
    await ingest._handle_ticker(ticker)
    await ingest._staleness.check()
    assert _isolated.ticks == [] and ingest.tick_count == 0
    assert len(_isolated.breaches) == 1


@pytest.mark.parametrize("bid,ask", [(2000.0, 2000.4), ("2000.0", "2000.4")])
async def test_handle_ticker_publishes_bid_and_ask(_isolated, bid, ask):
    ingest = _ingest()
    await ingest._handle_ticker({"bid": bid, "ask": ask, "last": 2000.2, "baseVolume": 3.0})

    assert _isolated.ticks[0]["bid"] == 2000.0 and _isolated.ticks[0]["ask"] == 2000.4
    assert _isolated.ticks[0]["volume"] == 3.0
    assert _isolated.ticks[0]["last"] == 2000.2


# ── WebSocket loop ────────────────────────────────────────────────────────────


class _Exchange:
    """Yields the scripted results of watch_ticker, in order."""

    def __init__(self, script: list) -> None:
        self._script = list(script)
        self.closed = False

    async def watch_ticker(self, _symbol):
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def close(self) -> None:
        self.closed = True


async def test_ws_loop_publishes_each_ticker_then_stops_when_cancelled(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True
    exchange = _Exchange(
        [
            {"bid": 2000.0, "ask": 2000.4},
            {"bid": 2000.1, "ask": 2000.5},
            asyncio.CancelledError(),
        ]
    )
    monkeypatch.setattr(ingest, "_build_exchange_ws", lambda: exchange)

    await ingest._ws_loop()

    assert [t["bid"] for t in _isolated.ticks] == [2000.0, 2000.1]


async def test_ws_loop_reconnects_after_a_transient_error(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True
    builds: list[_Exchange] = []

    def _build():
        if not builds:
            ex = _Exchange([RuntimeError("socket dropped")])
        else:
            ex = _Exchange([{"bid": 2000.0, "ask": 2000.4}, asyncio.CancelledError()])
            ingest._running = True
        builds.append(ex)
        return ex

    monkeypatch.setattr(ingest, "_build_exchange_ws", _build)
    await ingest._ws_loop()

    assert len(builds) == 2  # reconnected once
    assert len(_isolated.ticks) == 1
    assert builds[0].closed is True  # the stale exchange was closed before reconnecting


async def test_ws_loop_survives_a_failing_close_on_reconnect(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True

    class _BadClose(_Exchange):
        async def close(self):
            raise OSError("close failed")

    builds: list = []

    def _build():
        ex = _BadClose([RuntimeError("drop")]) if not builds else _Exchange([asyncio.CancelledError()])
        builds.append(ex)
        return ex

    monkeypatch.setattr(ingest, "_build_exchange_ws", _build)
    await ingest._ws_loop()

    assert len(builds) == 2


async def test_ws_loop_stops_on_a_configuration_error(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True

    def _build():
        raise mi.IngestConfigurationError("no such exchange")

    monkeypatch.setattr(ingest, "_build_exchange_ws", _build)
    await ingest._ws_loop()

    assert ingest._running is False  # not retried, and the loop is marked stopped


# ── REST fallback loop ────────────────────────────────────────────────────────


class _Resp:
    def __init__(self, status: int, payload: dict | None = None) -> None:
        self.status = status
        self._payload = payload or {}

    async def json(self):
        return self._payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


def _fake_aiohttp(monkeypatch, responses: list, ingest: mi.MarketIngest):
    """`responses` are returned in order; an Exception instance is raised instead."""
    calls: list[dict] = []

    class _Session:
        def __init__(self, headers=None) -> None:
            self.headers = headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        def get(self, url, params=None, timeout=None):
            calls.append({"url": url, "params": params, "headers": self.headers})
            item = responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

    fake = types.ModuleType("aiohttp")
    fake.__dict__["ClientSession"] = _Session
    fake.__dict__["ClientTimeout"] = lambda total: total
    monkeypatch.setitem(sys.modules, "aiohttp", fake)
    return calls


async def test_rest_loop_polls_and_emits_the_quoted_price(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True
    payload = {"prices": [{"bids": [{"price": "2000.0"}], "asks": [{"price": "2000.4"}]}]}
    calls = _fake_aiohttp(monkeypatch, [_Resp(200, payload)], ingest)

    async def _stop_after_first(_):
        ingest._running = False

    monkeypatch.setattr(mi.asyncio, "sleep", _stop_after_first)
    await ingest._rest_loop()

    assert calls[0]["params"] == {"instruments": "XAU_USD"}
    assert calls[0]["headers"] == {"Authorization": f"Bearer {ingest._api_key}"}
    assert "practice-api.oanda.com" in calls[0]["url"]
    assert _isolated.ticks[0]["bid"] == 2000.0


async def test_rest_loop_uses_the_live_host_when_not_practice(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True
    ingest._practice = False
    calls = _fake_aiohttp(monkeypatch, [_Resp(200, {"prices": []})], ingest)

    async def _stop(_):
        ingest._running = False

    monkeypatch.setattr(mi.asyncio, "sleep", _stop)
    await ingest._rest_loop()

    assert "https://trade-api.oanda.com" in calls[0]["url"]
    assert _isolated.ticks == []  # an empty price list emits nothing


async def test_rest_loop_logs_a_non_200_and_keeps_polling(_isolated, monkeypatch, caplog):
    ingest = _ingest()
    ingest._running = True
    _fake_aiohttp(monkeypatch, [_Resp(503), _Resp(500)], ingest)
    caplog.set_level("WARNING", logger=mi.logger.name)

    polls = {"n": 0}

    async def _stop_after_two(_):
        polls["n"] += 1
        if polls["n"] >= 2:
            ingest._running = False

    monkeypatch.setattr(mi.asyncio, "sleep", _stop_after_two)
    await ingest._rest_loop()

    messages = [r.getMessage() for r in caplog.records]
    assert "REST poll HTTP 503" in messages
    assert "REST poll HTTP 500" in messages


async def test_rest_loop_survives_a_network_exception(_isolated, monkeypatch, caplog):
    ingest = _ingest()
    ingest._running = True
    _fake_aiohttp(monkeypatch, [OSError("network down")], ingest)
    caplog.set_level("ERROR", logger=mi.logger.name)

    async def _stop(_):
        ingest._running = False

    monkeypatch.setattr(mi.asyncio, "sleep", _stop)
    await ingest._rest_loop()

    assert any("REST poll error: network down" in r.getMessage() for r in caplog.records)


# ── lifecycle ─────────────────────────────────────────────────────────────────


async def test_start_refuses_a_second_instance_in_the_same_process(_isolated, monkeypatch):
    monkeypatch.setattr(mi, "_INGEST_RUNNING", True)
    with pytest.raises(RuntimeError, match="already running"):
        await _ingest().start()
    assert _isolated.connected == 0


async def test_start_runs_the_rest_fallback_and_clears_the_running_flag(_isolated, monkeypatch):
    monkeypatch.setattr(mi, "CCXT_PRO_AVAILABLE", False)
    ran = {"rest": 0}

    async def _rest(self):
        ran["rest"] += 1

    monkeypatch.setattr(mi.MarketIngest, "_rest_loop", _rest)
    await _ingest().start()

    assert ran["rest"] == 1
    assert _isolated.connected == 1
    assert mi._INGEST_RUNNING is False  # released in the finally block


async def test_start_runs_the_websocket_loop_when_ccxt_pro_is_available(_isolated, monkeypatch):
    monkeypatch.setattr(mi, "CCXT_PRO_AVAILABLE", True)
    ran = {"ws": 0}

    async def _ws(self):
        ran["ws"] += 1

    monkeypatch.setattr(mi.MarketIngest, "_ws_loop", _ws)
    await _ingest().start()

    assert ran["ws"] == 1


async def test_start_releases_the_flag_even_when_the_loop_raises(_isolated, monkeypatch):
    monkeypatch.setattr(mi, "CCXT_PRO_AVAILABLE", True)

    async def _boom(self):
        raise RuntimeError("loop failed")

    monkeypatch.setattr(mi.MarketIngest, "_ws_loop", _boom)
    with pytest.raises(RuntimeError, match="loop failed"):
        await _ingest().start()

    assert mi._INGEST_RUNNING is False


async def test_stop_marks_the_feed_stopped_and_closes_the_exchange(_isolated):
    ingest = _ingest()
    ingest._running = True
    ingest._exchange = _Exchange([])
    await ingest.stop()

    assert ingest._running is False
    assert ingest._exchange.closed is True


async def test_stop_without_an_exchange_is_a_no_op(_isolated):
    ingest = _ingest()
    ingest._running = True
    await ingest.stop()
    assert ingest._running is False


async def test_staleness_loop_checks_until_stopped(_isolated, monkeypatch):
    ingest = _ingest()
    ingest._running = True
    ingest._staleness._last_tick_ts -= 60.0
    polls = {"n": 0}

    async def _stop_after_one(_):
        polls["n"] += 1
        ingest._running = False

    monkeypatch.setattr(mi.asyncio, "sleep", _stop_after_one)
    await ingest._staleness_loop()

    assert len(_isolated.breaches) == 1
    assert polls["n"] == 1


# ── exchange factory ──────────────────────────────────────────────────────────


def test_build_exchange_uses_the_practice_urls(monkeypatch):
    seen: dict = {}

    class _Ex:
        def __init__(self, config) -> None:
            seen["config"] = config

    monkeypatch.setattr(mi, "ccxtpro", types.SimpleNamespace(oanda=_Ex), raising=False)
    monkeypatch.setattr(mi, "EXCHANGE_ID", "oanda")
    ingest = _ingest()
    ingest._practice = True
    ingest._build_exchange_ws()

    assert seen["config"]["urls"]["api"]["ws"] == "wss://stream-fxpractice.oanda.com"


def test_build_exchange_has_no_urls_override_for_a_live_account(monkeypatch):
    seen: dict = {}

    class _Ex:
        def __init__(self, config) -> None:
            seen["config"] = config

    monkeypatch.setattr(mi, "ccxtpro", types.SimpleNamespace(oanda=_Ex), raising=False)
    monkeypatch.setattr(mi, "EXCHANGE_ID", "oanda")
    ingest = _ingest()
    ingest._practice = False
    ingest._build_exchange_ws()

    assert "urls" not in seen["config"]


def test_build_exchange_refuses_an_unknown_exchange(monkeypatch):
    monkeypatch.setattr(mi, "ccxtpro", types.SimpleNamespace(), raising=False)
    monkeypatch.setattr(mi, "EXCHANGE_ID", "nowhere")
    with pytest.raises(mi.IngestConfigurationError, match="nowhere"):
        _ingest()._build_exchange_ws()
