# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""No order the brain originates reaches a broker without the risk gate.

This is the property I listed as unasserted and then found violated. It was not
a missing check — it was a check that could never run, which is this audit's
signature defect placed directly on the money path:

    brain/brain.py:858
    if self.risk_manager and hasattr(self.risk_manager, "filter_signals"):
        signals = await self.risk_manager.filter_signals(signals, self.state)

`filter_signals` is defined nowhere in this repository. `RiskManager` exposes
`validate_trade`, `check_risk_limits`, `check_kill_switch`, `check_drawdown`,
`check_position_size` and seven more — but not that one. So `hasattr` is always
False, the branch never executes, and every generated signal fell through to
`_execute_signal`, which called `broker.place_market_order()` after checking
only that the fields were present and the size was above zero.

The path is live and unflagged: `core/startup_factories.py:1794`
(`init_hopefx_brain`) constructs `brain.brain.HOPEFXBrain`, injects the real
broker and the real risk manager, and launches `dominate()`. It is registered as
`brain` with no feature flag.

Two properties, and the second matters as much as the first:

* a trade the risk manager refuses must not reach the broker, and
* a trade it permits must still reach the broker — a gate that blocks
  everything is not a fix, it is an outage with better branding.

Fail-closed: no risk manager means no order. The old code treated an absent risk
manager as "nothing to filter with, carry on", which is the most dangerous
reading available.
"""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, MagicMock

import pytest

from brain.brain import HOPEFXBrain
from risk.manager import RiskConfig, RiskManager

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def isolate_shared_fill_store(monkeypatch):
    from execution import unreconciled_fills

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", lambda _symbol: None)


def a_brain(*, risk_manager, broker):
    brain = HOPEFXBrain(config={"max_decision_history": 10})
    brain.inject_components(
        price_engine=MagicMock(),
        risk_manager=risk_manager,
        broker=broker,
        strategy_manager=MagicMock(),
        notification_manager=None,
        position_tracker=None,
        trade_executor=None,
    )
    return brain


def a_broker():
    broker = MagicMock()
    order = MagicMock()
    order.id = "ord-1"
    order.average_fill_price = 2000.0
    order.status.value = "filled"
    broker.place_market_order = AsyncMock(return_value=order)
    broker.close_position = AsyncMock(return_value=True)
    return broker


BUY = {"action": "buy", "symbol": "XAUUSD", "size": 1.0}


def a_real_risk_manager(monkeypatch):
    """The real RiskManager, with only the process-wide kill switch read held clear.

    `validate_trade` consults the global kill switch before its own limits, and
    whether that switch is readable depends on the environment (it fails closed
    when its module cannot be imported). Holding it clear here makes the refusal
    the test observes the limit the test is about; the switch has tests of its own.
    """
    risk = RiskManager(config=RiskConfig())
    monkeypatch.setattr(risk, "_kill_switch_refusal", lambda: None)
    return risk


# ── the method the old gate looked for does not exist ────────────────────────


def test_risk_manager_has_no_filter_signals_method():
    """The fact the old guard depended on, asserted so it cannot be assumed back."""
    assert not hasattr(RiskManager(config=RiskConfig()), "filter_signals")


def test_the_brain_no_longer_gates_on_a_method_that_does_not_exist():
    """Read as code, not as prose.

    The first version of this test grepped the source text and failed against
    the fix, because the comment explaining the removal quotes the line it
    removed. That is F255 exactly — `security/code_analyzer.py` scanned
    docstrings as source, and the script written to verify that fix then flagged
    four correct files for quoting the defect they fixed. A comment describing a
    dead gate is not a dead gate. So this walks the AST.
    """
    import ast

    tree = ast.parse(inspect.getsource(HOPEFXBrain))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "hasattr"):
            continue
        probed = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        assert "filter_signals" not in probed, (
            "the risk gate is a hasattr for a method no class in this repository defines, so it can never run"
        )


# ── refused trades must not reach the broker ─────────────────────────────────


@pytest.mark.asyncio
async def test_a_halted_risk_manager_stops_the_order(monkeypatch, caplog):
    risk = a_real_risk_manager(monkeypatch)
    risk.halt_trading("test halt") if hasattr(risk, "halt_trading") else setattr(risk, "_halt", True)
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    # Priced, so the only thing standing between this order and the broker is the halt.
    with caplog.at_level("ERROR", logger="brain.brain"):
        await brain._execute_signal({**BUY, "entry_price": 2000.0})

    broker.place_market_order.assert_not_called()
    assert "Brain: risk gate refused BUY 1.0 XAUUSD — halted:" in caplog.text
    assert len(brain.decision_history) == 0


@pytest.mark.asyncio
async def test_an_oversized_order_is_refused(monkeypatch, caplog):
    """The size limit is a risk gate; the brain must be behind it."""
    risk = a_real_risk_manager(monkeypatch)
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    with caplog.at_level("ERROR", logger="brain.brain"):
        await brain._execute_signal({"action": "buy", "symbol": "XAUUSD", "size": 1_000_000_000.0})
        # The same order with a price: now it is the dollar size limit that refuses it.
        await brain._execute_signal({"action": "buy", "symbol": "XAUUSD", "size": 1_000_000_000.0, "price": 2000.0})

    broker.place_market_order.assert_not_called()
    # Unpriced, the order cannot be bounded and is refused for that; priced,
    # its notional is over the limit.
    assert "— no_price:None" in caplog.text
    assert "— size_too_large:notional 2000000000000.00>" in caplog.text
    assert len(brain.decision_history) == 0


@pytest.mark.asyncio
async def test_no_risk_manager_means_no_order(caplog):
    """Fail closed. "Nothing to filter with, carry on" is the dangerous reading."""
    broker = a_broker()
    brain = a_brain(risk_manager=None, broker=broker)

    with caplog.at_level("ERROR", logger="brain.brain"):
        await brain._execute_signal({**BUY, "entry_price": 2000.0})

    broker.place_market_order.assert_not_called()
    assert brain._risk_permits("XAUUSD", 1.0, "buy", 2000.0) == (False, "no_risk_manager")
    assert "Brain: risk gate refused BUY 1.0 XAUUSD — no_risk_manager. No order placed." in caplog.text


@pytest.mark.asyncio
async def test_a_risk_manager_that_raises_refuses_rather_than_permits(caplog):
    """A gate that errors must not become a gate that waves the trade through."""
    risk = MagicMock()
    risk.validate_trade.side_effect = RuntimeError("risk subsystem down")
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    with caplog.at_level("ERROR", logger="brain.brain"):
        await brain._execute_signal(dict(BUY))

    broker.place_market_order.assert_not_called()
    assert "— risk_check_failed: risk subsystem down. No order placed." in caplog.text
    assert len(brain.decision_history) == 0


# ── permitted trades must still get through ──────────────────────────────────


@pytest.mark.asyncio
async def test_unreconciled_fill_blocks_brain_order(monkeypatch):
    from execution import unreconciled_fills

    def refuse(_symbol):
        raise unreconciled_fills.UnreconciledFillBlocked("unresolved fill ord-1")

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", refuse)
    risk = MagicMock()
    risk.validate_trade.return_value = (True, "")
    broker = a_broker()
    await a_brain(risk_manager=risk, broker=broker)._execute_signal(dict(BUY))
    risk.validate_trade.assert_not_called()
    broker.place_market_order.assert_not_called()


@pytest.mark.asyncio
async def test_a_permitted_trade_still_reaches_the_broker():
    """A gate that blocks everything is an outage, not a fix."""
    risk = MagicMock()
    risk.validate_trade.return_value = (True, "")
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    await brain._execute_signal(dict(BUY))

    broker.place_market_order.assert_awaited_once()
    # The order sent is the order approved, and the brain records the fill it got back.
    assert broker.place_market_order.await_args.kwargs == {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0}
    (decision,) = brain.decision_history
    assert (decision["order_id"], decision["fill_price"], decision["status"]) == ("ord-1", 2000.0, "filled")
    assert decision["signal"] == BUY


@pytest.mark.asyncio
async def test_the_risk_manager_is_asked_about_the_actual_order():
    """Asking about the wrong symbol or size is the same as not asking."""
    risk = MagicMock()
    risk.validate_trade.return_value = (True, "")
    broker = a_broker()

    await a_brain(risk_manager=risk, broker=broker)._execute_signal({"action": "sell", "symbol": "XAUUSD", "size": 2.5})

    kwargs = risk.validate_trade.call_args.kwargs
    args = risk.validate_trade.call_args.args
    assert "XAUUSD" in (list(args) + list(kwargs.values()))
    assert 2.5 in (list(args) + list(kwargs.values()))


@pytest.mark.asyncio
async def test_missing_broker_fails_closed_after_risk_approval(caplog):
    risk = MagicMock()
    risk.validate_trade.return_value = (True, "")
    brain = a_brain(risk_manager=risk, broker=None)

    with caplog.at_level("ERROR", logger="brain.brain"):
        await brain._execute_signal(dict(BUY))

    risk.validate_trade.assert_not_called()
    assert "No broker is available; refusing buy signal for XAUUSD" in caplog.text
    assert len(brain.decision_history) == 0


@pytest.mark.asyncio
async def test_malformed_quantity_never_reaches_risk_or_broker(caplog):
    risk = MagicMock()
    risk.validate_trade.return_value = (True, "")
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    with caplog.at_level("WARNING", logger="brain.brain"):
        await brain._execute_signal({"action": "buy", "symbol": "XAUUSD", "size": float("nan")})

    risk.validate_trade.assert_not_called()
    broker.place_market_order.assert_not_called()
    assert "Invalid size: nan" in caplog.text
    assert len(brain.decision_history) == 0


@pytest.mark.asyncio
async def test_closing_a_position_is_still_allowed_when_trading_is_halted(caplog):
    """Reducing exposure must not be blocked by the gate that stops opening it.

    A halt that also prevents closing turns a risk control into a trap: the
    account is frozen holding exactly the positions the halt was called over.
    """
    risk = RiskManager(config=RiskConfig())
    risk._halt = True
    broker = a_broker()
    brain = a_brain(risk_manager=risk, broker=broker)

    with caplog.at_level("INFO", logger="brain.brain"):
        await brain._execute_signal({"action": "close", "symbol": "XAUUSD", "size": 1.0, "position_id": "pos-1"})

    broker.close_position.assert_awaited_once_with("pos-1")
    # The halt really is in force for opening, and it did not touch the close.
    assert brain._risk_permits("XAUUSD", 1.0, "buy", 2000.0)[0] is False
    assert "Closed position pos-1" in caplog.text
    assert "risk gate refused" not in caplog.text
