# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The superadmin routes for live-order approvals and engine standing limits, over HTTP.

The policy and store layers have their own tests (``test_live_order_approval_queue.py``,
``test_engine_standing_limits.py``). These drive each route through FastAPI with a real
durable store on a temporary file, so the contract a caller sees is pinned:

* who may call: superadmin with a proved second factor; anonymous is 401, a lower role or an
  unproved session is 403, and nothing changes in the store;
* the second person approves with a fresh TOTP; the requester or proposer cannot;
* a refusal from the queue reaches the caller with its gate and status, never as success;
* every decision is written to the superadmin audit chain.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

APPROVALS = "/api/superadmin/trading/live-order-approvals"
APPROVAL_ONE = "/api/superadmin/trading/live-order-approvals/{request_id}"
APPROVAL_APPROVE = "/api/superadmin/trading/live-order-approvals/{request_id}/approve"
APPROVAL_REJECT = "/api/superadmin/trading/live-order-approvals/{request_id}/reject"
LIMITS = "/api/superadmin/trading/engine-limits"
LIMIT_APPROVE = "/api/superadmin/trading/engine-limits/{proposal_id}/approve"
LIMIT_REJECT = "/api/superadmin/trading/engine-limits/{proposal_id}/reject"
LIMIT_WITHDRAW = "/api/superadmin/trading/engine-limits/{proposal_id}/withdraw"
LIMIT_REVOKE = "/api/superadmin/trading/engine-limits/{proposal_id}/revoke"


def _user(sub: str = "admin-2", role: str = "superadmin", two_factor: bool = True):
    from api.auth import TokenPayload

    return TokenPayload(sub=sub, role=role, two_factor_verified=two_factor)


@pytest.fixture
def env(tmp_path, monkeypatch):
    from ai.authority import engine_limits as el
    from ai.authority import live_order_queue as q
    from api.superadmin import engine_limits as limits_routes
    from api.superadmin import live_order_approvals as approval_routes
    from core import step_up
    from persistence.engine_limit_store import DurableEngineLimitStore
    from persistence.live_order_approval_store import DurableLiveOrderApprovalStore

    monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
    monkeypatch.delenv("HOPEFX_SOLO_OWNER_APPROVALS", raising=False)
    q.set_store(DurableLiveOrderApprovalStore(tmp_path / "loa.sqlite3"))
    el.set_store(DurableEngineLimitStore(tmp_path / "limits.sqlite3"))

    totp = {"ok": True, "calls": 0}

    def _factor(user_ref, code):
        totp["calls"] += 1
        return (totp["ok"], "verified" if totp["ok"] else "code rejected")

    monkeypatch.setattr(step_up, "_default_second_factor", _factor)

    audit: list[tuple[str, str]] = []

    def _log(user, action, detail=""):
        audit.append((str(getattr(user, "sub", user)), action))
        return True

    monkeypatch.setattr(approval_routes, "_log_superadmin_action", _log)
    monkeypatch.setattr(limits_routes, "_log_superadmin_action", _log)

    app = FastAPI()
    app.include_router(approval_routes.router, prefix="/api/superadmin")
    app.include_router(limits_routes.router, prefix="/api/superadmin")
    yield SimpleNamespace(app=app, q=q, el=el, totp=totp, audit=audit)
    q.set_store(None)
    el.set_store(None)


def _client(env, user=None) -> TestClient:
    from api.auth import get_current_user

    env.app.dependency_overrides.pop(get_current_user, None)
    if user is not None:
        env.app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(env.app)


def _request(env, requester="trader-1"):
    return env.q.request_approval(requester=requester, symbol="XAUUSD", side="buy", quantity="0.5", reason="hedge")


def _proposal(env, proposer="alice"):
    return env.el.propose(
        proposer=proposer,
        strategy="signal_engine",
        symbols=["XAUUSD"],
        max_order_quantity="1",
        max_open_quantity="2",
        max_daily_loss="500",
        ttl_hours=24,
        reason="first live week",
    )


# ── who may call ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", APPROVALS),
        ("get", APPROVAL_ONE.format(request_id="some-id")),
        ("post", APPROVAL_APPROVE.format(request_id="some-id")),
        ("post", APPROVAL_REJECT.format(request_id="some-id")),
        ("get", LIMITS),
        ("post", LIMITS),
        ("post", LIMIT_APPROVE.format(proposal_id="some-id")),
        ("post", LIMIT_REJECT.format(proposal_id="some-id")),
        ("post", LIMIT_WITHDRAW.format(proposal_id="some-id")),
        ("post", LIMIT_REVOKE.format(proposal_id="some-id")),
    ],
)
def test_anonymous_is_refused_on_every_route(env, method, path):
    client = _client(env)
    r = client.get(path) if method == "get" else client.post(path, json={})
    assert r.status_code == 401


@pytest.mark.parametrize("user", [_user(role="trader"), _user(role="admin"), _user(two_factor=False)])
def test_a_lower_role_or_an_unproved_session_cannot_approve(env, user):
    req = _request(env)
    r = _client(env, user).post(APPROVAL_APPROVE.format(request_id=req["id"]), json={"totp_code": "123456"})
    assert r.status_code == 403
    assert env.q.get_request(req["id"])["state"] == "requested"
    assert env.totp["calls"] == 0
    assert env.audit == []


# ── live-order approvals ────────────────────────────────────────────────────


def test_the_queue_lists_and_shows_one_request(env):
    req = _request(env)
    client = _client(env, _user())
    listed = client.get(APPROVALS)
    assert listed.status_code == 200
    body = listed.json()
    assert body["awaiting_decision"] == 1
    assert [r["id"] for r in body["requests"]] == [req["id"]]
    assert all("recorded_state" not in r for r in body["requests"])

    one = client.get(APPROVAL_ONE.format(request_id=req["id"]))
    assert one.status_code == 200
    assert one.json()["action"] == "place_order:XAUUSD:buy:0.5"
    assert client.get(APPROVAL_ONE.format(request_id="no-such-request")).status_code == 404


def test_a_second_person_approves_with_a_fresh_totp_and_it_is_audited(env):
    req = _request(env)
    r = _client(env, _user("admin-2")).post(APPROVAL_APPROVE.format(request_id=req["id"]), json={"totp_code": "123456"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "approved"
    assert r.json()["audited"] is True
    assert env.totp["calls"] == 1
    assert env.audit == [("admin-2", "trading.live_order_approval.approved")]


def test_the_requester_cannot_approve_their_own_request_over_http(env):
    req = _request(env, requester="admin-2")
    r = _client(env, _user("admin-2")).post(APPROVAL_APPROVE.format(request_id=req["id"]), json={"totp_code": "123456"})
    assert r.status_code == 403
    assert r.json()["detail"]["gate"] == "self_approval"
    assert env.q.get_request(req["id"])["state"] == "requested"
    assert env.totp["calls"] == 0, "a request that cannot be approved must not burn the TOTP code"
    assert env.audit == []


def test_a_rejected_totp_does_not_approve(env):
    env.totp["ok"] = False
    req = _request(env)
    r = _client(env, _user("admin-2")).post(APPROVAL_APPROVE.format(request_id=req["id"]), json={"totp_code": "000000"})
    assert r.status_code >= 400
    assert r.json()["detail"]["gate"] == "fresh_second_factor"
    assert env.q.get_request(req["id"])["state"] == "requested"
    assert env.audit == []


def test_a_request_can_be_rejected_with_a_reason(env):
    req = _request(env)
    client = _client(env, _user("admin-2"))
    assert client.post(APPROVAL_REJECT.format(request_id=req["id"]), json={"note": ""}).status_code == 422
    r = client.post(APPROVAL_REJECT.format(request_id=req["id"]), json={"note": "not this week"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "rejected"
    assert env.audit == [("admin-2", "trading.live_order_approval.rejected")]


def test_the_queue_switched_off_is_refused_not_empty(env, monkeypatch):
    monkeypatch.delenv("HOPEFX_LIVE_ORDER_APPROVALS", raising=False)
    req_id = "any-id"
    r = _client(env, _user()).post(APPROVAL_APPROVE.format(request_id=req_id), json={"totp_code": "123456"})
    assert r.status_code >= 400
    assert env.audit == []


# ── engine standing limits ─────────────────────────────────────────────────


def test_limits_are_proposed_listed_and_approved_by_a_second_admin(env):
    alice = _client(env, _user("alice"))
    proposed = alice.post(
        LIMITS,
        json={
            "strategy": "signal_engine",
            "symbols": ["XAUUSD"],
            "max_order_quantity": "1",
            "max_open_quantity": "2",
            "max_daily_loss": "500",
            "ttl_hours": 24,
            "reason": "first live week",
        },
    )
    assert proposed.status_code == 200, proposed.text
    pid = proposed.json()["id"]
    assert proposed.json()["state"] == "proposed"

    listed = alice.get(LIMITS)
    assert listed.status_code == 200
    assert listed.json()["solo_owner_approvals"] == "off"
    assert listed.json()["in_force"] == []

    own = alice.post(LIMIT_APPROVE.format(proposal_id=pid), json={"totp_code": "123456"})
    assert own.status_code == 403
    assert own.json()["detail"]["gate"] == "self_approval"
    assert env.totp["calls"] == 0

    bob = _client(env, _user("bob")).post(LIMIT_APPROVE.format(proposal_id=pid), json={"totp_code": "123456"})
    assert bob.status_code == 200, bob.text
    assert bob.json()["state"] == "approved"
    assert [p["id"] for p in _client(env, _user("alice")).get(LIMITS).json()["in_force"]] == [pid]
    assert ("bob", "trading.engine_limits.approved") in env.audit


def test_inconsistent_caps_are_refused_with_their_gate(env):
    r = _client(env, _user("alice")).post(
        LIMITS,
        json={
            "strategy": "signal_engine",
            "symbols": ["XAUUSD"],
            "max_order_quantity": "5",
            "max_open_quantity": "2",
            "max_daily_loss": "500",
            "ttl_hours": 24,
            "reason": "typo",
        },
    )
    assert r.status_code == 422
    assert r.json()["detail"]["gate"] == "caps_inconsistent"
    assert env.el.list_proposals() == []


def test_only_the_proposer_withdraws(env):
    view = _proposal(env, proposer="alice")
    other = _client(env, _user("bob")).post(LIMIT_WITHDRAW.format(proposal_id=view["id"]))
    assert other.status_code >= 400
    assert env.el.get_proposal(view["id"])["state"] == "proposed"
    mine = _client(env, _user("alice")).post(LIMIT_WITHDRAW.format(proposal_id=view["id"]))
    assert mine.status_code == 200, mine.text
    assert mine.json()["state"] == "withdrawn"
    assert env.audit == [("alice", "trading.engine_limits.withdrawn")]


def test_a_proposal_is_rejected_by_another_admin(env):
    view = _proposal(env, proposer="alice")
    r = _client(env, _user("bob")).post(LIMIT_REJECT.format(proposal_id=view["id"]), json={"note": "too large"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "rejected"


def test_limits_in_force_are_revoked_at_once(env):
    view = _proposal(env, proposer="alice")
    env.el.approve(view["id"], approver="bob", verify_second_factor=lambda: (True, "ok"))
    r = _client(env, _user("alice")).post(
        LIMIT_REVOKE.format(proposal_id=view["id"]), json={"note": "pausing the engine"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "revoked"
    assert env.el.get_proposal(view["id"])["state"] == "revoked"
    again = _client(env, _user("alice")).post(LIMIT_REVOKE.format(proposal_id=view["id"]), json={"note": "twice"})
    assert again.status_code >= 400
