# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The AI department order handlers must report only what the broker told them.

`ai.departments.markets_execution.place_order` / `cancel_order` were kept by owner
decision (2026-11-23). They are importable plain functions, so they must not be
easier to misuse, or less honest, than `POST /api/trading/orders` and
`DELETE /api/trading/orders/{id}`:

* A timeout, or any failure after the broker was asked, is UNKNOWN — the same
  meaning as `api/trading.py::OrderOutcomeUnknown` — never "not placed".
* The broker's answer is read through `brokers/cancel_outcome.py::interpret_broker_ack`:
  placed / cancelled only on confirmation, a refusal is a refusal, and `None`,
  `{}` or an unrecognised status is unknown. A REJECTED order is not placed.
* The pre-trade gate sizes the order by a price proven fresh by the engine's own
  tick guard, and reads positions from the engine's position manager.
* A cancel honours the kill switch the way `cancel_order_for_user` does.
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

import ai.departments.markets_execution as ME
from brokers.base import Order, OrderSide, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ORDER = {"symbol": "XAUUSD", "side": "BUY", "quantity": 0.001}


# ── fixtures ─────────────────────────────────────────────────────────────────


class _Broker:
    """A broker whose answer each test chooses."""

    def __init__(self, place=None, cancel=None):
        self.place_answer = place
        self.cancel_answer = cancel
        self.orders: dict = {}
        self.place_calls: list = []
        self.cancel_calls: list = []

    def place_order(self, **kwargs):
        self.place_calls.append(kwargs)
        answer = self.place_answer
        if isinstance(answer, BaseException):
            raise answer
        return answer() if callable(answer) else answer

    def cancel_order(self, order_id):
        self.cancel_calls.append(order_id)
        answer = self.cancel_answer
        if isinstance(answer, BaseException):
            raise answer
        return answer() if callable(answer) else answer


class _Positions:
    def __init__(self):
        self.reads = 0

    def get_all_positions(self):
        self.reads += 1
        return {}


def _tick(price=2020.0, age_s=0.0, timestamp=True):
    tick = SimpleNamespace(bid=price - 0.1, ask=price + 0.1, mid=price, source="test")
    if timestamp:
        tick.timestamp = time.time() - age_s
    return tick


def _engine(broker, *, tick=None, positions=None, no_tick=False):
    ticks = {} if no_tick else {"XAUUSD": tick if tick is not None else _tick()}
    return SimpleNamespace(
        _broker=broker,
        _position_manager=positions if positions is not None else _Positions(),
        get_last_tick=lambda symbol: ticks.get(symbol),
    )


@pytest.fixture()
def kill_switch_off(monkeypatch):
    import kill_switch

    monkeypatch.setattr(kill_switch.kill_switch, "is_active", lambda: False)
    return kill_switch.kill_switch


@pytest.fixture()
def latches(monkeypatch):
    """Record exposure-unknown latches instead of setting the process risk manager's.

    The real latch would refuse every later order in the session, which is the
    point in production and a cross-test leak here.
    """
    from risk.manager import get_risk_manager

    seen: list[str] = []
    monkeypatch.setattr(get_risk_manager(), "mark_position_state_unknown", seen.append)
    return seen


@pytest.fixture()
def wire(monkeypatch, kill_switch_off, latches):
    """Install a fake engine (broker, fresh tick, position source)."""

    def _wire(broker, **engine_kwargs):
        engine = _engine(broker, **engine_kwargs)
        # Both names: `_resolve_engine` is the lookup the handlers use after the
        # risk-input fix; `_resolve_broker` is the one they used before it.
        monkeypatch.setattr(ME, "_resolve_engine", lambda: engine, raising=False)
        monkeypatch.setattr(ME, "_resolve_broker", lambda: broker)
        return engine

    return _wire


@pytest.fixture()
def gate_passes(monkeypatch):
    """Isolate the answer-reading tests from risk state: the gate approves."""
    import risk.pre_trade_gate as gate_module

    seen: list = []

    def _check(self, order):
        seen.append(SimpleNamespace(order=order, position_source=self._position_source))

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _check)
    return seen


def _assert_unknown(result):
    assert result.get("outcome") == "unknown", result
    assert result.get("order_placed") is not False, (
        "an unknown outcome was reported as 'not placed'; a caller that trusts it retries and may place a second order"
    )
    assert result.get("order_placed") is not True, result
    assert result.get("retry_safe") is False, result
    assert "do not retry" in result["reason"].lower(), result


# ── item 2: the broker's answer to place_order ──────────────────────────────


def test_a_rejected_dict_is_a_refusal_not_a_placement(wire, gate_passes):
    wire(_Broker(place={"status": "rejected", "id": "o-1"}))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert result.get("outcome") == "refused", result


def test_false_from_the_broker_is_a_refusal(wire, gate_passes):
    wire(_Broker(place=False))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert result.get("outcome") == "refused", result


@pytest.mark.parametrize("answer", [None, {}, {"status": "teleported", "id": "o-1"}, {"id": "o-1"}, True])
def test_an_unrecognised_answer_is_unknown(wire, gate_passes, answer):
    wire(_Broker(place=answer))
    _assert_unknown(ME.place_order(**ORDER))


def test_a_rejected_order_object_in_the_book_is_not_placed(wire, gate_passes):
    broker = _Broker()
    rejected = Order(
        id="o-rej",
        symbol="XAUUSD",
        side=OrderSide.BUY,
        type=OrderType.MARKET,
        quantity=0.001,
        status=OrderStatus.REJECTED,
    )
    broker.orders["o-rej"] = rejected
    broker.place_answer = rejected
    wire(broker)
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert result.get("outcome") == "refused", result


def test_a_filled_order_object_is_placed(wire, gate_passes):
    broker = _Broker()
    filled = Order(
        id="o-ok",
        symbol="XAUUSD",
        side=OrderSide.BUY,
        type=OrderType.MARKET,
        quantity=0.001,
        status=OrderStatus.FILLED,
    )
    broker.orders["o-ok"] = filled
    broker.place_answer = filled
    wire(broker)
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is True, result
    assert result["result"]["id"] == "o-ok"


def test_a_confirmed_dict_is_placed(wire, gate_passes):
    wire(_Broker(place={"status": "filled", "id": "o-2", "filled_quantity": 0.001}))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is True, result
    assert result.get("outcome") == "placed", result


def test_a_broker_exception_after_the_request_is_unknown(wire, gate_passes):
    """The route maps a non-HTTP broker failure to OrderOutcomeUnknown; so must this."""
    wire(_Broker(place=ConnectionResetError("connection reset by peer")))
    _assert_unknown(ME.place_order(**ORDER))


def test_an_unknown_outcome_latches_position_state_unknown(wire, gate_passes, latches):
    """The caller is told not to retry; the platform must also stop sizing against the old book."""
    wire(_Broker(place=None))
    _assert_unknown(ME.place_order(**ORDER))
    assert len(latches) == 1, latches
    assert "markets_execution" in latches[0]


def test_an_explicit_refusal_does_not_latch(wire, gate_passes, latches):
    """A venue 'no' means nothing moved; latching on it would refuse unrelated orders."""
    wire(_Broker(place={"status": "rejected", "id": "o-1"}))
    assert ME.place_order(**ORDER).get("order_placed") is False
    assert latches == []


# ── item 2: the broker's answer to cancel_order ─────────────────────────────


def test_a_cancel_the_broker_refused_is_not_reported_cancelled(wire):
    wire(_Broker(cancel=False))
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is False, result
    assert result.get("outcome") == "not_cancelled", result


def test_a_rejected_cancel_dict_is_not_reported_cancelled(wire):
    wire(_Broker(cancel={"status": "rejected"}))
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is False, result


@pytest.mark.parametrize("answer", [None, {}, {"status": "teleported"}])
def test_an_unrecognised_cancel_answer_is_unknown(wire, answer):
    wire(_Broker(cancel=answer))
    result = ME.cancel_order(order_id="o-1")
    assert result.get("outcome") == "unknown", result
    assert "order_cancelled" not in result, result
    assert "check" in result["reason"].lower(), result


def test_a_confirmed_cancel_is_reported_cancelled(wire):
    wire(_Broker(cancel=True))
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is True, result
    assert result.get("outcome") == "cancelled", result


# ── item 1: a timeout is UNKNOWN, never "not placed" ────────────────────────


@pytest.fixture()
def slow_broker():
    """A broker that answers 'filled' only after the shortened timeout has passed."""
    release = threading.Event()

    def _slow():
        release.wait(3.0)
        return {"status": "filled", "id": "o-slow", "filled_quantity": 0.001}

    broker = _Broker(place=_slow, cancel=lambda: (release.wait(3.0), True)[1])
    yield broker
    release.set()


def test_a_place_timeout_inside_a_running_loop_is_unknown(wire, gate_passes, slow_broker, monkeypatch):
    monkeypatch.setattr(ME, "BROKER_CALL_TIMEOUT_S", 0.2, raising=False)
    wire(slow_broker)

    async def drive():
        return ME.place_order(**ORDER)

    _assert_unknown(asyncio.run(drive()))


def test_a_place_timeout_without_a_loop_is_bounded_and_unknown(wire, gate_passes, slow_broker, monkeypatch):
    """The no-loop path used to call the broker inline with no bound at all."""
    monkeypatch.setattr(ME, "BROKER_CALL_TIMEOUT_S", 0.2, raising=False)
    wire(slow_broker)
    started = time.monotonic()
    result = ME.place_order(**ORDER)
    assert time.monotonic() - started < 2.5, "the broker call was not bounded by the timeout"
    _assert_unknown(result)


def test_a_cancel_timeout_is_unknown(wire, slow_broker, monkeypatch):
    monkeypatch.setattr(ME, "BROKER_CALL_TIMEOUT_S", 0.2, raising=False)
    wire(slow_broker)
    result = ME.cancel_order(order_id="o-1")
    assert result.get("outcome") == "unknown", result
    assert "order_cancelled" not in result, result


def test_a_broker_error_on_the_worker_thread_is_not_reported_as_a_timeout(wire, gate_passes, monkeypatch):
    """The thread path used to lose the exception and say 'exceeded 30s'."""
    wire(_Broker(place=RuntimeError("venue said no-route")))

    async def drive():
        return ME.place_order(**ORDER)

    result = asyncio.run(drive())
    _assert_unknown(result)
    assert "no-route" in result["reason"], result


# ── the execution-side forwarders the handlers use (ai may not import brokers) ──


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"status": "filled"}, "confirmed"),
        ({"success": True}, "confirmed"),
        ({"status": "rejected"}, "refused"),
        (False, "refused"),
        (None, "unknown"),
        ({}, "unknown"),
        ({"status": "teleported"}, "unknown"),
    ],
)
def test_ack_outcome_forwards_the_single_reader(raw, expected):
    from execution.broker_answers import ack_outcome

    assert ack_outcome(raw, ME.PLACE_CONFIRMED, ME.PLACE_REFUSED) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(True, "confirmed"), ({"status": "cancelled"}, "confirmed"), (False, "refused"), (None, "unknown")],
)
def test_cancel_ack_outcome_forwards_the_single_reader(raw, expected):
    from execution.broker_answers import cancel_ack_outcome

    assert cancel_ack_outcome(raw) == expected


def test_only_a_stale_price_refusal_proves_nothing_was_sent():
    from brokers.paper_trading import StalePriceError
    from execution.broker_answers import is_designed_order_refusal

    assert is_designed_order_refusal(StalePriceError("no fresh price")) is True
    assert is_designed_order_refusal(RuntimeError("connection reset")) is False


def test_a_stale_price_refusal_is_reported_not_placed(wire, gate_passes, latches):
    from brokers.paper_trading import StalePriceError

    wire(_Broker(place=StalePriceError("no fresh price for XAUUSD")))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert result.get("outcome") == "refused", result
    assert latches == []


# ── item 4: cancel honours the kill switch like DELETE /orders/{id} ─────────


def test_cancel_is_refused_while_the_kill_switch_is_active(wire, monkeypatch):
    import kill_switch

    broker = _Broker(cancel=True)
    wire(broker)
    monkeypatch.setattr(kill_switch.kill_switch, "is_active", lambda: True)
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is False, result
    assert "kill switch" in result["reason"].lower(), result
    assert broker.cancel_calls == [], "the broker was asked to cancel while the kill switch was active"


def test_cancel_is_refused_when_the_kill_switch_cannot_be_read(wire, monkeypatch):
    import kill_switch

    def _broken():
        raise RuntimeError("state file unreadable")

    broker = _Broker(cancel=True)
    wire(broker)
    monkeypatch.setattr(kill_switch.kill_switch, "is_active", _broken)
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is False, result
    assert broker.cancel_calls == []


def test_cancel_is_refused_when_there_is_no_kill_switch(wire, monkeypatch):
    broker = _Broker(cancel=True)
    wire(broker)
    monkeypatch.setattr(ME, "_kill_switch", lambda: None, raising=False)
    result = ME.cancel_order(order_id="o-1")
    assert result.get("order_cancelled") is False, result
    assert broker.cancel_calls == []


# ── item 3: risk inputs — a fresh price and the engine's position source ────


@pytest.fixture()
def real_gate():
    """The real PreTradeGate on the process risk manager, configured to pass a tiny order."""
    from risk.manager import get_risk_manager

    rm = get_risk_manager()
    rm.current_balance = 100_000.0
    rm.get_current_gold_price = lambda *a, **k: 2020.0
    return rm


def test_an_order_with_no_fresh_tick_is_refused_before_the_broker(wire, real_gate):
    broker = _Broker(place={"status": "filled", "id": "o-3", "filled_quantity": 0.001})
    wire(broker, no_tick=True)
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert "reference_price" in result["reason"], result
    assert broker.place_calls == []


def test_an_order_priced_by_a_stale_tick_is_refused(wire, real_gate):
    from risk.lookahead_guard import live_guard

    broker = _Broker(place={"status": "filled", "id": "o-4", "filled_quantity": 0.001})
    wire(broker, tick=_tick(age_s=live_guard.max_staleness_seconds + 60))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert "stale" in result["reason"].lower(), result
    assert broker.place_calls == []


def test_an_order_priced_by_a_tick_with_no_timestamp_is_refused(wire, real_gate):
    """`live_guard.validate_tick` passes a tick with no timestamp; this must not."""
    broker = _Broker(place={"status": "filled", "id": "o-5", "filled_quantity": 0.001})
    wire(broker, tick=_tick(timestamp=False))
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert broker.place_calls == []


def test_an_order_is_refused_when_positions_cannot_be_read(wire, real_gate, monkeypatch):
    broker = _Broker(place={"status": "filled", "id": "o-6", "filled_quantity": 0.001})
    engine = wire(broker)
    engine._position_manager = None
    result = ME.place_order(**ORDER)
    assert result.get("order_placed") is False, result
    assert "position" in result["reason"].lower(), result
    assert broker.place_calls == []


def test_the_gate_sizes_by_the_fresh_price_and_reads_the_engines_positions(wire, real_gate, monkeypatch):
    import risk.pre_trade_gate as gate_module

    seen: list = []
    real_check = gate_module.PreTradeGate.check

    def _spy(self, order):
        seen.append(SimpleNamespace(order=order, position_source=self._position_source))
        return real_check(self, order)

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _spy)
    positions = _Positions()
    broker = _Broker(place={"status": "filled", "id": "o-7", "filled_quantity": 0.001})
    wire(broker, tick=_tick(price=2031.5), positions=positions)

    result = ME.place_order(**ORDER)

    assert result.get("order_placed") is True, result
    assert len(seen) == 1
    assert seen[0].position_source is positions, "the gate did not read the engine's position source"
    assert seen[0].order.price == pytest.approx(2031.5), "the gate did not size by the fresh tick"
    assert positions.reads >= 1, "the currency-exposure check never read the positions"


def test_a_fresh_price_does_not_loosen_the_size_limit(wire, real_gate):
    """500 units at 2020 on 100k is 10x equity: refused with a fresh price too."""
    broker = _Broker(place={"status": "filled", "id": "o-8", "filled_quantity": 500.0})
    wire(broker)
    result = ME.place_order(symbol="XAUUSD", side="BUY", quantity=500.0)
    assert result.get("order_placed") is False, result
    assert "risk_blocked" in result["reason"], result
    assert broker.place_calls == []
