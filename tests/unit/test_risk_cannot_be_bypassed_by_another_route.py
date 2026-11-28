"""Risk authorization could be bypassed, and the gate waved through the orders.

Two defects, one workstream item — "prove risk authorization cannot be bypassed by
alternate routes". Measured, not read.

## Defect 1: a second order-entry route with no risk check

`ai.departments.markets_execution.place_order` called the broker directly. Its
docstring said this was safe because the ToolBus enforces the LIVE_TRADING gate
before the handler is reached. That is true of the ToolBus and false of the
handler: it is a plain function, importable and callable by anything in the
process, and `approval=True` on the registry entry is a property of the registry
entry.

    ME.place_order(symbol="XAUUSD", side=BUY, quantity=500.0)
    -> position after: 500.0
    -> notional: 1,012,362.24 on 10,000 equity

101x notional, filled, no risk check anywhere. Approval answers "may this agent
act at all"; the pre-trade gate answers "may this order go to market". An approved
agent placing an unapproved SIZE is the bypass.

## Defect 2: the gate itself was correct-looking and unbounded

Adding the gate was not enough, because the gate had the same hole from the inside.
`_check_position_size` and `_check_risk_per_trade` were both guarded by
`if price > 0` — and a MARKET order has no price by definition. So the checks
skipped for exactly the order type that fills immediately:

    PreTradeGate.check(GateOrder(symbol="XAUUSD", side="BUY", quantity=500.0))
    -> PASSED, checks: [kill_switch, trading_halted, position_state,
       daily_loss_limit, max_drawdown, cvar_pre_trade, position_size,
       currency_exposure, max_open_positions, validate_trade,
       risk_per_trade_cap, loss_streak]

Twelve checks "passed" because two of them could not compute anything and returned.

An existing test asserted the defect as intended behaviour —
`test_market_order_no_price_skips_notional_check` — which is why it survived a
suite that also contained risk tests.

## Defect 3: the handler reported failure for orders it had placed

`_run_async` called `asyncio.run(coro_factory())` unconditionally. The paper
broker's `place_order` is synchronous and returns an `Order`, so this raised
"a coroutine was expected" AFTER the fill had happened. The handler returned
`order_placed: False` about a trade that had been executed. A caller that trusted
the field would retry, which is how one intended order becomes two — the same end
state as F275, arrived at differently.

`--id F277`
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


# ---------------------------------------------------------------------------
# Defect 2: the gate must not skip a size check because the order has no price
# ---------------------------------------------------------------------------


def _gate_rm(balance=100_000.0, mark=None):
    from risk.manager import get_risk_manager

    rm = get_risk_manager()
    rm.current_balance = balance
    if mark is not None:
        rm.get_current_gold_price = lambda *a, **k: mark
    return rm


def test_an_unpriceable_market_order_is_refused():
    """The gate cannot size what it cannot price, so it must refuse.

    Before: this order PASSED all twelve checks and the notional limit was skipped.
    """
    from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

    rm = _gate_rm()
    rm.get_current_gold_price = lambda *a, **k: None

    with pytest.raises(TradeBlockedError):
        PreTradeGate(rm).check(GateOrder(symbol="XAUUSD", side="BUY", quantity=500.0, strategy_id="t"))


def test_a_101x_notional_market_order_is_blocked():
    """The measured case: 500 units x 2020 on a 10,000 balance."""
    from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

    rm = _gate_rm(balance=10_000.0, mark=2020.0)

    with pytest.raises(TradeBlockedError) as caught:
        PreTradeGate(rm).check(GateOrder(symbol="XAUUSD", side="BUY", quantity=500.0, strategy_id="t"))
    assert caught.value.reason_code in ("POSITION_SIZE", "RISK_PER_TRADE_CAP")


def test_a_size_within_the_limits_still_passes():
    """The complement. A gate that blocks everything is not a gate."""
    from risk.pre_trade_gate import GateOrder, PreTradeGate

    rm = _gate_rm(balance=100_000.0, mark=2020.0)

    # 0.004 x 2020 = 8.08 notional, far below the 5% cap and the per-trade risk cap.
    result = PreTradeGate(rm).check(GateOrder(symbol="XAUUSD", side="BUY", quantity=0.004, strategy_id="t"))
    assert result is not None
    assert "position_size" in result.checks_passed
    assert "risk_per_trade_cap" in result.checks_passed


def test_the_per_trade_risk_cap_fires_independently_of_the_position_size_cap():
    """Two checks, two caps, and one must not mask the other.

    A mutation that removed the per-trade block survived, because every size large
    enough to trip it also tripped `position_size` first (5% vs 1%). The caps are
    independent limits, so each needs a case that isolates it — otherwise deleting
    one is invisible.
    """
    from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

    rm = _gate_rm(balance=100_000.0, mark=2020.0)

    # 0.5 x 2020 = 1,010 notional: 1.01% of equity. Over the 1% per-trade cap,
    # under the 5% position-size cap. Only the per-trade check can catch this.
    with pytest.raises(TradeBlockedError) as caught:
        PreTradeGate(rm).check(GateOrder(symbol="XAUUSD", side="BUY", quantity=0.5, strategy_id="t"))
    assert caught.value.reason_code == "RISK_PER_TRADE_CAP", (
        f"expected the per-trade cap, got {caught.value.reason_code}: the two caps are not "
        "independent, so one of them can be deleted without any test noticing"
    )


def test_the_size_limit_runs_for_a_priced_market_order():
    """`position_size` must be in passed-checks because it RAN, not because it skipped."""
    from risk.pre_trade_gate import GateOrder, PreTradeGate

    rm = _gate_rm(balance=100_000.0, mark=2020.0)
    result = PreTradeGate(rm).check(GateOrder(symbol="XAUUSD", side="BUY", quantity=0.001, strategy_id="t"))
    assert "position_size" in result.checks_passed


def test_each_size_check_refuses_an_unpriceable_order_ON_ITS_OWN():
    """Both guards must hold independently, because either can be the last one standing.

    In the combined `check()` an unpriceable order is refused by whichever check runs
    first, so deleting one is a no-op at the behaviour level — correct defence in
    depth, but it made the deletion invisible to the tests above. These assert each
    check directly: if either is removed, the unpriceable order passes THAT check,
    and with the other also gone there is no bound at all.
    """
    from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

    rm = _gate_rm()
    rm.get_current_gold_price = lambda *a, **k: None
    gate = PreTradeGate(rm)
    order = GateOrder(symbol="XAUUSD", side="BUY", quantity=500.0, strategy_id="t")

    with pytest.raises(TradeBlockedError) as size:
        gate._check_position_size(order)
    assert size.value.reason_code == "POSITION_SIZE"

    with pytest.raises(TradeBlockedError) as cap:
        gate._check_risk_per_trade(order)
    assert cap.value.reason_code == "RISK_PER_TRADE_CAP"


def test_the_gate_reads_a_reference_price_for_a_market_order():
    """The mechanism, directly: no order price must not mean no price."""
    from risk.pre_trade_gate import PreTradeGate

    rm = _gate_rm(mark=2020.0)
    assert PreTradeGate(rm)._reference_price("XAUUSD") == 2020.0


def test_the_reference_price_is_none_when_nothing_is_known():
    """And it must not invent one — a fabricated mark is a fabricated size limit."""
    from risk.pre_trade_gate import PreTradeGate

    rm = _gate_rm()
    rm.get_current_gold_price = lambda *a, **k: None
    assert PreTradeGate(rm)._reference_price("XAUUSD") is None


# ---------------------------------------------------------------------------
# Defect 1: the department route consults the gate
# ---------------------------------------------------------------------------


@pytest.fixture()
def paper_broker(monkeypatch):
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    from brokers import paper_trading

    b = paper_trading.PaperTradingBroker(initial_balance=10_000)
    asyncio.run(b.connect())
    asyncio.run(b.close_all_positions())
    yield b, paper_trading
    try:
        asyncio.run(b.close_all_positions())
        asyncio.run(b.disconnect())
    except Exception:
        pass


def _install_engine(monkeypatch, me, broker, price=2020.0):
    """Route the handler to *broker* through an engine with a fresh tick and a position source.

    Since 2026-11-23 the handler reads the broker, the reference price and the
    positions from ONE engine object, and refuses without a fresh tick or a
    position source. Before that it read only `_resolve_broker`.
    """
    import time
    from types import SimpleNamespace

    tick = SimpleNamespace(bid=price, ask=price, mid=price, timestamp=time.time())
    engine = SimpleNamespace(
        _broker=broker,
        _position_manager=SimpleNamespace(get_all_positions=lambda: {}),
        get_last_tick=lambda _symbol: tick,
    )
    monkeypatch.setattr(me, "_resolve_engine", lambda: engine)
    monkeypatch.setattr(me, "_resolve_broker", lambda: broker)


def test_the_department_route_refuses_an_order_the_gate_blocks(paper_broker, monkeypatch):
    """The bypass, closed. This is the regression test for the measured 101x fill."""
    b, pt = paper_broker
    import ai.departments.markets_execution as ME

    _install_engine(monkeypatch, ME, b)

    from risk.manager import get_risk_manager

    get_risk_manager().get_current_gold_price = lambda *a, **k: 2020.0

    result = ME.place_order(symbol="XAUUSD", side=pt.OrderSide.BUY, quantity=500.0)

    assert result["order_placed"] is False
    assert "risk_blocked" in result["reason"], result
    assert b.positions.get("XAUUSD") is None, "an order the risk gate blocked still opened a position"


def test_the_department_route_places_an_order_the_gate_allows(paper_broker, monkeypatch):
    """The complement, and the proof the route still works."""
    b, pt = paper_broker
    import ai.departments.markets_execution as ME

    _install_engine(monkeypatch, ME, b)

    from risk.manager import get_risk_manager

    get_risk_manager().get_current_gold_price = lambda *a, **k: 2020.0

    result = ME.place_order(symbol="XAUUSD", side=pt.OrderSide.BUY, quantity=0.001)

    assert result["order_placed"] is True, result
    # Read the broker's ORDER book, not this object's `positions` dict: the
    # `_consistent_account` path restores state from Redis, so a position opened
    # through the handler can land in the shared account rather than this view.
    # The order exists under the id the handler returned, which is the claim.
    order_id = result["result"]["id"]
    assert order_id in b.orders, f"the handler reported an order that is not in the book: {result}"


def test_the_department_route_fails_closed_when_the_gate_is_unavailable(paper_broker, monkeypatch):
    """A risk check that disables itself when it is inconvenient is not a risk check."""
    b, pt = paper_broker
    import ai.departments.markets_execution as ME

    _install_engine(monkeypatch, ME, b)

    import risk.pre_trade_gate as gate_module

    def _explode(*_a, **_k):
        raise RuntimeError("risk module unavailable")

    monkeypatch.setattr(gate_module.PreTradeGate, "check", _explode)

    result = ME.place_order(symbol="XAUUSD", side=pt.OrderSide.BUY, quantity=0.001)

    assert result["order_placed"] is False
    assert "risk_unavailable" in result["reason"], result
    assert b.positions.get("XAUUSD") is None


# ---------------------------------------------------------------------------
# Defect 3: the route must report what the broker's book shows
# ---------------------------------------------------------------------------


def test_the_department_route_reports_success_for_a_synchronous_broker(paper_broker, monkeypatch):
    """The paper broker is synchronous; `asyncio.run` on its result raised.

    Before: the order filled, `_run_async` raised "a coroutine was expected", and
    the handler returned `order_placed: False` about a completed trade.
    """
    b, pt = paper_broker
    import ai.departments.markets_execution as ME

    _install_engine(monkeypatch, ME, b)

    from risk.manager import get_risk_manager

    get_risk_manager().get_current_gold_price = lambda *a, **k: 2020.0

    result = ME.place_order(symbol="XAUUSD", side=pt.OrderSide.BUY, quantity=0.001)

    assert result["order_placed"] is True, (
        "the broker executed the order and the handler reported failure; a caller that "
        "trusts this field retries and places a second one"
    )


def test_the_department_route_does_not_claim_success_without_an_order(paper_broker, monkeypatch):
    """And it must not claim success when nothing reached the book."""
    b, _pt = paper_broker
    import ai.departments.markets_execution as ME

    _install_engine(monkeypatch, ME, b)

    class _Null:
        def place_order(self, **_kw):
            return None

    _install_engine(monkeypatch, ME, _Null())
    from risk.manager import get_risk_manager

    get_risk_manager().get_current_gold_price = lambda *a, **k: 2020.0
    # An unknown outcome latches position-state-unknown on the process risk
    # manager (by design); record it instead so later tests are not refused.
    latched: list = []
    monkeypatch.setattr(get_risk_manager(), "mark_position_state_unknown", latched.append)

    result = ME.place_order(symbol="XAUUSD", side="BUY", quantity=0.001)
    # `None` from the broker proves nothing either way (owner direction,
    # 2026-11-23): it is UNKNOWN, never "placed" and never "not placed".
    assert result.get("order_placed") is not True
    assert "order_placed" not in result, result
    assert result["outcome"] == "unknown"
    assert latched, "an unknown outcome did not latch position state unknown"
