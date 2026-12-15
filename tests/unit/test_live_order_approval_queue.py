# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The live-order approval queue: ask for one exact order, a second person approves, spend once.

Owner decision 2026-12-13 ("Build the queue"). These tests pin the rules that make the
queue worth having:

* the requester cannot approve their own request (directive 16 does not cover live
  trading), checked before the TOTP code is spent and again inside the write;
* approving needs a fresh second factor;
* an approval is spent once, even when the order presented does not match it;
* an order that differs in symbol, side or quantity is refused;
* an approval expires, and so does a request nobody decided;
* the queue is off unless explicitly switched on, and off refuses every spend;
* the order route still runs the kill switch and the live deployment gates before
  the approval is looked at.

The store and policy layers run without the web stack. The route tests need FastAPI
and are skipped where it is not installed.
"""

from __future__ import annotations

import ast
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai.authority import live_order_queue as q
from ai.authority.ladder import AuthorityError
from persistence.live_order_approval_store import DurableLiveOrderApprovalStore

REPO = Path(__file__).resolve().parents[2]


class _Clock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def queue(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
    store = DurableLiveOrderApprovalStore(tmp_path / "loa.sqlite3", clock=clock)
    q.set_store(store)
    yield store
    q.set_store(None)


def _ok():
    return True, "verified"


def _request(requester="trader-1", symbol="XAU/USD", side="buy", quantity="0.5"):
    return q.request_approval(requester=requester, symbol=symbol, side=side, quantity=quantity, reason="hedge test")


def _approved(**kw):
    req = _request(**kw)
    q.approve(req["id"], approver="admin-2", verify_second_factor=_ok)
    return req


def _spend(rid, placer="trader-1", symbol="XAUUSD", side="buy", quantity=0.5):
    return q.spend_for_order(rid, placer_id=placer, symbol=symbol, side=side, quantity=quantity)


# ── request ────────────────────────────────────────────────────────────────


def test_a_request_names_one_exact_order_and_authorises_nothing(queue):
    req = _request()
    assert req["action"] == "place_order:XAUUSD:buy:0.5"
    assert req["state"] == "requested"
    assert [e["state"] for e in req["events"]] == ["requested"]
    with pytest.raises(AuthorityError, match="only an approved"):
        _spend(req["id"])


@pytest.mark.parametrize("bad", [{"quantity": "0"}, {"quantity": "-1"}, {"side": "hold"}, {"symbol": ""}])
def test_a_request_for_an_unreadable_order_is_refused(queue, bad):
    with pytest.raises(q.QueueRefusal) as refusal:
        _request(**bad)
    assert refusal.value.status_code == 422


def test_a_request_needs_a_reason(queue):
    with pytest.raises(q.QueueRefusal) as refusal:
        q.request_approval(requester="trader-1", symbol="XAUUSD", side="buy", quantity=1, reason="  ")
    assert refusal.value.gate == "reason_required"


# ── approve ────────────────────────────────────────────────────────────────


def test_the_requester_cannot_approve_their_own_request(queue):
    req = _request()
    spent_codes = []
    with pytest.raises(q.QueueRefusal) as refusal:
        q.approve(req["id"], approver="trader-1", verify_second_factor=lambda: spent_codes.append(1) or (True, ""))
    assert refusal.value.gate == "self_approval"
    assert spent_codes == [], "a request that cannot be approved must not burn the approver's TOTP code"
    assert q.get_request(req["id"])["state"] == "requested"


def test_the_store_refuses_self_approval_even_if_the_policy_layer_is_skipped(queue):
    req = _request()
    from persistence.live_order_approval_store import LiveOrderApprovalConflict

    with pytest.raises(LiveOrderApprovalConflict, match="cannot approve"):
        queue.approve(req["id"], approver="trader-1", ttl_seconds=900)


def test_approving_needs_a_fresh_second_factor(queue):
    req = _request()
    with pytest.raises(q.QueueRefusal) as refusal:
        q.approve(req["id"], approver="admin-2", verify_second_factor=lambda: (False, "second_factor_rejected"))
    assert refusal.value.gate == "fresh_second_factor"
    assert q.get_request(req["id"])["state"] == "requested"


def test_a_second_person_approves_and_the_ledger_records_who(queue, clock):
    req = _request()
    view = q.approve(req["id"], approver="admin-2", note="checked size", verify_second_factor=_ok)
    assert view["state"] == "approved"
    assert view["decided_by"] == "admin-2"
    assert view["approval_expires_at"] == pytest.approx(clock.now + q.APPROVAL_TTL_SECONDS)
    approved = view["events"][-1]
    assert approved["state"] == "approved" and approved["detail"]["fresh_second_factor"] is True


def test_a_request_is_decided_once(queue):
    req = _approved()
    with pytest.raises(q.QueueRefusal) as refusal:
        q.approve(req["id"], approver="admin-3", verify_second_factor=_ok)
    assert refusal.value.status_code == 409
    with pytest.raises(q.QueueRefusal):
        q.reject(req["id"], actor="admin-3", note="too late")


def test_a_rejected_request_cannot_be_spent(queue):
    req = _request()
    q.reject(req["id"], actor="admin-2", note="size too large")
    assert q.get_request(req["id"])["state"] == "rejected"
    with pytest.raises(AuthorityError):
        _spend(req["id"])


# ── spend ──────────────────────────────────────────────────────────────────


def test_an_approved_request_lets_that_account_place_that_order_once(queue):
    req = _approved()
    record = _spend(req["id"])
    assert record["approver_id"] == "admin-2" and record["operator_id"] == "trader-1"
    spent = q.get_request(req["id"])
    assert spent["state"] == "spent"
    assert spent["events"][-1]["detail"]["outcome"] == "accepted"


def test_reuse_is_refused(queue):
    req = _approved()
    _spend(req["id"])
    with pytest.raises(AuthorityError, match="spent"):
        _spend(req["id"])


def test_two_concurrent_spends_cannot_both_pass(queue):
    req = _approved()
    results: list[str] = []

    def _go():
        try:
            _spend(req["id"])
            results.append("pass")
        except AuthorityError:
            results.append("refused")

    threads = [threading.Thread(target=_go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("pass") == 1, results


@pytest.mark.parametrize(
    "order",
    [
        {"quantity": 0.51},
        {"quantity": 5},
        {"side": "sell"},
        {"symbol": "EURUSD"},
    ],
)
def test_a_mismatched_order_is_refused_and_the_approval_is_spent(queue, order):
    req = _approved()
    with pytest.raises(AuthorityError, match="not this order"):
        _spend(req["id"], **order)
    after = q.get_request(req["id"])
    assert after["state"] == "spent"
    assert after["events"][-1]["detail"]["outcome"] == "refused"
    with pytest.raises(AuthorityError):
        _spend(req["id"])  # the matching order cannot use it afterwards either


def test_another_account_cannot_use_the_approval(queue):
    req = _approved()
    with pytest.raises(AuthorityError, match="different account"):
        _spend(req["id"], placer="trader-9")


def test_an_approval_expires(queue, clock):
    req = _approved()
    clock.now += q.APPROVAL_TTL_SECONDS + 1
    assert q.get_request(req["id"])["state"] == "expired"
    with pytest.raises(AuthorityError, match="expired"):
        _spend(req["id"])


def test_an_undecided_request_lapses(queue, clock):
    req = _request()
    clock.now += q.REQUEST_TTL_SECONDS + 1
    assert q.get_request(req["id"])["state"] == "expired"
    with pytest.raises(q.QueueRefusal) as refusal:
        q.approve(req["id"], approver="admin-2", verify_second_factor=_ok)
    assert refusal.value.status_code == 409


def test_the_requester_can_cancel_before_it_is_spent(queue):
    req = _approved()
    with pytest.raises(q.QueueRefusal):
        q.cancel(req["id"], actor="someone-else")
    q.cancel(req["id"], actor="trader-1")
    with pytest.raises(AuthorityError):
        _spend(req["id"])


# ── the switch and the ledger ──────────────────────────────────────────────


def test_the_queue_is_off_unless_switched_on(queue, monkeypatch):
    req = _approved()
    for value in ("", "off", "true", "ON "):
        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", value)
        expected = "on" if value.strip().lower() == "on" else "off"
        assert q.queue_mode() == expected
    monkeypatch.delenv("HOPEFX_LIVE_ORDER_APPROVALS")
    with pytest.raises(AuthorityError, match="switched off"):
        _spend(req["id"])
    with pytest.raises(q.QueueRefusal) as refusal:
        _request()
    assert refusal.value.status_code == 503


def test_an_unreadable_ledger_refuses_the_spend(queue, monkeypatch):
    req = _approved()

    def _broken(*a, **k):
        raise OSError("disk gone")

    monkeypatch.setattr(queue, "spend", _broken)
    with pytest.raises(AuthorityError, match="could not be read"):
        _spend(req["id"])


def test_the_ledger_survives_a_new_process(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
    path = tmp_path / "loa.sqlite3"
    q.set_store(DurableLiveOrderApprovalStore(path, clock=clock))
    try:
        req = _approved()
        q.set_store(DurableLiveOrderApprovalStore(path, clock=clock))  # a restarted worker
        assert q.get_request(req["id"])["state"] == "approved"
        _spend(req["id"])
        assert [e["state"] for e in q.get_request(req["id"])["events"]] == ["requested", "approved", "spent"]
    finally:
        q.set_store(None)


def test_memory_storage_is_refused(tmp_path):
    with pytest.raises(ValueError):
        DurableLiveOrderApprovalStore(":memory:")


# ── gate order on the order route (static: runs without the web stack) ────


def _gate_names_in_order() -> list[str]:
    tree = ast.parse((REPO / "api" / "trading.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "place_order_for_user":
            names = []
            for call in ast.walk(node):
                if (
                    isinstance(call, ast.Call)
                    and getattr(call.func, "id", None) == "_run_gate"
                    and len(call.args) >= 2
                    and isinstance(call.args[1], ast.Constant)
                ):
                    names.append((call.lineno, call.args[1].value))
            return [n for _line, n in sorted(names)]
    raise AssertionError("place_order_for_user not found")


def test_the_kill_switch_and_live_gates_run_before_the_approval_is_looked_at():
    names = _gate_names_in_order()
    assert "authority_ladder" in names
    approval = names.index("authority_ladder")
    for earlier in ("kill_switch", "trading_paused", "synthetic_data_source", "live_deployment_gates"):
        assert earlier in names, names
        assert names.index(earlier) < approval, names


# ── the route wiring (needs the web stack) ──────────────────────────────────


@pytest.fixture
def trading(monkeypatch, queue):
    pytest.importorskip("fastapi")
    from api import trading as module

    monkeypatch.setenv("BROKER_TYPE", "live")
    return module


def _user(sub="trader-1"):
    return SimpleNamespace(sub=sub, role="trader", two_factor_verified=True)


def test_the_route_spends_an_approved_request_once(trading):
    from fastapi import HTTPException

    req = _approved()
    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=0.5, approval_request_id=req["id"])
    assert trading._check_authority_ladder(_user(), order) is None
    with pytest.raises(HTTPException) as again:
        trading._check_authority_ladder(_user(), order)
    assert again.value.status_code == 403


def test_the_route_refuses_a_token_and_a_request_together(trading):
    from fastapi import HTTPException

    req = _approved()
    order = trading.OrderRequest(
        symbol="XAUUSD", side="buy", quantity=0.5, approval_request_id=req["id"], approval_token="tok"
    )
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_user(), order)
    assert "not both" in str(refusal.value.detail)
    assert q.get_request(req["id"])["state"] == "approved", "a refused ambiguous order must not spend the approval"


def test_an_unproved_session_does_not_spend_the_request(trading):
    from fastapi import HTTPException

    req = _approved()
    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=0.5, approval_request_id=req["id"])
    with pytest.raises(HTTPException):
        trading._check_authority_ladder(SimpleNamespace(sub="trader-1", two_factor_verified=False), order)
    assert q.get_request(req["id"])["state"] == "approved"


@pytest.mark.asyncio
async def test_a_tripped_kill_switch_refuses_before_the_approval_is_spent(trading, monkeypatch):
    from fastapi import HTTPException

    req = _approved()

    async def _live(_user_id):
        return True

    def _killed():
        raise HTTPException(status_code=503, detail="kill switch active")

    monkeypatch.setattr(trading, "_account_is_live", _live)
    monkeypatch.setattr(trading, "_check_subscription_gate", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_kill_switch", _killed)
    monkeypatch.setattr(trading, "_record_refusal", lambda *a, **k: "decision-1")
    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=0.5, approval_request_id=req["id"])
    with pytest.raises(HTTPException) as refusal:
        await trading.place_order_for_user(order, _user(), idempotency_key=None, source="rest")
    assert refusal.value.status_code == 503
    assert q.get_request(req["id"])["state"] == "approved"


@pytest.mark.asyncio
async def test_failing_live_deployment_gates_refuse_before_the_approval_is_spent(trading, monkeypatch):
    from fastapi import HTTPException

    req = _approved()

    async def _live(_user_id):
        return True

    def _gates(**_k):
        raise HTTPException(status_code=503, detail="Live trading blocked — Sharpe gate not cleared.")

    monkeypatch.setattr(trading, "_account_is_live", _live)
    monkeypatch.setattr(trading, "_check_subscription_gate", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)
    monkeypatch.setattr(trading, "_check_trading_paused", lambda: None)
    monkeypatch.setattr(trading, "_check_synthetic_data_source", lambda **k: None)
    monkeypatch.setattr(trading, "_check_live_deployment_gates", _gates)
    monkeypatch.setattr(trading, "_record_refusal", lambda *a, **k: "decision-1")
    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=0.5, approval_request_id=req["id"])
    with pytest.raises(HTTPException) as refusal:
        await trading.place_order_for_user(order, _user(), idempotency_key=None, source="rest")
    assert "Sharpe gate" in str(refusal.value.detail)
    assert q.get_request(req["id"])["state"] == "approved"
