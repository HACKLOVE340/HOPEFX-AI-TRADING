# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Operator memory persists across process-cache loss without crossing owners."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.memory import governance, store, tiers
from ai.memory.operator_sql_backend import SqlOperatorMemoryBackend
from database.models import OperatorMemoryEntry, OperatorMemoryProposal

pytestmark = pytest.mark.unit


@pytest.fixture
def durable_memory():
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    OperatorMemoryEntry.__table__.create(engine)
    OperatorMemoryProposal.__table__.create(engine)
    backend = SqlOperatorMemoryBackend(sessionmaker(bind=engine))
    store.reset_for_testing()
    governance.reset_for_testing()
    tiers.reset_for_testing()
    tiers.set_backend(backend)
    yield backend
    governance.reset_for_testing()
    tiers.reset_for_testing()
    store.reset_for_testing()
    engine.dispose()


def _restart(backend: SqlOperatorMemoryBackend) -> None:
    """Drop process caches while retaining the database, as a restart would."""
    governance.reset_for_testing()
    tiers.reset_for_testing()
    tiers.set_backend(backend)


def test_session_project_and_approved_long_term_survive_restart(durable_memory):
    tiers.remember(
        "session",
        operator="alice",
        session_id="alice:tab-a",
        kind="user_message",
        value="session",
        source="test",
    )
    tiers.remember("project", operator="alice", kind="task", value="project", source="test")
    tiers._remember_approved_long_term(
        operator="alice",
        kind="fact",
        value="approved",
        source="test",
        approved_by="alice",
        approved_at="test",
    )

    _restart(durable_memory)

    assert [row["value"] for row in tiers.recall("session", operator="alice")] == ["session"]
    assert [row["value"] for row in tiers.recall("project", operator="alice")] == ["project"]
    assert [row["value"] for row in tiers.recall("long_term", operator="alice")] == ["approved"]


def test_working_memory_never_survives_restart(durable_memory):
    tiers.remember("working", operator="alice", kind="scratch", value="mid-turn", source="test")
    _restart(durable_memory)
    assert tiers.recall("working", operator="alice") == []


def test_session_clear_deletes_only_that_session_from_durable_storage(durable_memory):
    for session_id in ("alice:tab-a", "alice:tab-b"):
        tiers.remember(
            "session",
            operator="alice",
            session_id=session_id,
            kind="user_message",
            value=session_id,
            source="test",
        )
    _restart(durable_memory)

    tiers.end_session("alice", session_id="alice:tab-a")
    _restart(durable_memory)

    rows = tiers.recall("session", operator="alice")
    assert [row["session_id"] for row in rows] == ["alice:tab-b"]


def test_correction_after_restart_is_durable(durable_memory):
    entry = tiers.remember("project", operator="alice", kind="fact", value="old", source="test")
    _restart(durable_memory)

    corrected = governance.correct(entry["id"], operator="alice", value="new", by="alice")
    assert corrected is not None
    _restart(durable_memory)

    stored = tiers.find(entry["id"], operator="alice")
    assert stored is not None
    assert stored["value"] == "new"
    assert stored["corrected_from"] == "old"


def test_forget_deletes_durable_operator_rows_and_not_another_owner(durable_memory):
    tiers.remember("project", operator="alice", kind="fact", value="alice", source="test")
    tiers.remember("project", operator="bob", kind="fact", value="bob", source="test")
    _restart(durable_memory)

    result = governance.forget(operator="alice")
    assert result.complete is True
    assert result.durable_rows == 1
    _restart(durable_memory)

    assert tiers.recall("project", operator="alice") == []
    assert [row["value"] for row in tiers.recall("project", operator="bob")] == ["bob"]


def test_memory_ids_do_not_repeat_after_process_cache_reset(durable_memory):
    first = tiers.remember("project", operator="alice", kind="fact", value=1, source="test")
    _restart(durable_memory)
    second = tiers.remember("project", operator="alice", kind="fact", value=2, source="test")
    assert first["id"] != second["id"]


def test_pending_long_term_proposal_survives_restart_and_approves_once(durable_memory):
    proposal = governance.propose_long_term(
        operator="alice",
        kind="fact",
        value="remember this",
        source="test",
    )
    _restart(durable_memory)

    pending = governance.pending_long_term(operator="alice")
    assert [row["id"] for row in pending] == [proposal["id"]]
    assert governance.approve_long_term(proposal["id"], by="alice") is True

    _restart(durable_memory)
    assert governance.pending_long_term(operator="alice") == []
    remembered = tiers.recall("long_term", operator="alice")
    assert [row["value"] for row in remembered] == ["remember this"]
    assert remembered[0]["proposal_id"] == proposal["id"]
    assert governance.approve_long_term(proposal["id"], by="alice") is False


def test_rejected_proposal_stays_rejected_after_restart(durable_memory):
    proposal = governance.propose_long_term(
        operator="alice",
        kind="fact",
        value="do not keep",
        source="test",
    )
    _restart(durable_memory)

    assert governance.reject_long_term(proposal["id"], by="alice") is True
    _restart(durable_memory)
    assert governance.pending_long_term(operator="alice") == []
    assert tiers.recall("long_term", operator="alice") == []


def test_forget_removes_pending_durable_proposals(durable_memory):
    governance.propose_long_term(
        operator="alice",
        kind="fact",
        value="pending",
        source="test",
    )
    _restart(durable_memory)

    result = governance.forget(operator="alice")
    assert result.complete is True
    assert result.durable_rows == 1
    _restart(durable_memory)
    assert governance.pending_long_term(operator="alice") == []


def test_other_worker_correction_overrides_a_warm_cache(durable_memory):
    entry = tiers.remember("project", operator="alice", kind="fact", value="old", source="test")
    corrected = {**entry, "value": "new", "corrected_from": "old", "corrected_by": "alice"}
    durable_memory.update_entry(corrected)
    assert tiers.find(entry["id"], operator="alice")["value"] == "new"
    assert tiers.recall("project", operator="alice")[0]["corrected_from"] == "old"


def test_other_worker_deletion_cannot_return_from_a_warm_cache(durable_memory):
    entry = tiers.remember("project", operator="alice", kind="fact", value="alice", source="test")
    tiers.remember("project", operator="bob", kind="fact", value="bob", source="test")
    durable_memory.delete_operator(operator="alice")
    assert tiers.find(entry["id"], operator="alice") is None
    assert tiers.recall("project", operator="alice") == []
    assert tiers.recall("project", operator="bob")[0]["value"] == "bob"


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_other_worker_resolved_proposal_does_not_remain_pending(durable_memory, decision):
    proposal = governance.propose_long_term(
        operator="alice", kind="fact", value="fact", source="test"
    )
    if decision == "approve":
        assert (
            durable_memory.approve_proposal(
                proposal_id=proposal["id"], operator="alice", approved_at="test"
            )
            is not None
        )
    else:
        assert durable_memory.reject_proposal(proposal_id=proposal["id"], operator="alice")
    assert governance.pending_long_term(operator="alice") == []


def test_other_worker_session_cleanup_is_visible_without_restart(durable_memory):
    for session in ("a", "b"):
        tiers.remember(
            "session",
            operator="alice",
            session_id=session,
            kind="message",
            value=session,
            source="test",
        )
    durable_memory.delete_scope(operator="alice", tiers=("session",), session_id="a")
    assert [row["value"] for row in tiers.recall("session", operator="alice")] == ["b"]


def test_durable_read_outage_never_reports_stale_or_empty_success(durable_memory, monkeypatch):
    entry = tiers.remember("project", operator="alice", kind="fact", value="old", source="test")

    def unavailable(**kwargs):
        raise ConnectionError("test database outage")

    monkeypatch.setattr(durable_memory, "read_entries", unavailable)
    monkeypatch.setattr(durable_memory, "find_entry", unavailable)
    with pytest.raises(RuntimeError, match="durable memory read unavailable"):
        governance.review(operator="alice")
    with pytest.raises(RuntimeError, match="durable memory lookup unavailable"):
        tiers.find(entry["id"], operator="alice")


def test_stale_worker_cannot_claim_it_rejected_an_approved_fact(durable_memory):
    proposal = governance.propose_long_term(
        operator="alice", kind="fact", value="fact", source="test"
    )
    assert (
        durable_memory.approve_proposal(
            proposal_id=proposal["id"], operator="alice", approved_at="test"
        )
        is not None
    )
    assert governance.reject_long_term(proposal["id"], by="alice") is False
    assert tiers.recall("long_term", operator="alice")[0]["value"] == "fact"


def test_http_memory_outage_is_unavailable_not_empty_or_missing(durable_memory, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import ai_memory
    from api.auth import TokenPayload, get_current_user

    entry = tiers.remember("project", operator="alice", kind="fact", value="old", source="test")

    def unavailable(**kwargs):
        raise ConnectionError("database endpoint must not appear in response")

    monkeypatch.setattr(durable_memory, "read_entries", unavailable)
    monkeypatch.setattr(durable_memory, "find_entry", unavailable)
    app = FastAPI()
    app.include_router(ai_memory.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="starter")
    with TestClient(app, raise_server_exceptions=False) as client:
        for response in (
            client.get("/api/ai-memory"),
            client.patch(f'/api/ai-memory/{entry["id"]}', json={"value": "new"}),
        ):
            assert response.status_code == 503
            assert "database endpoint" not in response.text


def test_both_chat_routes_persist_owned_sessions_across_cache_restart(durable_memory, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import ai_memory, brain, chat
    from api.auth import TokenPayload, get_current_user

    monkeypatch.setattr(brain, "_detect_llm_backend", lambda: (None, None))
    monkeypatch.setattr(brain, "_keyless_chat_reply", lambda message: f"offline:{message}")
    app = FastAPI()
    for router in (chat.router, brain.router, ai_memory.router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="admin")
    with TestClient(app) as client:
        assert (
            client.post("/api/chat", json={"message": "alice chat", "session_id": "a"}).status_code
            == 200
        )
        assert (
            client.post(
                "/api/brain/chat", json={"message": "alice brain", "session_id": "b"}
            ).status_code
            == 200
        )
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="bob", role="admin")
        assert (
            client.post("/api/chat", json={"message": "bob chat", "session_id": "a"}).status_code
            == 200
        )
        _restart(durable_memory)
        chat._agents.clear()
        brain._reset_chat_agents_for_test()
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="admin")
        response = client.get("/api/ai-memory")
        assert response.status_code == 200
        memory = response.json()["tiers"]
        assert memory["working"] == []
        assert {row["session_id"] for row in memory["session"]} == {"alice:a", "alice:b"}
        assert len(memory["session"]) == 4
        assert all(
            row["source"].startswith(("api.chat", "api.brain.chat")) for row in memory["session"]
        )
        assert client.delete("/api/chat/history", params={"session_id": "a"}).status_code == 200
        _restart(durable_memory)
        assert {
            row["session_id"] for row in client.get("/api/ai-memory").json()["tiers"]["session"]
        } == {"alice:b"}
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="bob", role="admin")
        assert len(client.get("/api/ai-memory").json()["tiers"]["session"]) == 2
