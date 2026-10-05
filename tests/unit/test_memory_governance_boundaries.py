"""Memory decisions stay owner-scoped and corrections pass the secret guard."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.guardrails.output import GuardrailViolation, register_known_secret, reset_known_secrets
from ai.memory import governance, tiers
from api import ai_memory
from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean():
    governance.reset_for_testing()
    tiers.reset_for_testing()
    yield
    governance.reset_for_testing()
    tiers.reset_for_testing()
    reset_known_secrets()


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_other_operator_cannot_decide_proposal_over_http(action):
    proposal = governance.propose_long_term(
        operator="alice", kind="fact", value="gold", source="test"
    )
    app = FastAPI()
    app.include_router(ai_memory.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="bob", role="superadmin")
    with TestClient(app) as client:
        response = client.post(f'/api/ai-memory/long-term/{proposal["id"]}/{action}')
        assert response.status_code == 200
        assert response.json()[action + ("d" if action == "approve" else "ed")] is False
        assert len(governance.pending_long_term(operator="alice")) == 1
        assert not tiers.recall("long_term", operator="alice")
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(
            sub="alice", role="superadmin"
        )
        response = client.post(f'/api/ai-memory/long-term/{proposal["id"]}/{action}')
        assert response.json()[action + ("d" if action == "approve" else "ed")] is True


def test_secret_correction_refused_without_mutating_record():
    register_known_secret("fixture", "memory-test-secret-123456")
    entry = tiers.remember("project", operator="alice", kind="note", value="safe", source="test")
    with pytest.raises(GuardrailViolation):
        governance.correct(
            entry["id"], operator="alice", value={"text": "memory-test-secret-123456"}, by="alice"
        )
    stored = tiers.find(entry["id"], operator="alice")
    assert stored["value"] == "safe"
    assert "corrected_at" not in stored


def test_secret_proposal_never_enters_pending_memory():
    register_known_secret("fixture", "memory-test-secret-123456")
    with pytest.raises(GuardrailViolation):
        governance.propose_long_term(
            operator="alice", kind="fact", value="memory-test-secret-123456", source="test"
        )
    assert governance.pending_long_term(operator="alice") == []


def test_failed_storage_does_not_consume_approved_proposal(monkeypatch):
    proposal = governance.propose_long_term(
        operator="alice", kind="fact", value="safe", source="test"
    )

    def fail(*args, **kwargs):
        raise RuntimeError("store unavailable")

    monkeypatch.setattr(tiers, "remember", fail)
    with pytest.raises(RuntimeError):
        governance.approve_long_term(proposal["id"], by="alice")
    assert len(governance.pending_long_term(operator="alice")) == 1


@pytest.mark.parametrize("role", ["starter", "user", "trader", "admin", "superadmin"])
def test_memory_routes_accept_valid_authenticated_roles(role):
    app = FastAPI()
    app.include_router(ai_memory.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role=role)
    with TestClient(app) as client:
        response = client.get("/api/ai-memory")
        assert response.status_code == 200
        assert response.json()["operator"] == "alice"


def test_memory_routes_reject_unauthenticated_and_unknown_roles():
    app = FastAPI()
    app.include_router(ai_memory.router)
    with TestClient(app) as client:
        assert client.get("/api/ai-memory").status_code in (401, 403)
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(
            sub="alice", role="unknown"
        )
        assert client.get("/api/ai-memory").status_code == 403


def test_http_correction_guard_does_not_echo_secret():
    register_known_secret("fixture", "memory-test-secret-123456")
    entry = tiers.remember("project", operator="alice", kind="note", value="safe", source="test")
    app = FastAPI()
    app.include_router(ai_memory.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="starter")
    with TestClient(app) as client:
        response = client.patch(
            f"/api/ai-memory/{entry['id']}", json={"value": "memory-test-secret-123456"}
        )
        assert response.status_code == 422
        assert "memory-test-secret-123456" not in response.text
        assert tiers.find(entry["id"], operator="alice")["value"] == "safe"


def test_concurrent_approvals_store_once():
    from concurrent.futures import ThreadPoolExecutor

    proposal = governance.propose_long_term(
        operator="alice", kind="fact", value="safe", source="test"
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: governance.approve_long_term(proposal["id"], by="alice"), range(12))
        )
    assert sum(results) == 1
    assert len(tiers.recall("long_term", operator="alice")) == 1
    assert governance.pending_long_term(operator="alice") == []
