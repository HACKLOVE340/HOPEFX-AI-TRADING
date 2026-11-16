"""§XII — AI Operating System read API tests."""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock

import api.ai_os as ai_os


#: Registering every router takes ~2s; doing it per test made this file
#: take 78s. The app holds no per-test state — the engine is patched
#: separately — so one app for the module is correct.
_APP: FastAPI | None = None


@pytest.fixture(scope="module")
def app():
    """A FastAPI app with every router, auth enforced for real."""
    global _APP
    if _APP is None:
        import os
        os.environ["SECURITY_JWT_SECRET"] = (
            "unit-test-secret-that-is-at-least-32-characters-long"
        )
        from core.router_registry import register_routers

        application = FastAPI()
        register_routers(application, MagicMock())
        _APP = application
    return _APP


@pytest.fixture(scope="module")
def client(app):
    return TestClient(app)


def _token(role: str = "superadmin") -> dict[str, str]:
    secret = "unit-test-secret-that-is-at-least-32-characters-long"
    now = int(time.time())
    payload = {
        "sub": f"{role}@hopefx.io",
        "user_id": f"{role}@hopefx.io",
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + 3600,
    }
    return {"Authorization": f"Bearer {jwt.encode(payload, secret, algorithm='HS256')}"}


@pytest.fixture(autouse=True)
def fresh_engine(monkeypatch, tmp_path):
    """Each test gets its own engine so knowledge does not leak between them.

    Patches the singleton rather than the accessor, so the real caching
    logic in `_get_engine` is still what the tests exercise.
    """
    from ai.core.unified_intelligence import UnifiedIntelligenceEngine

    monkeypatch.setattr(
        ai_os,
        "_engine",
        UnifiedIntelligenceEngine(knowledge_path=str(tmp_path / "knowledge.json")),
    )
    yield


class TestAuth:
    @pytest.mark.parametrize("endpoint", [
        "status", "agents", "knowledge", "world-model",
        "blue-team", "capabilities", "learning", "fine-tuning", "missions",
    ])
    def test_requires_authentication(self, client, endpoint):
        assert client.get(f"/api/v1/ai-os/{endpoint}").status_code == 401

    def test_trader_role_is_forbidden(self, client):
        """Cross-operator content is not readable by a trader."""
        r = client.get("/api/v1/ai-os/status", headers=_token("trader"))
        assert r.status_code == 403

    def test_admin_role_is_forbidden(self, client):
        r = client.get("/api/v1/ai-os/status", headers=_token("admin"))
        assert r.status_code == 403

    def test_superadmin_allowed(self, client):
        assert client.get("/api/v1/ai-os/status", headers=_token()).status_code == 200


class TestEndpoints:
    def test_status_shape(self, client):
        r = client.get("/api/v1/ai-os/status", headers=_token())
        body = r.json()
        assert body["available"] is True
        assert body["missions_run"] == 0
        assert "summary" in body
        assert "world_issues" in body

    def test_status_reports_tool_bus_absent_honestly(self, client):
        body = client.get("/api/v1/ai-os/status", headers=_token()).json()
        assert body["tool_bus_attached"] is False

    def test_agents_lists_eight(self, client):
        body = client.get("/api/v1/ai-os/agents", headers=_token()).json()
        assert body["count"] == 8
        assert len(body["agents"]) == 8
        assert body["execution_authority"] == ["orchestrator"]

    def test_agents_carry_department(self, client):
        body = client.get("/api/v1/ai-os/agents", headers=_token()).json()
        by_role = {a["role"]: a["department"] for a in body["agents"]}
        assert by_role["security"] == "redteam"
        assert by_role["verification"] is None

    def test_knowledge_empty_at_start(self, client):
        body = client.get("/api/v1/ai-os/knowledge", headers=_token()).json()
        assert body["stats"]["node_count"] == 0
        assert body["nodes"] == []

    def test_knowledge_after_mission(self, client):
        engine = ai_os._get_engine()
        engine.run_mission("research risk limits", "findings")
        body = client.get("/api/v1/ai-os/knowledge", headers=_token()).json()
        assert body["stats"]["node_count"] > 0

    def test_knowledge_verified_filter(self, client):
        engine = ai_os._get_engine()
        engine.knowledge.add_node("v", "knowledge", "verified", "c", verified=True)
        engine.knowledge.add_node("u", "knowledge", "unverified", "c", verified=False)
        body = client.get(
            "/api/v1/ai-os/knowledge?verified_only=true", headers=_token()
        ).json()
        assert [n["node_id"] for n in body["nodes"]] == ["v"]

    def test_knowledge_limit_respected(self, client):
        engine = ai_os._get_engine()
        for i in range(30):
            engine.knowledge.add_node(f"n{i}", "knowledge", "l", "c")
        body = client.get("/api/v1/ai-os/knowledge?limit=5", headers=_token()).json()
        assert len(body["nodes"]) == 5

    def test_missions_empty(self, client):
        body = client.get("/api/v1/ai-os/missions", headers=_token()).json()
        assert body["total"] == 0
        assert body["missions"] == []

    def test_missions_after_run(self, client):
        engine = ai_os._get_engine()
        engine.run_mission("research gold", "findings")
        body = client.get("/api/v1/ai-os/missions", headers=_token()).json()
        assert body["total"] == 1
        assert body["missions"][0]["mission"] == "research gold"

    def test_collaboration_for_mission(self, client):
        engine = ai_os._get_engine()
        engine.run_mission("research gold", "findings")
        r = client.get(
            "/api/v1/ai-os/missions/research gold/collaboration", headers=_token()
        )
        assert r.status_code == 200
        body = r.json()
        assert body["counts"]["total"] > 0
        assert body["counts"]["challenges"] == 1

    def test_collaboration_missing_mission_404(self, client):
        r = client.get("/api/v1/ai-os/missions/nope/collaboration", headers=_token())
        assert r.status_code == 404

    def test_world_model_disables_live_trading(self, client):
        body = client.get("/api/v1/ai-os/world-model", headers=_token()).json()
        caps = {c["name"]: c["available"] for c in body["capabilities"]}
        assert caps["live_trading"] is False
        assert caps["model_training"] is False

    def test_blue_team_shape(self, client):
        body = client.get("/api/v1/ai-os/blue-team", headers=_token()).json()
        for key in ("coverage", "controls", "remediations", "surface"):
            assert key in body

    def test_capabilities_not_available_at_boot(self, client):
        body = client.get("/api/v1/ai-os/capabilities", headers=_token()).json()
        # Everything the engine declares is PROTOTYPED — nothing is granted
        assert body["report"]["available"] == []

    def test_learning_stats(self, client):
        engine = ai_os._get_engine()
        engine.run_mission("research gold", "findings")
        body = client.get("/api/v1/ai-os/learning", headers=_token()).json()
        assert body["stats"]["outcomes"] == 1

    def test_fine_tuning_gates_exposed(self, client):
        body = client.get("/api/v1/ai-os/fine-tuning", headers=_token()).json()
        assert body["jobs"] == []
        assert body["gates"]["min_accuracy"] == 0.7
        assert "owner approval" in body["note"]


class TestEngineSingleton:
    def test_engine_reused(self, monkeypatch):
        monkeypatch.setattr(ai_os, "_engine", None)
        e1 = ai_os._get_engine()
        e2 = ai_os._get_engine()
        assert e1 is e2

    def test_engine_is_the_patched_one(self):
        e1 = ai_os._get_engine()
        assert e1 is ai_os._engine

    def test_section_failure_degrades_independently(self):
        def boom():
            raise RuntimeError("subsystem down")

        out = ai_os._safe("thing", boom)
        assert out["available"] is False
        assert "subsystem down" in out["error"]

    def test_section_success_passes_through(self):
        assert ai_os._safe("thing", lambda: {"ok": 1}) == {"ok": 1}
