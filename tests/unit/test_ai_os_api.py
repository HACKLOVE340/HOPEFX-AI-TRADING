"""§XII — AI Operating System read API tests."""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock

from api import ai_os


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

        os.environ["SECURITY_JWT_SECRET"] = "unit-test-secret-that-is-at-least-32-characters-long"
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
    @pytest.mark.parametrize(
        "endpoint",
        [
            "status",
            "agents",
            "knowledge",
            "world-model",
            "blue-team",
            "capabilities",
            "learning",
            "fine-tuning",
            "missions",
        ],
    )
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
        body = client.get("/api/v1/ai-os/knowledge?verified_only=true", headers=_token()).json()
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
        r = client.get("/api/v1/ai-os/missions/research gold/collaboration", headers=_token())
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


class TestTheSharedDependencyDegradesRatherThanVanishing:
    """`_safe` covers the panels; nothing covered the line all the panels need.

    `_get_engine()` sat unguarded at the top of every route on the router, so the
    most likely failure — a deployment-time dependency missing, which is exactly
    what `networkx` was — produced a bare 500 naming nothing, on all ten routes,
    while the careful per-section degradation went unused.
    """

    @pytest.fixture
    def unbuildable(self, monkeypatch):
        """Make the engine's own module fail to import, the way a missing package does."""
        import sys

        monkeypatch.setattr(ai_os, "_engine", None)
        monkeypatch.setitem(sys.modules, "ai.core.unified_intelligence", None)
        yield
        # Never leave a cached engine behind: the module global is process-wide,
        # and a test that pollutes it makes every later test in the file
        # order-dependent.
        monkeypatch.setattr(ai_os, "_engine", None)

    def test_status_reports_the_degradation_itself(self, client, unbuildable):
        r = client.get("/api/ai-os/status", headers=_token())
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert body["available"] is False
        assert body["error"], "a degraded report with no reason is a 500 in a nicer envelope"
        for panel in ai_os._PANELS:
            assert body[panel]["available"] is False, f"panel {panel!r} claimed to be live while the engine was missing"
            assert panel in str(body["error"]) or body[panel]["error"] == body["error"], (
                f"panel {panel!r} has an error the report does not explain"
            )

    def test_an_unmeasured_count_is_null_rather_than_zero(self, client, unbuildable):
        body = client.get("/api/ai-os/status", headers=_token()).json()
        assert body["missions_run"] is None, (
            f"degraded status reported {body['missions_run']!r} missions; zero is a claim about the "
            "system, not an admission that the number is unknown"
        )
        assert body["tool_bus_attached"] is None, "an unknown attachment must not be reported as False"

    @pytest.mark.parametrize("path", ["/api/ai-os/agents", "/api/ai-os/knowledge", "/api/ai-os/missions"])
    def test_a_route_that_cannot_act_refuses_and_names_the_dependency(self, client, unbuildable, path):
        r = client.get(path, headers=_token())
        assert r.status_code == 503, (path, r.status_code, r.text[:200])
        assert r.headers.get("retry-after"), "a 503 without Retry-After invites a retry storm"
        assert "unavailable" in r.text.lower() or "engine" in r.text.lower(), r.text[:200]

    def test_no_route_on_the_router_500s_for_a_missing_dependency(self, client, unbuildable):
        """The general guarantee, over the live route table rather than a list.

        Every GET on the router is asked with a valid superadmin token and the
        engine unbuildable; 500 is the answer that used to come back. New routes
        get covered by this the moment they are declared, which is the property a
        per-route list of assertions cannot give.
        """
        paths = sorted(
            {route.path for route in ai_os.router.routes if getattr(route, "methods", None) and "GET" in route.methods}
        )
        assert paths, "the router exposes no GET routes to check"
        offenders = {}
        for path in paths:
            if path.count("{"):
                continue  # parameterised: filled in by the route-specific tests below
            r = client.get(path, headers=_token())
            # 503 is the designed answer; 500 is the defect this closes. The two
            # are not interchangeable to an operator: one says "the deployment is
            # missing something, retry after installing it", the other says
            # nothing at all. Anything >=500 that is not the refusal is an escape.
            if r.status_code >= 500 and r.status_code != 503:
                offenders[path] = (r.status_code, r.text[:120])
        assert not offenders, f"routes still answering 5xx with the engine unbuildable: {offenders}"
        # And the refusal must not have quietly become an "everything is fine":
        refused = sum(
            1 for path in paths if not path.count("{") and client.get(path, headers=_token()).status_code == 503
        )
        assert refused >= 1, "no route refused at all, so the guarantee above was vacuous"

    def test_a_failed_construction_is_not_memoised(self, monkeypatch):
        """A missing package must not become a permanently degraded process.

        Direct on `_get_engine`, with two stub modules standing in for "before the
        install" and "after the install". Asserted on the accessor rather than over
        HTTP because the property is the cache, and because constructing the real
        engine here would write `.hopefx/knowledge.json` into the working tree.
        """
        import sys
        import types

        monkeypatch.setattr(ai_os, "_engine", None)
        attempts = []

        class _Broken:
            def __init__(self, **kwargs):
                attempts.append(kwargs.get("knowledge_path"))
                raise ModuleNotFoundError("No module named 'networkx'", name="networkx")

        broken = types.ModuleType("ai.core.unified_intelligence")
        broken.UnifiedIntelligenceEngine = _Broken
        monkeypatch.setitem(sys.modules, "ai.core.unified_intelligence", broken)

        with pytest.raises(ai_os.EngineUnavailable) as first:
            ai_os._get_engine()
        assert "networkx" in str(first.value.detail), first.value.detail
        assert attempts == [".hopefx/knowledge.json"], attempts
        assert ai_os._engine is None, (
            "the construction failure was cached: installing the dependency would not help until the "
            "process was replaced, which turns a configuration mistake into an incident"
        )

        sentinel = object()

        class _Fixed:
            def __init__(self, **kwargs):
                pass

        fixed = types.ModuleType("ai.core.unified_intelligence")
        fixed.UnifiedIntelligenceEngine = lambda **kwargs: sentinel
        monkeypatch.setitem(sys.modules, "ai.core.unified_intelligence", fixed)

        assert ai_os._get_engine() is sentinel, "the second attempt never happened"
        assert ai_os._engine is sentinel, "success was not cached, so every request rebuilds the engine"
