"""A large order runs as an algo only when every control it needs is wired.

Owner decision, step D (after A-C). ``AlgoOrder`` calls its submit fn with
keywords (``symbol=, side=, quantity=, order_type=, metadata=``), but
``SmartRouter._submit_child_order`` took one dict, so every child died with
TypeError before reaching a broker. The router now takes the keyword call, and:

* ``route_and_execute`` returns ``algo_submitted`` only when the risk manager,
  the data orchestrator and a fill sink are all wired. Otherwise the step 0
  refusal (``algo_delegation_disabled``) stands.
* The parent's risk-approval token is verified AND used up before
  ``submit_auto``, in every invariant mode. A missing, forged or reused token,
  or a missing ``decision_id``, is refused. The old path accepted any of them
  in enforce mode.
* If ``submit_auto`` returns None, the order is refused. It used to fall
  through to a plain market order at the venue.
* The algo's side is ``core.side.normalise_side(direction)``, so a LONG parent
  sends BUY children. The old ``direction.upper()`` sent "LONG", which the
  child path mapped to short.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.unit.test_algo_children_are_risk_approved_one_by_one import MODES, _Orch, _Venue

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fast_sleep(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *a, **k):
        await real_sleep(0)

    monkeypatch.setattr("execution.algo_orders.asyncio.sleep", no_wait)


@pytest.fixture(autouse=True)
def _clean_tokens():
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    yield
    approval_tokens.reset_for_testing()


def _wired(*, orch=True, sink=True):
    from execution.algo_orders import AlgoOrderManager
    from execution.position_tracker import PositionTracker
    from execution.smart_router import AlgoExecutionContext, SmartRouter
    from risk.manager import RiskConfig, RiskManager

    feed = _Orch()
    rm = RiskManager(config=RiskConfig(), orchestrator=feed, initial_balance=1_000_000)
    tracker = PositionTracker()
    manager = AlgoOrderManager()
    router = SmartRouter(
        algo_manager=manager,
        algo_context=AlgoExecutionContext(
            risk_manager=rm,
            data_orchestrator=feed if orch else None,
            fill_sink=tracker if sink else None,
        ),
    )
    venue = _Venue()
    router.add_broker("primary", venue)
    return router, venue, manager, tracker


def _large(direction="long", token="rat-parent", decision_id="d-1", quantity=12.0):
    from risk import approval_tokens

    approval_tokens.issue("rat-parent", "XAU_USD", direction, quantity)
    return {
        "symbol": "XAU_USD",
        "direction": direction,
        "quantity": quantity,
        "order_type": "market",
        "mid_price": 2400.0,
        "bid": 2399.9,
        "ask": 2400.1,
        "spread": 0.2,
        "confidence": 0.9,
        "probability": 0.8,
        "risk_approval_token": token,
        "decision_id": decision_id,
        "stop_loss": 2350.0 if direction == "long" else 2450.0,
        "take_profit": 2500.0 if direction == "long" else 2300.0,
    }


async def _run_to_end(router, manager, order):
    result = await router.route_and_execute(order)
    if result.get("status") == "algo_submitted":
        await asyncio.wait_for(manager._tasks[result["algo_id"]], timeout=10)
    return result


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("direction", ["long", "short"])
def test_a_wired_large_order_runs_its_children_to_one_position(monkeypatch, mode, direction):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, manager, tracker = _wired()

    result = asyncio.run(_run_to_end(router, manager, _large(direction)))

    assert result["status"] == "algo_submitted"
    assert len(venue.calls) == manager.DEFAULT_TWAP_SLICES
    assert {c["direction"] for c in venue.calls} == {direction}
    assert sum(c["quantity"] for c in venue.calls) == pytest.approx(12.0)
    assert all(c["risk_approval_token"].startswith("rat-") for c in venue.calls)
    assert "rat-parent" not in {c["risk_approval_token"] for c in venue.calls}
    (pos,) = tracker.get_all_positions()
    assert pos.side == direction and pos.quantity == pytest.approx(12.0)
    assert manager.get_status(result["algo_id"])["status"] == "completed"
    assert router._pending_algo_orders == {}, "the parent context outlived its algo"


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("token", ["", "rat-forged"])
def test_a_missing_or_forged_parent_token_is_refused_in_every_mode(monkeypatch, mode, token):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, manager, _tracker = _wired()
    manager.submit_auto = AsyncMock(side_effect=AssertionError("no algo may be launched"))

    result = asyncio.run(_run_to_end(router, manager, _large(token=token)))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    assert venue.calls == []
    assert router._pending_algo_orders == {}


@pytest.mark.parametrize("mode", MODES)
def test_the_parent_token_is_used_up_before_the_algo_starts(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, manager, _tracker = _wired()
    order = _large()

    first = asyncio.run(_run_to_end(router, manager, order))
    calls_after_first = len(venue.calls)
    second = asyncio.run(_run_to_end(router, manager, dict(order)))

    assert first["status"] == "algo_submitted"
    assert second["status"] == "rejected" and second["reason"].startswith("unauthorized:")
    assert len(venue.calls) == calls_after_first


@pytest.mark.parametrize("mode", MODES)
def test_a_parent_with_no_decision_id_is_refused(monkeypatch, mode):
    monkeypatch.setenv("HOPEFX_INVARIANT_MODE", mode)
    router, venue, _manager, _tracker = _wired()

    result = asyncio.run(router.route_and_execute(_large(decision_id="")))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("unauthorized:")
    assert venue.calls == []


@pytest.mark.parametrize("missing", ["orch", "sink"])
def test_a_partly_wired_router_keeps_the_step_0_refusal(missing):
    router, venue, manager, _tracker = _wired(**{missing: False})
    manager.submit_auto = AsyncMock(side_effect=AssertionError("no algo may be launched"))

    result = asyncio.run(router.route_and_execute(_large()))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_delegation_disabled:")
    assert venue.calls == []


def test_submit_auto_returning_none_is_refused_not_sent_as_a_market_order():
    router, venue, manager, _tracker = _wired()
    manager.submit_auto = AsyncMock(return_value=None)

    result = asyncio.run(router.route_and_execute(_large()))

    assert result["status"] == "rejected"
    assert result["reason"].startswith("algo_delegation_disabled:")
    assert venue.calls == []
    assert router._pending_algo_orders == {}


def test_the_algo_is_launched_with_a_canonical_side():
    router, _venue, manager, _tracker = _wired()
    manager.submit_auto = AsyncMock(return_value="a-1")

    asyncio.run(router.route_and_execute(_large("long")))

    assert manager.submit_auto.call_args.kwargs["side"] == "BUY"


def test_the_child_fn_takes_the_algos_keyword_call():
    """The exact call AlgoOrder._submit_child makes reaches the child path."""
    router, venue, _manager, _tracker = _wired()
    parent = router._open_algo_parent(_large())

    result = asyncio.run(
        router._submit_child_order(
            symbol="XAU_USD",
            side="BUY",
            quantity=1.2,
            order_type="MARKET",
            metadata={"algo_id": "a-1", "algo_type": "TWAPOrder", "strategy_id": parent.key},
        )
    )

    assert result["status"] == "filled"
    assert len(venue.calls) == 1


def test_the_root_engine_wires_the_algo_context_only_when_all_three_exist():
    from hopefx_engine import HopeFXEngine

    e = HopeFXEngine.__new__(HopeFXEngine)
    e._risk_manager = SimpleNamespace()
    e._dl_orchestrator = SimpleNamespace()
    e._position_tracker = SimpleNamespace()
    ctx = e._algo_context_for_router()
    assert ctx is not None
    assert (ctx.risk_manager, ctx.data_orchestrator, ctx.fill_sink) == (
        e._risk_manager,
        e._dl_orchestrator,
        e._position_tracker,
    )
    for name in ("_risk_manager", "_dl_orchestrator", "_position_tracker"):
        partial = HopeFXEngine.__new__(HopeFXEngine)
        partial._risk_manager = SimpleNamespace()
        partial._dl_orchestrator = SimpleNamespace()
        partial._position_tracker = SimpleNamespace()
        setattr(partial, name, None)
        assert partial._algo_context_for_router() is None


def test_the_root_engine_reads_algo_submitted_as_handed_off_not_refused(monkeypatch, caplog):
    """No direct order, no booking by the engine, not logged as unknown or refused."""
    import logging

    from hopefx_engine import HopeFXEngine

    class _Router:
        async def route_and_execute(self, req):
            self.req = req
            return {"status": "algo_submitted", "algo_id": "a-1", "reason": "large_order_delegated:qty=12.00"}

    class _Direct:
        orders: list = []

        def get_positions(self):
            return []

        def place_order(self, **kwargs):
            self.orders.append(kwargs)
            return {"status": "filled", "fill_price": 1.0, "filled_quantity": 1.0}

    booked: list = []
    e = HopeFXEngine.__new__(HopeFXEngine)
    e._execution_engine = None
    # The live fallback is unreachable while `_execution_binding_is_safe` refuses a live
    # order that has no canonical ExecutionEngine bound to the broker (commit 2c18518f).
    # These tests pin the fallback's own booking rules, so they hold that check open; the
    # refusal itself is pinned in test_router_policy_denial_is_terminal.py by
    # test_a_live_order_without_a_bound_canonical_engine_is_refused.
    e._execution_binding_is_safe = lambda: True
    e._smart_router = _Router()
    e._broker = _Direct()
    e.trading_mode = "live"
    e.broker_name = "spy"
    e._risk_manager = SimpleNamespace(
        size_order=lambda d: SimpleNamespace(
            quantity=1.0, stop_loss_usd=2350.0, take_profit_usd=2500.0, reject_reason=None, risk_approval_token="rat-x"
        ),
        notify_position_opened=lambda *a, **k: booked.append(a),
        notify_position_closed=lambda *a, **k: None,
    )
    e._trade_logger = SimpleNamespace(log_fill=lambda *a, **k: booked.append(k))
    e._position_tracker = None
    e._oms = None
    e._order_listeners = []
    monkeypatch.setattr("kill_switch.KillSwitch.is_active", lambda self: False)

    decision = SimpleNamespace(action="long", confidence=0.9, reason="test", decision_id="d-1")
    with caplog.at_level(logging.INFO, logger="hopefx"):
        asyncio.run(e._execute_decision(decision, price=2400.0, symbol="XAU_USD"))

    assert e._broker.orders == []
    assert booked == []
    assert e._smart_router.req["stop_loss"] == 2350.0
    assert e._smart_router.req["take_profit"] == 2500.0
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "handed to the algo layer" in messages
    assert "REFUSED" not in messages and "outcome unknown" not in messages
