# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regression tests for FIX outcomes that may have reached the venue."""

from __future__ import annotations

import asyncio

import pytest

from execution.order_gate import AlwaysAllowGate

pytestmark = pytest.mark.unit


def _make_fix_report_timeout_fast(monkeypatch):
    """Keep the real FIXAdapter wait path but shorten its report deadline."""
    import execution.fix_adapter as fix_adapter_module

    original_wait_for = asyncio.wait_for

    async def _fast_wait_for(awaitable, timeout):
        return await original_wait_for(awaitable, timeout=0.01)

    monkeypatch.setattr(fix_adapter_module.asyncio, "wait_for", _fast_wait_for)


@pytest.mark.asyncio
async def test_fix_report_timeout_after_send_is_typed_as_unknown(monkeypatch):
    """The adapter must distinguish a sent order with a lost report from no send."""
    import execution.fix_adapter as fix_adapter_module
    from execution.fix_adapter import FIXAdapter, FIXOrder, FIXOrdType, FIXSide

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    _make_fix_report_timeout_fast(monkeypatch)

    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    sent_ids = []

    def _record_wire_send(order):
        sent_ids.append(order.cl_ord_id)
        # No ExecutionReport: model an accepted order whose acknowledgement was lost.

    monkeypatch.setattr(adapter, "_send_quickfix", _record_wire_send)
    order = FIXOrder(
        symbol="XAUUSD",
        side=FIXSide.BUY,
        quantity=2.0,
        ord_type=FIXOrdType.MARKET,
        cl_ord_id="client-order-77",
    )

    with pytest.raises(RuntimeError) as caught:
        await adapter.send_order(order)

    assert sent_ids == ["client-order-77"], "the failure injection did not reach the wire-send boundary"
    assert type(caught.value).__name__ == "FIXOrderOutcomeUnknown"
    assert getattr(caught.value, "cl_ord_id", None) == "client-order-77"
    assert "client-order-77" not in adapter._pending, "timed-out pending state was not cleaned up"


@pytest.mark.asyncio
async def test_ambiguous_fix_outcome_never_submits_rest_and_latches_replacements(monkeypatch):
    """A possible FIX acceptance must not cause REST duplication or another entry."""
    import execution.fix_adapter as fix_adapter_module
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)
    _make_fix_report_timeout_fast(monkeypatch)

    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    router._adapter = adapter
    router._fix_available = True

    sent_ids = []
    rest_calls = []
    breach_events = []

    def _record_wire_send(order):
        sent_ids.append(order.cl_ord_id)
        # Deliberately withhold the ExecutionReport after the FIX send.

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _publish_breach(event):
        breach_events.append(event)

    async def _no_fill(_fill):
        raise AssertionError("an unknown broker outcome must not be reported as a fill")

    monkeypatch.setattr(adapter, "_send_quickfix", _record_wire_send)
    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _no_fill)
    monkeypatch.setattr(fix_router_module.bus, "publish_breach", _publish_breach)

    request = {
        "client_order_id": "client-order-77",
        "symbol": "XAU/USD",
        "direction": "BUY",
        "units": 2.0,
    }
    await router._route(request)
    await router._route(request)

    assert sent_ids == ["client-order-77"], "the caller's client order ID was not used or a replacement was sent"
    assert rest_calls == [], "a possibly accepted FIX order was duplicated via OANDA REST"
    assert router._halted, "the router accepted replacement orders while a FIX outcome was unresolved"
    assert router.metrics()["fix_outcome_unknown_count"] == 1
    assert router.metrics()["unknown_fix_order_ids"] == ["client-order-77"]
    assert len(breach_events) == 1
    assert breach_events[0]["reason"] == "fix_order_outcome_unknown"
    assert breach_events[0]["client_order_id"] == "client-order-77"


@pytest.mark.asyncio
async def test_known_fix_session_absence_keeps_safe_rest_fallback(monkeypatch):
    """An adapter that provably never sent may retain the existing fallback."""
    import execution.fix_adapter as fix_adapter_module
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)

    router = FIXRouter(gate=AlwaysAllowGate())
    router._adapter = FIXAdapter()  # No FIX session: the sender must not reach the wire.
    router._fix_available = True
    rest_calls = []

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _no_fill(_fill):
        return None

    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _no_fill)

    await router._route({"client_order_id": "known-not-sent", "symbol": "XAU/USD", "direction": "BUY", "units": 2.0})

    assert rest_calls == [("XAU/USD", "BUY", 2.0)]
    assert not router._halted


@pytest.mark.asyncio
async def test_explicit_zero_fill_rejection_keeps_rest_fallback(monkeypatch):
    """A parsed venue rejection with zero fills proves fallback cannot duplicate it."""
    import execution.fix_adapter as fix_adapter_module
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter, FIXExecType, FIXFillReport
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)

    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    router._adapter = adapter
    router._fix_available = True
    rest_calls = []

    def _reject_zero_fill(order):
        adapter._dispatch_exec_report(
            FIXFillReport(
                order.cl_ord_id,
                "",
                FIXExecType.REJECTED,
                order.symbol,
                order.side,
                0.0,
                0.0,
                0.0,
                0.0,
                text="confirmed reject",
                raw=object(),
            )
        )

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _no_fill(_fill):
        return None

    monkeypatch.setattr(adapter, "_send_quickfix", _reject_zero_fill)
    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(router, "_on_fill", _no_fill)

    await router._route({"client_order_id": "confirmed-reject", "symbol": "XAU/USD", "direction": "BUY", "units": 2.0})

    assert rest_calls == [("XAU/USD", "BUY", 2.0)]
    assert not router._halted
    assert router.metrics()["fix_outcome_unknown_count"] == 0


@pytest.mark.parametrize("cum_qty", [1.0, -1.0, float("nan"), float("inf")])
@pytest.mark.asyncio
async def test_rejection_with_nonzero_or_invalid_cumulative_fill_latches_without_rest(monkeypatch, cum_qty):
    """Anything except an explicit zero-fill rejection must not start a second venue order."""
    import execution.fix_adapter as fix_adapter_module
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter, FIXExecType, FIXFillReport
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_adapter_module, "_FIX_BACKEND", "quickfix")
    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)

    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    adapter._session_id = "test-session"
    router._adapter = adapter
    router._fix_available = True
    rest_calls = []
    breach_events = []

    def _reject_with_possible_fill(order):
        adapter._dispatch_exec_report(
            FIXFillReport(
                order.cl_ord_id,
                "",
                FIXExecType.REJECTED,
                order.symbol,
                order.side,
                0.0,
                0.0,
                0.0,
                cum_qty,
                text="reject with nonzero/invalid cumulative quantity",
                raw=object(),
            )
        )

    async def _rest_send(symbol, direction, units):
        rest_calls.append((symbol, direction, units))
        return {"type": "fill_confirmation", "source": "oanda_rest_fallback"}

    async def _publish_breach(event):
        breach_events.append(event)

    monkeypatch.setattr(adapter, "_send_quickfix", _reject_with_possible_fill)
    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(fix_router_module.bus, "publish_breach", _publish_breach)

    await router._route({"client_order_id": "reject-with-fill", "symbol": "XAU/USD", "direction": "BUY", "units": 2.0})

    assert rest_calls == []
    assert router._halted
    assert router.metrics()["fix_outcome_unknown_count"] == 1
    assert breach_events[0]["client_order_id"] == "reject-with-fill"


@pytest.mark.asyncio
async def test_failed_unknown_outcome_alert_does_not_enable_fallback(monkeypatch):
    """Local safety state is latched before best-effort breach publication."""
    import execution.fix_router as fix_router_module
    from execution.fix_adapter import FIXAdapter, FIXOrderOutcomeUnknown
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)
    router = FIXRouter(gate=AlwaysAllowGate())
    adapter = FIXAdapter()
    router._adapter = adapter
    router._fix_available = True
    rest_calls = []

    async def _unknown_send(order):
        raise FIXOrderOutcomeUnknown(order.cl_ord_id, "injected uncertain result")

    async def _rest_send(*_args):
        rest_calls.append(True)
        raise AssertionError("REST must not be called after an unknown FIX outcome")

    async def _alert_fails(_event):
        raise ConnectionError("event bus unavailable")

    adapter.send_order = _unknown_send
    # With a real backend the router follows the order through open_order_stream;
    # inject the same uncertain result there.
    adapter.open_order_stream = _unknown_send
    monkeypatch.setattr(router._fallback, "send", _rest_send)
    monkeypatch.setattr(fix_router_module.bus, "publish_breach", _alert_fails)

    await router._route(
        {"client_order_id": "unknown-alert-failure", "symbol": "XAU/USD", "direction": "BUY", "units": 1.0}
    )

    assert rest_calls == []
    assert router._halted
    assert router.metrics()["unknown_fix_order_ids"] == ["unknown-alert-failure"]


class _FakeFallbackResponse:
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def json(self):
        return self.payload


class _FakeFallbackSession:
    def __init__(self, response):
        self.response = response
        self.posts = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def post(self, url, *, json, headers, timeout):
        self.posts.append((url, json, headers, timeout))
        return self.response


@pytest.mark.asyncio
async def test_oanda_fallback_normalizes_sell_units_and_fill_without_network(monkeypatch):
    """Exercise the REST fallback contract through a fake HTTP session only."""
    import aiohttp
    from execution.fix_router import _OandaFallback

    monkeypatch.setenv("OANDA_API_KEY", "test-token-not-a-secret")
    monkeypatch.setenv("OANDA_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("OANDA_PRACTICE", "true")
    response = _FakeFallbackResponse(
        201,
        {"orderFillTransaction": {"price": "2001.25", "orderID": "order-9"}},
    )
    session = _FakeFallbackSession(response)
    monkeypatch.setattr(aiohttp, "ClientSession", lambda: session)

    fill = await _OandaFallback().send("XAU/USD", "SELL", 2.6)

    assert session.posts[0][0] == "https://practice-api.oanda.com/v3/accounts/test-account/orders"
    assert session.posts[0][1]["order"]["instrument"] == "XAU_USD"
    assert session.posts[0][1]["order"]["units"] == "-3"
    assert fill["source"] == "oanda_rest_fallback"
    assert fill["price"] == pytest.approx(2001.25)
    assert fill["order_id"] == "order-9"


@pytest.mark.asyncio
async def test_oanda_fallback_rejects_zero_rounded_units_before_http(monkeypatch):
    import aiohttp
    from execution.fix_router import _OandaFallback

    monkeypatch.setattr(aiohttp, "ClientSession", lambda: pytest.fail("HTTP must not start for zero units"))
    with pytest.raises(ValueError, match="rounds to 0 units"):
        await _OandaFallback().send("XAU/USD", "BUY", 0.4)


@pytest.mark.asyncio
async def test_oanda_fallback_surfaces_non_success_http_status(monkeypatch):
    import aiohttp
    from execution.fix_router import _OandaFallback

    monkeypatch.setenv("OANDA_API_KEY", "test-token-not-a-secret")
    monkeypatch.setenv("OANDA_ACCOUNT_ID", "test-account")
    session = _FakeFallbackSession(_FakeFallbackResponse(503, {"error": "unavailable"}))
    monkeypatch.setattr(aiohttp, "ClientSession", lambda: session)

    with pytest.raises(RuntimeError, match="HTTP 503"):
        await _OandaFallback().send("XAU/USD", "BUY", 2.0)


def test_paper_broker_runtime_error_retries_local_initialization(monkeypatch):
    import sys
    import types
    from execution.fix_router import FIXRouter

    calls = []

    class FakeBroker:
        def __init__(self, config):
            calls.append(config)
            if len(calls) == 1:
                raise RuntimeError("deferred local initialization")
            self.initial_balance = config["initial_balance"]
            self.connected = False

    fake_module = types.ModuleType("brokers.paper_trading")
    fake_module.PaperTradingBroker = FakeBroker
    monkeypatch.setitem(sys.modules, "brokers.paper_trading", fake_module)

    broker = FIXRouter.__new__(FIXRouter)._init_paper_broker()

    assert broker is not None
    assert broker.connected is True
    assert len(calls) == 2


def test_paper_broker_initialization_error_refuses_without_live_fallback(monkeypatch):
    import sys
    import types
    from execution.fix_router import FIXRouter

    class FakeBroker:
        def __init__(self, config):
            raise ValueError("bad local paper config")

    fake_module = types.ModuleType("brokers.paper_trading")
    fake_module.PaperTradingBroker = FakeBroker
    monkeypatch.setitem(sys.modules, "brokers.paper_trading", fake_module)

    assert FIXRouter.__new__(FIXRouter)._init_paper_broker() is None


def test_fix_initialization_succeeds_with_local_fake(monkeypatch):
    import execution.fix_router as fix_router_module
    from execution.fix_router import FIXRouter

    class FakeAdapter:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.started = False

        def start(self):
            self.started = True

    monkeypatch.setattr(fix_router_module, "FIXAdapter", FakeAdapter)
    router = FIXRouter.__new__(FIXRouter)

    assert router._init_fix() is True
    assert router._adapter.started is True


def test_fix_initialization_failure_selects_fallback(monkeypatch):
    import execution.fix_router as fix_router_module
    from execution.fix_router import FIXRouter

    class FailingAdapter:
        def __init__(self, **_kwargs):
            pass

        def start(self):
            raise OSError("local test transport unavailable")

    monkeypatch.setattr(fix_router_module, "FIXAdapter", FailingAdapter)
    router = FIXRouter.__new__(FIXRouter)

    assert router._init_fix() is False


@pytest.mark.asyncio
async def test_live_start_uses_fix_policy_and_finishes_listener_task(monkeypatch):
    import execution.fix_router as fix_router_module
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)
    router = FIXRouter(gate=AlwaysAllowGate())
    monkeypatch.setattr(router, "_init_fix", lambda: True)

    async def _done_listener():
        return None

    async def _yielding_consumer():
        await asyncio.sleep(0)

    monkeypatch.setattr(router, "_breach_listener", _done_listener)
    monkeypatch.setattr(router, "_order_consumer", _yielding_consumer)

    await router.start()

    assert router._running is True
    assert router._fix_available is True
    await router.stop()


@pytest.mark.asyncio
async def test_order_consumer_skips_other_events_and_logs_route_errors(monkeypatch):
    import execution.fix_router as fix_router_module
    from core.event_bus import CH_ORDER
    from execution.fix_router import FIXRouter

    router = FIXRouter.__new__(FIXRouter)
    router._running = True
    received = []

    async def _subscribe(channel):
        assert channel == CH_ORDER
        yield {"type": "not-an-order"}
        yield {"type": "order_request", "id": 1}
        yield {"type": "order_request", "id": 2}
        router._running = False

    async def _route(message):
        received.append(message)
        raise RuntimeError("isolated route error")

    monkeypatch.setattr(fix_router_module.bus, "subscribe", _subscribe)
    monkeypatch.setattr(router, "_route", _route)

    await router._order_consumer()

    assert [message["id"] for message in received] == [1, 2]


@pytest.mark.asyncio
async def test_breach_listener_halts_on_unknown_fix_outcome(monkeypatch):
    import execution.fix_router as fix_router_module
    from core.event_bus import CH_BREACH
    from execution.fix_router import FIXRouter

    router = FIXRouter.__new__(FIXRouter)
    router._running = True

    async def _subscribe(channel):
        assert channel == CH_BREACH
        yield {"reason": "fix_order_outcome_unknown"}
        router._running = False

    monkeypatch.setattr(fix_router_module.bus, "subscribe", _subscribe)
    await router._breach_listener()

    assert router._halted is True


@pytest.mark.asyncio
async def test_fallback_failure_publishes_breach_and_increments_rejects(monkeypatch):
    import execution.fix_router as fix_router_module
    from execution.fix_router import FIXRouter

    monkeypatch.setattr(fix_router_module, "_PAPER_MODE", False)
    router = FIXRouter(gate=AlwaysAllowGate())
    router._fix_available = False
    published = []

    async def _rest_fails(*_args):
        raise RuntimeError("injected REST refusal")

    async def _publish(event):
        published.append(event)

    monkeypatch.setattr(router._fallback, "send", _rest_fails)
    monkeypatch.setattr(fix_router_module.bus, "publish_breach", _publish)

    await router._route({"symbol": "XAU/USD", "direction": "BUY", "units": 1.0})

    assert router._reject_count == 1
    assert published[0]["reason"] == "order_route_failure"


def test_fill_logger_counts_rejections_and_logs_successful_reports():
    from execution.fix_adapter import FIXExecType, FIXFillReport, FIXSide
    from execution.fix_router import FIXRouter

    router = FIXRouter.__new__(FIXRouter)
    router._reject_count = 0
    rejected = FIXFillReport(
        cl_ord_id="reject-1",
        order_id="",
        exec_type=FIXExecType.REJECTED,
        symbol="XAUUSD",
        side=FIXSide.BUY,
        filled_qty=0.0,
        avg_px=0.0,
        leaves_qty=0.0,
        cum_qty=0.0,
        text="denied",
    )
    filled = FIXFillReport(
        cl_ord_id="fill-1",
        order_id="venue-1",
        exec_type=FIXExecType.FILL,
        symbol="XAUUSD",
        side=FIXSide.BUY,
        filled_qty=1.0,
        avg_px=2000.5,
        leaves_qty=0.0,
        cum_qty=1.0,
    )

    router._log_fill(rejected, 2.0, {"mid": 2000.0})
    router._log_fill(filled, 2.0, {"mid": 2000.0})

    assert router._reject_count == 1
