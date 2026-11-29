"""MT5 orders: no guessed side or size, real fill evidence, no blind resend (UNIT-002/004, MT5-001/002/004).

* `_sync_place_order` read `action` (default "buy") and `volume` (default 0.01); SmartRouter
  sends `direction`/`quantity`, so a short 5 became a BUY 0.01.
* A market fill was reported at the requested size with the requested (None) price.
* `MT5Bridge.send_order` was wrapped in `_retry`, and a None / non-DONE `order_send` raised
  RuntimeError, which `_retry` catches: an order whose outcome was unknown was sent again.
* The engine registered fallback brokers with `if _candidate.connect():` -- for the async
  MT5Broker that is a coroutine, always truthy, never awaited.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import brokers.mt5_broker as mb
from brokers.base import OrderSide, OrderStatus, OrderType

DONE = 10009
DONE_PARTIAL = 10010
REJECT = 10006


class FakeMT5:
    TRADE_RETCODE_DONE = DONE
    TRADE_RETCODE_DONE_PARTIAL = DONE_PARTIAL
    ORDER_TIME_GTC = 0
    ORDER_FILLING_IOC = 1

    def __init__(self, result=None, vmin=0.01, vmax=50.0, step=0.01):
        self.sent: list[dict] = []
        self._result = result
        self._info = SimpleNamespace(volume_min=vmin, volume_max=vmax, volume_step=step, visible=True)

    def symbol_info_tick(self, symbol):
        return SimpleNamespace(ask=2001.0, bid=2000.0)

    def symbol_info(self, symbol):
        return self._info

    def order_send(self, request):
        self.sent.append(request)
        return self._result(request) if callable(self._result) else self._result

    def last_error(self):
        return (-1, "fake")


def _done(request, volume=None, price=1999.5, retcode=DONE):
    return SimpleNamespace(
        retcode=retcode,
        order=4242,
        volume=request["volume"] if volume is None else volume,
        price=price,
        comment="ok",
    )


@pytest.fixture
def broker(monkeypatch):
    def make(result=_done, **kw):
        fake = FakeMT5(result=result, **kw)
        monkeypatch.setattr(mb, "_mt5", fake)
        monkeypatch.setattr(mb, "_MT5_AVAILABLE", True, raising=False)
        b = mb.MT5Broker({"login": 1, "password": "x", "server": "s"})
        return b, fake

    return make


# ── UNIT-002: the router's canonical fields ─────────────────────────────────


def test_router_short_is_sent_as_a_sell_of_the_requested_size(broker):
    b, fake = broker()
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "short", "quantity": 5})
    assert len(fake.sent) == 1
    assert fake.sent[0]["type"] == mb.ORDER_TYPE_SELL
    assert fake.sent[0]["volume"] == 5.0
    assert out["status"] == "filled"


@pytest.mark.parametrize(
    "params",
    [
        {"symbol": "XAUUSD", "quantity": 1},  # no side
        {"symbol": "XAUUSD", "direction": "sideways", "quantity": 1},  # bad side
        {"symbol": "XAUUSD", "direction": "long"},  # no size
        {"symbol": "XAUUSD", "direction": "long", "quantity": 0},
        {"symbol": "XAUUSD", "direction": "long", "quantity": -1},
        {"symbol": "XAUUSD", "direction": "long", "quantity": float("nan")},
        {"symbol": "XAUUSD", "direction": "long", "quantity": True},
        {"symbol": "XAUUSD", "direction": "long", "action": "sell", "quantity": 1},  # conflict
        {"symbol": "XAUUSD", "direction": "long", "volume": 1, "quantity": 2},  # conflict
    ],
)
def test_missing_or_invalid_side_or_size_is_refused_and_nothing_is_sent(broker, params):
    b, fake = broker()
    out = b._sync_place_order(params)
    assert fake.sent == []
    assert out["success"] is False
    assert out["status"] == "rejected"


# ── UNIT-004: venue volume limits ───────────────────────────────────────────


@pytest.mark.parametrize("qty", [0.005, 51.0, 0.015])
def test_volume_outside_symbol_limits_or_off_step_is_refused_not_rounded(broker, qty):
    b, fake = broker(vmin=0.01, vmax=50.0, step=0.01)
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": qty})
    assert fake.sent == []
    assert out["status"] == "rejected"


def test_volume_on_step_is_sent_unchanged(broker):
    b, fake = broker(vmin=0.1, vmax=50.0, step=0.1)
    b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": 0.3})
    assert fake.sent[0]["volume"] == pytest.approx(0.3)


# ── MT5-001: fill evidence ──────────────────────────────────────────────────


def test_market_fill_reports_the_venue_volume_and_price(broker):
    b, _ = broker(result=lambda r: _done(r, volume=0.7, price=1999.25, retcode=DONE_PARTIAL))
    order = asyncio.run(_connected_place(b, OrderSide.BUY, 1.0))
    assert order.filled_quantity == pytest.approx(0.7)
    assert order.average_price == pytest.approx(1999.25)
    assert order.status == OrderStatus.PARTIAL


def test_a_done_without_volume_or_price_is_not_a_fill(broker):
    b, _ = broker(result=lambda r: SimpleNamespace(retcode=DONE, order=7, volume=0.0, price=0.0, comment=""))
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": 1})
    assert out["status"] == "unknown"
    order = asyncio.run(_connected_place(b, OrderSide.BUY, 1.0))
    assert order.status != OrderStatus.FILLED
    assert order.filled_quantity == 0.0


def test_order_send_none_is_outcome_unknown_not_rejected(broker):
    b, _ = broker(result=None)
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": 1})
    assert out["status"] == "unknown"


def test_raw_fill_carries_the_router_fill_contract(broker):
    b, _ = broker(result=lambda r: _done(r, price=2000.5))
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": 2})
    assert out["status"] == "filled"
    assert out["order_id"] == "4242"
    assert out["quantity"] == 2.0
    assert out["fill_price"] == 2000.5


async def _connected_place(b, side, qty):
    b._assert_connected = lambda *_a, **_k: True  # type: ignore[method-assign]
    return await b.place_order("XAUUSD", side, OrderType.MARKET, qty)


# ── MT5-002/004: the bridge never resends an ambiguous submission ───────────


def _bridge(monkeypatch, result):
    import brokers.mt5_bridge as br

    calls = []

    def order_send(req):
        calls.append(req)
        return result(req) if callable(result) else result

    fake = SimpleNamespace(
        symbol_info=lambda s: SimpleNamespace(visible=True),
        symbol_select=lambda s, v: True,
        symbol_info_tick=lambda s: SimpleNamespace(ask=2001.0, bid=2000.0),
        order_send=order_send,
        TRADE_ACTION_DEAL=1,
        TRADE_ACTION_PENDING=5,
        ORDER_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        ORDER_TYPE_BUY_LIMIT=2,
        ORDER_TYPE_SELL_LIMIT=3,
        ORDER_TYPE_BUY_STOP=4,
        ORDER_TYPE_SELL_STOP=5,
        ORDER_TIME_GTC=0,
        ORDER_FILLING_IOC=1,
        TRADE_RETCODE_DONE=DONE,
        TRADE_RETCODE_DONE_PARTIAL=DONE_PARTIAL,
    )
    monkeypatch.setattr(br, "mt5", fake, raising=False)
    bridge = br.MT5Bridge.__new__(br.MT5Bridge)
    bridge._connected = True
    bridge._enforcer = None
    bridge._force_signal_mode = False
    order = br.MT5Order(symbol="XAUUSD", side=br.OrderSide.BUY, volume=1.0, stop_loss=1990.0)
    return br, bridge, order, calls


@pytest.mark.parametrize("retcode", [None, 10012, 10031])  # no result, timeout, no connection
def test_bridge_sends_once_and_reports_unknown_on_an_ambiguous_answer(monkeypatch, retcode):
    result = None if retcode is None else SimpleNamespace(retcode=retcode, order=0, volume=0.0, price=0.0, comment="x")
    br, bridge, order, calls = _bridge(monkeypatch, result)
    fill = bridge.send_order(order)
    assert len(calls) == 1
    assert fill.status == br.FillStatus.UNKNOWN


def test_bridge_partial_fill_reports_partial_with_the_venue_volume(monkeypatch):
    br, bridge, order, calls = _bridge(
        monkeypatch, SimpleNamespace(retcode=DONE_PARTIAL, order=9, volume=0.4, price=2001.0, comment="p")
    )
    fill = bridge.send_order(order)
    assert len(calls) == 1
    assert fill.status == br.FillStatus.PARTIAL
    assert fill.filled_volume == pytest.approx(0.4)


def test_bridge_definite_rejection_is_sent_once(monkeypatch):
    br, bridge, order, calls = _bridge(
        monkeypatch, SimpleNamespace(retcode=REJECT, order=0, volume=0.0, price=0.0, comment="rej")
    )
    with pytest.raises(RuntimeError):
        bridge.send_order(order)
    assert len(calls) == 1


# ── engine: async connect is awaited and its answer obeyed ──────────────────


def test_engine_registration_awaits_async_connect():
    import inspect

    import hopefx_engine

    src = inspect.getsource(hopefx_engine.HopeFXEngine._execute_decision)
    assert "_candidate.connect()" not in src, (
        "fallback broker connect() must go through a helper that awaits a coroutine"
    )


def test_connect_candidate_helper_awaits_and_refuses_failure():
    import hopefx_engine

    class Async:
        def __init__(self, ok):
            self.ok, self.awaited = ok, False

        async def connect(self):
            self.awaited = True
            return self.ok

    class Raises:
        async def connect(self):
            raise ConnectionError("down")

    ok, bad = Async(True), Async(False)
    assert asyncio.run(hopefx_engine._connect_candidate(ok)) is True and ok.awaited
    assert asyncio.run(hopefx_engine._connect_candidate(bad)) is False
    assert asyncio.run(hopefx_engine._connect_candidate(Raises())) is False
    assert asyncio.run(hopefx_engine._connect_candidate(SimpleNamespace(connect=lambda: "yes"))) is False
    assert asyncio.run(hopefx_engine._connect_candidate(SimpleNamespace(connect=lambda: True))) is True


def test_an_accepted_limit_order_is_pending_not_filled(broker):
    b, _ = broker(result=lambda r: SimpleNamespace(retcode=DONE, order=55, volume=r["volume"], price=0.0, comment=""))
    out = b._sync_place_order(
        {"symbol": "XAUUSD", "direction": "long", "quantity": 1, "order_type": "limit", "price": 1990.0}
    )
    assert out["status"] == "pending"
    assert out["order_id"] == "55"


# ── leftovers: close_position resend, requote ───────────────────────────────


def _close_bridge(monkeypatch, order_send):
    import brokers.mt5_bridge as br

    state = {"vol": 1.0}

    def positions_get(symbol):
        return [SimpleNamespace(ticket=1, type=0, volume=state["vol"])] if state["vol"] > 1e-9 else []

    fake = SimpleNamespace(
        positions_get=positions_get,
        POSITION_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        ORDER_TYPE_BUY=0,
        symbol_info_tick=lambda s: SimpleNamespace(bid=2000.0, ask=2001.0),
        TRADE_ACTION_DEAL=1,
        ORDER_TIME_GTC=0,
        ORDER_FILLING_IOC=1,
        TRADE_RETCODE_DONE=DONE,
        order_send=lambda req: order_send(req, state),
    )
    monkeypatch.setattr(br, "mt5", fake, raising=False)
    bridge = br.MT5Bridge.__new__(br.MT5Bridge)
    bridge._connected = True
    bridge._force_signal_mode = False
    return br, bridge, state


def test_close_position_is_not_resent_after_an_ambiguous_failure(monkeypatch):
    """Reproduced: order_send executes the 0.5 close then raises; _retry sent it again
    and the whole 1.0 position was closed."""
    sends = []

    def order_send(req, state):
        sends.append(req)
        state["vol"] -= req["volume"]
        raise RuntimeError("terminal IPC reset after execution")

    br, bridge, state = _close_bridge(monkeypatch, order_send)
    results = bridge.close_position("XAUUSD", volume=0.5)
    assert len(sends) == 1
    assert state["vol"] == pytest.approx(0.5)
    assert [r.status for r in results] == [br.FillStatus.UNKNOWN]


@pytest.mark.parametrize("answer", [None, 10012])
def test_close_position_reports_an_unconfirmed_close_as_unknown(monkeypatch, answer):
    def order_send(req, state):
        return None if answer is None else SimpleNamespace(retcode=answer, order=0, volume=0.0, price=0.0, comment="x")

    br, bridge, _ = _close_bridge(monkeypatch, order_send)
    results = bridge.close_position("XAUUSD")
    assert [r.status for r in results] == [br.FillStatus.UNKNOWN]


def test_requote_is_outcome_unknown_in_the_broker(broker):
    b, _ = broker(result=lambda r: SimpleNamespace(retcode=10004, order=0, volume=0.0, price=0.0, comment="requote"))
    out = b._sync_place_order({"symbol": "XAUUSD", "direction": "long", "quantity": 1})
    assert out["status"] == "unknown"


def test_requote_is_outcome_unknown_in_the_bridge(monkeypatch):
    br, bridge, order, calls = _bridge(
        monkeypatch, SimpleNamespace(retcode=10004, order=0, volume=0.0, price=0.0, comment="requote")
    )
    fill = bridge.send_order(order)
    assert len(calls) == 1
    assert fill.status == br.FillStatus.UNKNOWN
