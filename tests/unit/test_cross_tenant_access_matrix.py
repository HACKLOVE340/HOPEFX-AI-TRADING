# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""User B can never read or change user A's orders, positions, balance, memory, chat or jobs.

The route matrix (``test_route_authorization_matrix.py``) proves WHO may call a
route. It cannot prove WHOSE data the route then serves: every route below
accepts both users, and the question is whether an id, a list or a session label
reaches across the account boundary. Each family here is driven over HTTP, with
real signed tokens through the real auth dependency, by two users:

* A creates the resource through the platform's own code path;
* B lists, reads and mutates it by A's id, and must get A's data nowhere and
  change none of it — while A, as the control, still sees and owns it.

A refusal is 404 wherever the module chose 404 for "not yours" (it does not
confirm the id exists); the assertions accept any non-2xx for B's mutations and
then check that A's resource is untouched, because the state is what matters.

Replay sessions and stress-test jobs are in
``test_replay_sessions_are_owner_scoped.py``, with the fix that made them owned.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scripts import route_auth_matrix as matrix_tool

pytestmark = pytest.mark.unit

ALICE, BOB = "tenant-alice", "tenant-bob"


@pytest.fixture(autouse=True)
def _signing_secret(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "cross-tenant-matrix-secret-min-32-chars!!")  # pragma: allowlist secret
    monkeypatch.setenv("APP_ENV", "test")


def _as(sub: str, role: str = "trader") -> dict[str, str]:
    return matrix_tool.bearer(role, sub=sub)


def _client(*routers) -> TestClient:
    app = FastAPI()
    for router in routers:
        app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def no_revocation_store():
    """The probe tokens carry a jti; the revocation store is unreachable in a test process."""
    with matrix_tool.probe_environment(FastAPI()):
        yield


# ── orders, positions, balance ───────────────────────────────────────────────


@pytest.fixture
def trading(monkeypatch, no_revocation_store):
    import api.trading as trading_mod
    from brokers.paper_trading import PaperTradingBroker
    from core.account_registry import reset_account_registry
    from core.app_state import app_state as real_state

    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("INITIAL_BALANCE", "50000")
    feed = SimpleNamespace(get_last_price=lambda symbol: SimpleNamespace(bid=2000, ask=2000, timestamp=time.time()))
    monkeypatch.setattr(real_state, "price_engine", feed)
    reset_account_registry()

    class _State:
        broker = PaperTradingBroker(user_id="shared-engine", namespace="cross-tenant-shared-engine")
        db_session_factory = None
        risk_manager = None
        compliance_manager = None

    monkeypatch.setattr(trading_mod, "app_state", _State())
    yield trading_mod
    reset_account_registry()


async def _alice_buys(trading, qty: float = 2.0):
    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=qty)
    return await trading._route_to_broker(order, ALICE)


def _ids(rows, field):
    return {str(r.get(field)) for r in rows if isinstance(r, dict) and r.get(field) is not None}


@pytest.mark.asyncio
async def test_bob_cannot_see_or_touch_alices_orders_positions_or_balance(trading):
    client = _client(trading.router)
    bob_balance_before = client.get("/api/trading/balance", headers=_as(BOB)).json()

    await _alice_buys(trading)

    alice_orders = client.get("/api/trading/orders", headers=_as(ALICE)).json()["orders"]
    alice_positions = client.get("/api/trading/positions", headers=_as(ALICE)).json()
    assert alice_orders and alice_positions, "control: alice sees her own order and position"
    order_ids = _ids(alice_orders, "order_id")
    position_ids = _ids(alice_positions, "position_id") | _ids(alice_positions, "id")
    assert order_ids and position_ids

    # Reads: absent from every list, 404 by id.
    assert not order_ids & _ids(client.get("/api/trading/orders", headers=_as(BOB)).json()["orders"], "order_id")
    assert client.get("/api/trading/positions", headers=_as(BOB)).json() == []
    for order_id in order_ids:
        assert client.get(f"/api/trading/orders/{order_id}", headers=_as(BOB)).status_code == 404

    # Mutations by alice's ids: refused, and nothing of hers moves.
    for order_id in order_ids:
        assert client.delete(f"/api/trading/orders/{order_id}", headers=_as(BOB)).status_code >= 400
    # Position refusals are the ownership answer itself ("Position not found in
    # your account"), not a validation error that any bad request would also get.
    for position_id in position_ids:
        assert client.delete(f"/api/trading/positions/{position_id}", headers=_as(BOB)).status_code == 404
        partial = client.post(
            f"/api/trading/positions/{position_id}/partial-close", json={"quantity": 1.0}, headers=_as(BOB)
        )
        assert partial.status_code == 404, partial.text
        modify = client.patch(f"/api/trading/positions/{position_id}", json={"stop_loss": 1.0}, headers=_as(BOB))
        assert modify.status_code == 404, modify.text
    # Bob's "close all" acts on bob's book only.
    client.delete("/api/trading/positions", headers=_as(BOB))

    after = client.get("/api/trading/positions", headers=_as(ALICE)).json()
    assert [p.get("quantity") for p in after] == [p.get("quantity") for p in alice_positions], (
        "bob's requests changed alice's position"
    )
    bob_balance_after = client.get("/api/trading/balance", headers=_as(BOB)).json()
    for field in ("balance", "equity"):
        assert bob_balance_after.get(field) == bob_balance_before.get(field), f"alice's trade moved bob's {field}"

    # control: the very requests bob was refused succeed for the owner
    for position_id in position_ids:
        assert (
            client.patch(
                f"/api/trading/positions/{position_id}", json={"stop_loss": 1.0}, headers=_as(ALICE)
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/trading/positions/{position_id}/partial-close", json={"quantity": 1.0}, headers=_as(ALICE)
            ).status_code
            == 200
        )


# ── AI memory ────────────────────────────────────────────────────────────────


@pytest.fixture
def memory(no_revocation_store):
    from ai.memory import governance, tiers
    from api import ai_memory

    governance.reset_for_testing()
    tiers.reset_for_testing()
    yield SimpleNamespace(governance=governance, tiers=tiers, client=_client(ai_memory.router))
    governance.reset_for_testing()
    tiers.reset_for_testing()


def test_bob_cannot_read_correct_decide_or_forget_alices_memory(memory):
    entry = memory.tiers.remember("project", operator=ALICE, kind="note", value="alice's thesis", source="test")
    proposal = memory.governance.propose_long_term(operator=ALICE, kind="fact", value="alice fact", source="test")
    client = memory.client

    assert entry["id"] in str(client.get("/api/ai-memory", headers=_as(ALICE)).json()), "control: alice sees it"
    bob_view = client.get("/api/ai-memory", headers=_as(BOB, "superadmin")).json()
    assert entry["id"] not in str(bob_view) and "alice's thesis" not in str(bob_view)
    assert client.get("/api/ai-memory/long-term/pending", headers=_as(BOB)).json()["pending"] == []

    response = client.patch(f"/api/ai-memory/{entry['id']}", json={"value": "bob was here"}, headers=_as(BOB))
    assert response.status_code == 404
    for action in ("approve", "reject"):
        response = client.post(f"/api/ai-memory/long-term/{proposal['id']}/{action}", headers=_as(BOB, "superadmin"))
        assert response.json()[action + ("d" if action == "approve" else "ed")] is False
    client.post("/api/ai-memory/forget", headers=_as(BOB))

    stored = memory.tiers.find(entry["id"], operator=ALICE)
    assert stored is not None and stored["value"] == "alice's thesis"
    assert len(memory.governance.pending_long_term(operator=ALICE)) == 1


# ── chat history ─────────────────────────────────────────────────────────────


class _Agent:
    def __init__(self):
        self._history = ["alice: my account number is 12345"]


def test_bob_cannot_clear_alices_chat_history_whatever_session_label_he_sends(monkeypatch, no_revocation_store):
    from api import brain, chat

    monkeypatch.setattr(chat, "_agents", {ALICE: _Agent(), f"{ALICE}:work": _Agent()})
    alice_conversation = object()
    brain._chat_conversations[(ALICE, "default")] = alice_conversation
    client = _client(chat.router, brain.router)
    try:
        labels = [None, "default", "work", ALICE, f"{ALICE}:work", "../" + ALICE, ""]
        for label in labels:
            params = {} if label is None else {"session_id": label}
            client.delete("/api/chat/history", params=params, headers=_as(BOB))
            client.delete("/api/brain/chat/history", params=params, headers=_as(BOB))

        assert set(chat._agents) == {ALICE, f"{ALICE}:work"}, "bob cleared one of alice's chat sessions"
        assert chat._agents[ALICE]._history, "bob emptied alice's chat history"
        assert brain._chat_conversations.get((ALICE, "default")) is alice_conversation

        # control: alice can clear her own
        assert client.delete("/api/chat/history", headers=_as(ALICE)).status_code == 200
        assert ALICE not in chat._agents
    finally:
        brain._chat_conversations.pop((ALICE, "default"), None)


def test_bob_cannot_read_rewind_branch_compact_or_clear_alices_stored_conversation(
    monkeypatch, tmp_path, no_revocation_store
):
    import sqlalchemy as sa
    from sqlalchemy.orm import sessionmaker

    from ai.assistant import transcripts
    from api import chat

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'chat.sqlite3'}")
    transcripts.create_tables(engine)
    store = transcripts.bind(sessionmaker(bind=engine))
    monkeypatch.setattr(chat, "_agent_heads", {})
    try:
        for label in ("", "work"):
            store.append_exchange(ALICE, label, "alice: my account number is 12345", "noted", meta={"mode": "model"})
            store.append_exchange(ALICE, label, "second", "answer", meta={"mode": "model"})
        alice_turn = store.path(ALICE, "work")["turns"][1]["id"]
        before = {label: store.tree(ALICE, label) for label in ("", "work")}
        client = _client(chat.router)
        for label in [None, "default", "work", ALICE, f"{ALICE}:work", "../" + ALICE, ""]:
            params = {} if label is None else {"session_id": label}
            got = client.get("/api/chat/conversation", params={**params, "tree": "true"}, headers=_as(BOB))
            assert got.status_code == 200 and "12345" not in got.text
            assert "12345" not in client.get("/api/chat/conversations", headers=_as(BOB)).text
            for op in ("rewind", "branch"):
                r = client.post(
                    f"/api/chat/conversation/{op}", json={**params, "turn_id": alice_turn}, headers=_as(BOB)
                )
                assert r.status_code == 404, (op, label, r.status_code)
            r = client.post("/api/chat/conversation/compact", json={**params, "keep_last": 0}, headers=_as(BOB))
            assert r.status_code == 404
            client.delete("/api/chat/history", params=params, headers=_as(BOB))
        assert {label: store.tree(ALICE, label) for label in ("", "work")} == before
        assert store.get(ALICE, "work")["head_turn_id"] == before["work"][-1]["id"]
    finally:
        monkeypatch.setattr(transcripts, "_STORE", None)
        engine.dispose()


# ── jobs: backtest runs ──────────────────────────────────────────────────────


def test_bob_cannot_read_alices_backtest_or_walk_forward_result(monkeypatch, no_revocation_store):
    from api import backtesting

    run = {"run_id": "run-alice-1", "owner": ALICE, "user_id": ALICE, "status": "completed"}
    monkeypatch.setattr(backtesting, "_results", {"run-alice-1": dict(run)}, raising=False)
    monkeypatch.setattr(backtesting, "_wf_results", {"run-alice-1": dict(run)}, raising=False)
    monkeypatch.setattr(backtesting, "_wf_results_loaded", True, raising=False)
    client = _client(backtesting.router)

    # control: the owner is served, so the 404s below are about ownership, not a missing record
    assert client.get("/api/backtesting/walk-forward/run-alice-1", headers=_as(ALICE)).status_code == 200
    assert client.get("/api/backtesting/results/run-alice-1", headers=_as(BOB)).status_code == 404
    assert client.get("/api/backtesting/walk-forward/run-alice-1", headers=_as(BOB)).status_code == 404
