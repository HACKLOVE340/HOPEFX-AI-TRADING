# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Standing limits on live orders, and the solo-owner approval path behind its switch.

Owner decisions 2026-12-13: "Close the gap" (engine orders skipped the live-order
approval), then standing limits for engine orders, then, as the only owner, approving
his own manual orders inside the same limits. These tests pin:

* with live-order approvals on, a live engine order is refused unless it fits the
  limits in force for its strategy; no limits (the default), expired or revoked ones,
  an uncovered symbol, an over-cap order, position or day's loss, or anything
  unmeasured refuses;
* every refusal is logged and written to the decision ledger;
* switch off, or a paper broker, changes nothing;
* limits need a second admin with a fresh TOTP; self-approval of limits or of a live
  order is refused unless the solo-owner switch is on AND the account is the pinned
  owner (ADR 0079, proposed); the switch is re-read when a self-approval is spent;
* every engine path that sends a live order checks the limits before its broker call,
  after its kill-switch and risk checks;
* a manual live order must fit the limits under ``manual``, checked before the
  approval is spent, after the kill switch and the release gates.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai.authority import engine_limits as el
from ai.authority import live_order_queue as q
from ai.authority.ladder import AuthorityError
from ai.authority.live_order_queue import QueueRefusal
from core import live_order_gate as gate
from persistence.engine_limit_store import DurableEngineLimitStore, EngineLimitConflict
from persistence.live_order_approval_store import DurableLiveOrderApprovalStore

REPO = Path(__file__).resolve().parents[2]


class _Clock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class _LiveBroker:
    """Not the paper broker, so the gate treats it as live."""

    def __init__(self, positions=None) -> None:
        self.positions = [] if positions is None else positions
        self.orders: list = []

    def get_positions(self):
        return self.positions

    def place_order(self, *args, **kwargs):
        self.orders.append((args, kwargs))
        return {"status": "filled", "order_id": "x", "fill_price": 1.0, "quantity": kwargs.get("quantity", 1)}


class _AsyncOnlyBroker(_LiveBroker):
    async def get_positions(self):
        return self.positions


def _ok_factor():
    return True, "ok"


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def limits(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
    monkeypatch.delenv("HOPEFX_SOLO_OWNER_APPROVALS", raising=False)
    store = DurableEngineLimitStore(tmp_path / "limits.sqlite3", clock=clock)
    el.set_store(store)
    gate.reset_for_testing()
    yield store
    el.set_store(None)


def _propose(strategy="signal_engine", **over):
    args = dict(
        proposer="alice",
        strategy=strategy,
        symbols=["XAUUSD"],
        max_order_quantity="1",
        max_open_quantity="2",
        max_daily_loss="500",
        ttl_hours=24,
        reason="first live week",
    )
    args.update(over)
    return el.propose(**args)


def _in_force(strategy="signal_engine", **over):
    view = _propose(strategy, **over)
    return el.approve(view["id"], approver="bob", verify_second_factor=_ok_factor)


def _check(**over):
    args = dict(strategy="signal_engine", symbol="XAUUSD", quantity="0.5", open_quantity="0", daily_pnl="0")
    args.update(over)
    return el.check(**args)


# ── the limits themselves ─────────────────────────────────────────────────────


def test_no_limits_in_force_refuses(limits):
    assert _check() == "engine_limit:none_in_force:signal_engine"


def test_an_order_inside_the_limits_passes(limits):
    _in_force()
    assert _check() is None


@pytest.mark.parametrize(
    ("over", "prefix"),
    [
        ({"quantity": "1.5"}, "engine_limit:order_too_large"),
        ({"open_quantity": "1.8"}, "engine_limit:open_position_cap"),
        ({"daily_pnl": "-500"}, "engine_limit:daily_loss_cap"),
        ({"symbol": "EURUSD"}, "engine_limit:symbol_not_covered"),
        ({"open_quantity": None}, "engine_limit:open_position_unmeasured"),
        ({"daily_pnl": None}, "engine_limit:daily_loss_unmeasured"),
        ({"daily_pnl": float("nan")}, "engine_limit:daily_loss_unmeasured"),
        ({"quantity": "0"}, "engine_limit:quantity_unreadable"),
        ({"strategy": "other_engine"}, "engine_limit:none_in_force:other_engine"),
    ],
)
def test_each_cap_and_each_unmeasured_input_refuses(limits, over, prefix):
    _in_force()
    reason = _check(**over)
    assert reason is not None and reason.startswith(prefix), reason


def test_limits_expire(limits, clock):
    _in_force(ttl_hours=1)
    assert _check() is None
    clock.now += 3600
    assert _check() == "engine_limit:none_in_force:signal_engine"


def test_revoking_ends_the_limits_and_does_not_bring_back_older_ones(limits):
    first = _in_force(max_order_quantity="1")
    second = _in_force(max_order_quantity="0.4", max_open_quantity="1")
    assert _check(quantity="0.5").startswith("engine_limit:order_too_large")  # the newer set is in force
    el.revoke(second["id"], actor="carol", reason="pause")
    assert _check() == "engine_limit:none_in_force:signal_engine"
    assert el.get_proposal(first["id"])["state"] == "approved"  # still recorded, not in force


def test_a_proposal_alone_allows_nothing(limits):
    _propose()
    assert _check() == "engine_limit:none_in_force:signal_engine"


def test_proposals_are_validated(limits):
    with pytest.raises(QueueRefusal):
        _propose(max_order_quantity="3", max_open_quantity="2")
    with pytest.raises(QueueRefusal):
        _propose(ttl_hours=169)
    with pytest.raises(QueueRefusal):
        _propose(max_daily_loss="0")
    with pytest.raises(QueueRefusal):
        _propose(symbols=[])


# ── who may approve limits ────────────────────────────────────────────────────


def test_the_proposer_cannot_approve_their_own_limits_and_no_code_is_spent(limits):
    view = _propose()
    called = []

    def factor():
        called.append(True)
        return True, "ok"

    with pytest.raises(QueueRefusal) as exc:
        el.approve(view["id"], approver="alice", verify_second_factor=factor)
    assert exc.value.gate == "self_approval"
    assert called == []


def test_the_store_refuses_self_approval_of_limits_on_its_own(limits):
    view = _propose()
    with pytest.raises(EngineLimitConflict):
        limits.approve(view["id"], approver="alice")


def test_approving_limits_needs_a_fresh_code(limits):
    view = _propose()
    with pytest.raises(QueueRefusal) as exc:
        el.approve(view["id"], approver="bob", verify_second_factor=lambda: (False, "bad code"))
    assert exc.value.gate == "fresh_second_factor"
    assert _check() == "engine_limit:none_in_force:signal_engine"


def test_solo_switch_on_is_not_enough_without_the_owner_pin(limits, monkeypatch):
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "on")
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: False)
    view = _propose()
    with pytest.raises(QueueRefusal) as exc:
        el.approve(view["id"], approver="alice", verify_second_factor=_ok_factor)
    assert exc.value.gate == "self_approval"


def test_the_pinned_owner_may_approve_own_limits_only_with_the_solo_switch_on(limits, monkeypatch):
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: subject == "alice")
    view = _propose()
    with pytest.raises(QueueRefusal):
        el.approve(view["id"], approver="alice", verify_second_factor=_ok_factor)  # switch off
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "on")
    approved = el.approve(view["id"], approver="alice", verify_second_factor=_ok_factor)
    assert approved["state"] == "approved" and approved["self_approved"] is True
    assert _check() is None


# ── the engine gate ───────────────────────────────────────────────────────────


def _refusal(broker, **over):
    args = dict(
        source="signal_engine",
        brokers=broker,
        symbol="XAUUSD",
        side="BUY",
        quantity=0.5,
        risk_manager=SimpleNamespace(daily_pnl=0.0),
    )
    args.update(over)
    return asyncio.run(gate.engine_order_refusal(**args))


def test_switch_off_changes_nothing(limits, monkeypatch):
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "off")
    assert _refusal(_LiveBroker()) is None


def test_paper_broker_is_unchanged(limits):
    from brokers.paper_trading import PaperTradingBroker

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    assert _refusal(paper) is None


def test_a_live_engine_order_with_no_limits_is_refused_logged_and_recorded(limits, caplog):
    from ai.ledger import decisions

    decisions.reset_for_testing()
    with caplog.at_level("CRITICAL"):
        reason = _refusal(_LiveBroker())
    assert reason == "engine_limit:none_in_force:signal_engine"
    assert "LIVE ENGINE ORDER REFUSED" in caplog.text
    refused = decisions.entries(refused_only=True)
    assert refused and refused[-1].refused_by == gate.ENGINE_GATE
    assert gate.refused_count() == 1


def test_a_live_engine_order_inside_the_limits_passes_and_counts_the_venue_position(limits):
    _in_force()
    assert _refusal(_LiveBroker(positions=[{"symbol": "XAU_USD", "quantity": 1.0}])) is None
    reason = _refusal(_LiveBroker(positions=[{"symbol": "XAU_USD", "quantity": 1.8}]))
    assert reason.startswith("engine_limit:open_position_cap")


def test_unreadable_positions_or_missing_risk_manager_refuse(limits):
    _in_force()
    assert _refusal(object()).startswith("engine_limit:open_position_unmeasured")
    assert _refusal(_LiveBroker(), risk_manager=None).startswith("engine_limit:daily_loss_unmeasured")


def test_a_router_with_one_live_broker_among_paper_ones_is_checked(limits):
    from brokers.paper_trading import PaperTradingBroker

    paper = PaperTradingBroker.__new__(PaperTradingBroker)
    assert _refusal({"paper": paper, "live": _LiveBroker()}) is not None


def test_the_sync_gate_refuses_a_broker_it_can_only_await(limits):
    _in_force(strategy="broker_manager")
    reason = gate.engine_order_refusal_sync(
        source="broker_manager",
        brokers=_AsyncOnlyBroker(),
        symbol="XAUUSD",
        side="BUY",
        quantity=0.5,
        risk_manager=SimpleNamespace(daily_pnl=0.0),
    )
    assert reason.startswith("engine_limit:open_position_unmeasured")


def test_the_smart_router_refuses_a_live_order_before_any_broker_is_asked(limits):
    from execution.smart_router import SmartRouter

    broker = _LiveBroker()
    router = SmartRouter()
    router.add_broker("primary", broker)
    result = asyncio.run(
        router.route_and_execute(
            {
                "symbol": "XAUUSD",
                "direction": "long",
                "quantity": 0.5,
                "order_type": "market",
                "mid_price": 2000.0,
                "bid": 2000.0,
                "ask": 2000.0,
                "spread": 0.0,
                "features": {},
                "strategy": "root_engine",
            }
        )
    )
    assert result["status"] == "rejected"
    assert result["reason"] == "engine_limit:none_in_force:root_engine"
    assert broker.orders == []


def test_an_engine_limit_refusal_is_terminal_for_the_root_engine():
    from hopefx_engine import _router_refusal_is_terminal

    assert _router_refusal_is_terminal("engine_limit:none_in_force:root_engine") is True


# ── every engine path checks before its broker call ───────────────────────────

_WIRED = [
    ("core/signal_engine.py", "_execute_if_approved", "_place_order_and_notify"),
    ("execution/trade_executor.py", "_execute_open", "place_market_order"),
    ("hopefx_engine.py", "_execute_decision", "place_order"),
    ("execution/smart_router.py", "route_and_execute", "_route_via_algo"),
    ("execution/fix_router.py", "_route", "_send_paper"),
    ("execution/oms.py", "_async_submit", "place_order"),
    ("brokers/manager.py", "place_order", "place_order"),
    ("ai/departments/markets_execution.py", "place_order", "place_order"),
]


def _function(path: str, name: str) -> ast.AST:
    tree = ast.parse((REPO / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"{path}: no function {name}")


def _call_lines(fn: ast.AST, attr: str) -> list[int]:
    lines = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            target = node.func
            called = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
            if called == attr:
                lines.append(node.lineno)
    return sorted(lines)


@pytest.mark.parametrize(("path", "function", "broker_call"), _WIRED)
def test_each_engine_path_checks_the_limits_before_its_broker_call(path, function, broker_call):
    fn = _function(path, function)
    checks = _call_lines(fn, "engine_order_refusal") + _call_lines(fn, "engine_order_refusal_sync")
    sends = _call_lines(fn, broker_call)
    assert checks, f"{path}::{function} does not check the standing limits"
    assert sends, f"{path}::{function} has no {broker_call} call to guard"
    assert min(checks) < max(sends), f"{path}::{function}: the limit check comes after the broker call"


def test_the_fix_router_checks_after_its_kill_switch_and_risk_gate():
    fn = _function("execution/fix_router.py", "_route")
    check = min(_call_lines(fn, "engine_order_refusal"))
    assert min(_call_lines(fn, "_kill_switch_refusal")) < check
    assert min(_call_lines(fn, "check")) < check


def test_the_trade_executor_checks_after_its_safety_kernel():
    fn = _function("execution/trade_executor.py", "_execute_open")
    assert min(_call_lines(fn, "_admit_with_safety_kernel")) < min(_call_lines(fn, "engine_order_refusal"))


# ── manual orders: the solo-owner rule, behind its switch ─────────────────────


@pytest.fixture
def queue(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
    monkeypatch.delenv("HOPEFX_SOLO_OWNER_APPROVALS", raising=False)
    store = DurableLiveOrderApprovalStore(tmp_path / "loa.sqlite3", clock=clock)
    q.set_store(store)
    yield store
    q.set_store(None)


def _own_request():
    return q.request_approval(requester="hop", symbol="XAUUSD", side="buy", quantity=0.5, reason="hedge")


def test_self_approval_of_a_live_order_is_still_refused_with_the_switch_off(queue, monkeypatch):
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: subject == "hop")
    req = _own_request()
    with pytest.raises(QueueRefusal) as exc:
        q.approve(req["id"], approver="hop", verify_second_factor=_ok_factor)
    assert exc.value.gate == "self_approval"


def test_the_pinned_owner_approves_and_spends_own_order_once_with_the_switch_on(queue, monkeypatch):
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: subject == "hop")
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "on")
    req = _own_request()
    approved = q.approve(req["id"], approver="hop", verify_second_factor=_ok_factor)
    assert approved["self_approved"] is True
    record = q.spend_for_order(req["id"], placer_id="hop", symbol="XAUUSD", side="buy", quantity=0.5)
    assert record["self_approved"] is True
    with pytest.raises(AuthorityError):
        q.spend_for_order(req["id"], placer_id="hop", symbol="XAUUSD", side="buy", quantity=0.5)


def test_turning_the_switch_off_stops_a_self_approval_already_given(queue, monkeypatch):
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: subject == "hop")
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "on")
    req = _own_request()
    q.approve(req["id"], approver="hop", verify_second_factor=_ok_factor)
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "off")
    with pytest.raises(AuthorityError):
        q.spend_for_order(req["id"], placer_id="hop", symbol="XAUUSD", side="buy", quantity=0.5)


def test_a_self_approval_still_needs_a_fresh_code(queue, monkeypatch):
    monkeypatch.setattr("security.owner_account.is_pinned_owner", lambda subject, **_: subject == "hop")
    monkeypatch.setenv("HOPEFX_SOLO_OWNER_APPROVALS", "on")
    req = _own_request()
    with pytest.raises(QueueRefusal) as exc:
        q.approve(req["id"], approver="hop", verify_second_factor=lambda: (False, "expired"))
    assert exc.value.gate == "fresh_second_factor"


def test_a_record_that_claims_self_approval_without_the_switch_is_refused(monkeypatch):
    from ai.authority.order_approval import check_order_approval_record, order_approval_action

    monkeypatch.delenv("HOPEFX_SOLO_OWNER_APPROVALS", raising=False)
    record = {
        "granted_level": "restricted",
        "action": order_approval_action("XAUUSD", "buy", 0.5),
        "operator_id": "hop",
        "approver_id": "hop",
        "expires_at": 9e18,
        "self_approved": True,
    }
    with pytest.raises(AuthorityError):
        check_order_approval_record(record, placer_id="hop", symbol="XAUUSD", side="buy", quantity=0.5)


def test_manual_orders_check_limits_before_spending_after_the_release_gates():
    source = (REPO / "api/trading.py").read_text(encoding="utf-8")
    body = source[source.index("async def place_order_for_user") :]
    order = [
        body.index(f'"{name}"')
        for name in ("kill_switch", "live_deployment_gates", "standing_limits", "authority_ladder")
    ]
    assert order == sorted(order)


def test_manual_live_orders_are_refused_without_manual_limits(limits, monkeypatch):
    trading = pytest.importorskip("api.trading")
    from fastapi import HTTPException

    async def positions(user_id, method, *a, **k):
        return []

    monkeypatch.setattr(trading, "_user_broker_call", positions)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(risk_manager=SimpleNamespace(daily_pnl=0.0)))
    user = SimpleNamespace(sub="hop")
    order = SimpleNamespace(symbol="XAUUSD", quantity=0.5)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(trading._check_manual_standing_limits(user, order, force_live=True))
    assert "none_in_force:manual" in str(exc.value.detail)
    _in_force(strategy="manual")
    asyncio.run(trading._check_manual_standing_limits(user, order, force_live=True))
