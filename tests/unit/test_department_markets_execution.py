# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Markets & Execution — the read actions, and the gated order actions.

Spec §4 Cluster A. `sync_positions` and `query_broker_status` are read-only.
`place_order` and `cancel_order` HAVE handlers (added by 97108ffcf, risk gate
by 626b2d093 / F277, kept by owner decision 2026-11-23). They are LIVE_TRADING
and require a registry-issued approval, which nothing in production issues
today, so the path is unreachable outside tests. These tests pin the gating and
what the handlers report; none of it is evidence of live readiness.

**`sync_positions` reports divergence; it does not correct it.** "Sync" can be
read as "make them match", and making them match means closing or opening
positions to reach agreement with the broker — an action, on the money path,
dressed as a read. It returns the differences and changes nothing, and a test
below asserts no mutating broker method is ever called.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from ai import departments
from ai.departments import markets_execution
from core.ai_tool_permissions import ApprovalInvocationContext, ToolRisk

pytestmark = pytest.mark.unit


# ── what is wired, and what is refused ───────────────────────────────────────


def test_the_two_read_actions_are_implemented():
    for name in ("sync_positions", "query_broker_status"):
        action = departments.action_by_name(f"markets_execution.{name}")
        assert action.handler is not None, name
        assert action.risk is ToolRisk.READ_ONLY, name


def test_the_order_actions_are_now_implemented():
    """place_order and cancel_order are wired, approval-gated, and LIVE_TRADING."""
    for name in ("place_order", "cancel_order"):
        action = departments.action_by_name(f"markets_execution.{name}")
        assert action.handler is not None, name
        assert action.risk is ToolRisk.LIVE_TRADING
        assert action.requires_approval is True


def test_nothing_on_the_bus_moves_money_without_a_live_gate():
    """Every action at a tier above READ_ONLY is gated by approval.

    The registry's `_requires_approval` enforces this by tier: any risk
    above READ_ONLY needs a durable approval ref, regardless of the
    declaration flag.
    """
    from core.ai_tool_permissions import ToolRisk as _TR

    registry = departments.permission_registry()
    for action in departments.implemented_actions():
        if action.risk is not _TR.READ_ONLY:
            assert registry._requires_approval(registry.permission(action.name)), (
                f"{action.name} is {action.risk} but the registry does not require approval"
            )


def test_place_order_is_refused_even_with_approval_when_not_live():
    """Two independent refusals, so neither alone is what protects the account."""
    from core.ai_tool_permissions import ApprovalInvocationContext

    from ai.tools.bus import ToolDenied

    bus = departments.build_tool_bus(live_mode=False)
    parameters = {}
    approval = bus._registry.issue_approval(
        "markets_execution.place_order",
        parameters=parameters,
        requester="tester",
        scope="account:paper",
    )
    binding = ApprovalInvocationContext.from_parameters(
        requester="tester", scope="account:paper", parameters=parameters
    )
    with pytest.raises(ToolDenied) as excinfo:
        bus.invoke(
            "markets_execution.place_order",
            operator="tester",
            allowed_actions={"markets_execution.place_order"},
            approved=approval,
            approval_context=binding,
        )
    # The approval is bound and valid here, so the approval gate passes. The
    # live-mode gate is the refusal that remains, and it must name itself.
    assert excinfo.value.reason_codes == ("live_tool_requires_live_mode",)


def test_place_order_in_live_mode_with_approval_reaches_the_handler():
    """Both gates cleared and the handler runs — but no broker means available=False."""
    from ai.gateway.audit import set_durable_sink

    set_durable_sink(lambda *_args, **_kwargs: True)
    from core.ai_tool_permissions import ApprovalInvocationContext

    bus = departments.build_tool_bus(live_mode=True)
    parameters = {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0}
    approval = bus._registry.issue_approval(
        "markets_execution.place_order",
        parameters=parameters,
        requester="tester",
        scope="account:paper",
    )
    binding = ApprovalInvocationContext.from_parameters(
        requester="tester", scope="account:paper", parameters=parameters
    )
    # No broker is configured, so the handler returns available=False rather
    # than raising — the handler itself is wired and callable.
    result = bus.invoke(
        "markets_execution.place_order",
        operator="tester",
        allowed_actions={"markets_execution.place_order"},
        approved=approval,
        approval_context=binding,
        **parameters,
    )
    assert result.allowed is True
    assert result.value["available"] is False
    assert "no_broker" in result.value["reason"]


def test_place_order_with_exact_bound_approval_reaches_the_handler():
    """A genuinely bound approval reaches the wired handler."""
    from ai.gateway.audit import set_durable_sink

    set_durable_sink(lambda *_args, **_kwargs: True)
    action = "markets_execution.place_order"
    parameters = {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0}
    bus = departments.build_tool_bus(live_mode=True)
    registry = bus._registry
    approval = registry.issue_approval(
        action,
        parameters=parameters,
        requester="tester",
        scope="account:paper",
    )
    binding = ApprovalInvocationContext.from_parameters(
        requester="tester",
        scope="account:paper",
        parameters=parameters,
    )
    result = bus.invoke(
        action,
        operator="tester",
        allowed_actions={action},
        approved=approval,
        approval_context=binding,
        **parameters,
    )
    assert result.allowed is True
    # No broker configured → handler reports unavailable, not a refusal
    assert result.value["available"] is False
    assert "no_broker" in result.value["reason"]


def test_the_chat_agent_cannot_reach_the_order_actions():
    """The one registered agent is read-only; its spec must not name either order tool."""
    from ai.agent.specs.chat import chat_agent_spec, chat_tools

    for name in ("markets_execution.place_order", "markets_execution.cancel_order"):
        assert name not in chat_tools(), name
        assert name not in chat_agent_spec().allowed_tools, name


@pytest.mark.parametrize("name", ["markets_execution.place_order", "markets_execution.cancel_order"])
def test_an_unapproved_bus_invoke_of_an_order_action_is_denied(name):
    """Even in live mode, no approval ref means no dispatch."""
    from ai.tools.bus import ToolBus, ToolDenied

    # The real permission registry, with a spy in place of the handler, so a
    # denial that still dispatched would be seen.
    bus = ToolBus(departments.permission_registry(), live_mode=True)
    handler_calls: list = []
    bus.register(name, lambda **kw: handler_calls.append(kw), allowed_actions={name})
    with pytest.raises(ToolDenied) as excinfo:
        bus.invoke(name, operator="tester", allowed_actions={name}, symbol="XAUUSD", order_id="o1")
    assert "human_approval_required" in excinfo.value.reason_codes
    assert handler_calls == [], "a denied invoke still reached the handler"


# ── sync_positions reads; it must never write ────────────────────────────────


def _broker(positions=None, connected=True):
    broker = MagicMock()
    broker.is_connected.return_value = connected
    broker.get_positions = AsyncMock(return_value=positions or [])
    return broker


def test_sync_positions_reports_divergence():
    remote = [SimpleNamespace(symbol="XAUUSD", quantity=1.0, side="long")]
    tracker = MagicMock()
    tracker.get_all_positions.return_value = [SimpleNamespace(symbol="EURUSD", quantity=2.0, side="long")]

    result = markets_execution.sync_positions(broker=_broker(remote), position_tracker=tracker)

    assert result["available"] is True
    assert "XAUUSD" in result["only_at_broker"]
    assert "EURUSD" in result["only_local"]


def test_sync_positions_never_calls_a_mutating_broker_method():
    """ "Sync" must not mean "make them match" — that is an order, not a read."""
    broker = _broker([SimpleNamespace(symbol="XAUUSD", quantity=1.0, side="long")])
    tracker = MagicMock()
    tracker.get_all_positions.return_value = []

    markets_execution.sync_positions(broker=broker, position_tracker=tracker)

    for forbidden in ("place_order", "place_market_order", "close_position", "close_all_positions", "cancel_order"):
        assert not getattr(broker, forbidden).called, f"sync_positions called {forbidden}"


def test_sync_positions_without_a_broker_says_so():
    result = markets_execution.sync_positions(broker=None, position_tracker=MagicMock())
    assert result["available"] is False
    assert "broker" in result["reason"]
    assert "only_local" not in result, "an unavailable reconciliation must not report a result"


def test_a_broker_that_raises_is_reported():
    broker = MagicMock()
    broker.get_positions = AsyncMock(side_effect=RuntimeError("socket closed"))
    result = markets_execution.sync_positions(broker=broker, position_tracker=MagicMock())
    assert result["available"] is False
    assert "socket closed" in result["reason"]


def test_an_async_broker_call_works_from_inside_a_running_loop():
    """The bus calls handlers synchronously; brokers are async.

    asyncio.run() raises inside a running loop, so a handler that used it would
    work in a unit test and fail in the API process — the worst combination.
    """
    import asyncio

    async def drive():
        return markets_execution.sync_positions(
            broker=_broker([SimpleNamespace(symbol="XAUUSD", quantity=1.0, side="long")]),
            position_tracker=MagicMock(get_all_positions=MagicMock(return_value=[])),
        )

    result = asyncio.run(drive())
    assert result["available"] is True


# ── query_broker_status ──────────────────────────────────────────────────────


def test_broker_status_reports_disconnected_without_pretending():
    result = markets_execution.query_broker_status(broker=_broker(connected=False))
    assert result["available"] is True
    assert result["connected"] is False


def test_broker_status_without_a_broker_is_not_disconnected():
    """No broker configured and a broker that is down are different facts."""
    result = markets_execution.query_broker_status(broker=None)
    assert result["available"] is False
    assert "connected" not in result


def test_the_installed_process_broker_is_used_when_none_is_passed(monkeypatch):
    """`init_broker` sets `app_state.broker`; nothing here used to look.

    The council passed no argument, so a running platform with a connected paper
    broker answered `broker_unavailable` — the panel could not distinguish "no
    venue is configured" from "nobody asked the venue".
    """
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "broker", _broker(connected=True), raising=False)
    result = markets_execution.query_broker_status()
    assert result["available"] is True
    assert result["connected"] is True


def test_a_paper_broker_reports_its_mode(monkeypatch):
    from core.app_state import app_state

    class PaperTradingBroker:
        def is_connected(self):
            return True

    monkeypatch.setattr(app_state, "broker", PaperTradingBroker(), raising=False)
    result = markets_execution.query_broker_status()
    assert result["mode"] == "paper"


# ── through the bus ──────────────────────────────────────────────────────────


def test_query_broker_status_runs_through_the_bus():
    bus = departments.build_tool_bus()
    result = bus.invoke(
        "markets_execution.query_broker_status",
        operator="tester",
        allowed_actions={"markets_execution.query_broker_status"},
        broker=_broker(connected=True),
    )
    assert result.allowed is True
    assert result.value["connected"] is True
