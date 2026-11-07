"""AI Core: model discovery, its cache, the department directory, and the cache panel.

Each vendor is asked for its live model list through a stubbed `discovery`, so no
test reaches a network. The checks pin what an operator sees: an unknown provider
is a 404 rather than an empty list, a repeat question inside the TTL is answered
from memory, a failing directory degrades to an empty list rather than a 500, and
an absent response cache says it is absent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import ai_core
from api.auth import TokenPayload, get_current_user


def _client(role: str = "superadmin") -> TestClient:
    app = FastAPI()
    app.include_router(ai_core.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-super", role=role)
    return TestClient(app)


class _Models:
    """Stands in for `VendorModels`: the endpoint only needs `as_dict`."""

    def __init__(self, provider: str) -> None:
        self.provider = provider

    def as_dict(self) -> dict[str, object]:
        return {"provider": self.provider, "models": [f"{self.provider}-model"]}


@pytest.fixture
def fresh_cache(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[float, object]]:
    store: dict[str, tuple[float, object]] = {}
    monkeypatch.setattr(ai_core, "_discovery_cache", store)
    return store


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch):
    """A fixed two-vendor world, and a record of every live fetch."""
    from ai.gateway import discovery, vendors

    monkeypatch.setattr(vendors, "OPENAI_COMPATIBLE", ["alpha"])
    monkeypatch.setattr(discovery, "LOCAL_PROVIDER", "local")
    fetches: list[str] = []

    def list_models(name: str, **_: object) -> _Models:
        if name not in {"alpha", "local"}:
            raise KeyError(name)
        fetches.append(name)
        return _Models(name)

    monkeypatch.setattr(discovery, "list_models", list_models)
    return fetches


class TestModelDiscovery:
    def test_an_unknown_provider_is_a_not_found_not_an_empty_list(self, fresh_cache, providers):
        response = _client().get("/api/ai-core/models", params={"provider": "nope"})
        assert response.status_code == 404
        assert "unknown provider" in response.json()["detail"]

    def test_one_named_provider_is_asked_once(self, fresh_cache, providers):
        response = _client().get("/api/ai-core/models", params={"provider": "alpha"})
        assert response.status_code == 200
        assert providers == ["alpha"]
        assert "alpha-model" in response.text

    def test_all_providers_are_asked_when_none_is_named(self, fresh_cache, providers):
        response = _client().get("/api/ai-core/models")
        assert response.status_code == 200
        assert sorted(providers) == ["alpha", "local"]
        assert "alpha-model" in response.text and "local-model" in response.text

    def test_a_repeat_inside_the_ttl_is_served_from_memory(self, fresh_cache, providers):
        client = _client()
        client.get("/api/ai-core/models", params={"provider": "alpha"})
        client.get("/api/ai-core/models", params={"provider": "alpha"})
        assert providers == ["alpha"]  # one live fetch, the second answered from memory

    def test_an_expired_entry_is_fetched_again(self, fresh_cache, providers, monkeypatch):
        client = _client()
        client.get("/api/ai-core/models", params={"provider": "alpha"})
        # Age the cached entry past the TTL, as if a minute had passed.
        stamp, value = fresh_cache["alpha"]
        fresh_cache["alpha"] = (stamp - ai_core._DISCOVERY_TTL_S - 1, value)
        client.get("/api/ai-core/models", params={"provider": "alpha"})
        assert providers == ["alpha", "alpha"]

    def test_discovery_is_refused_below_super_admin(self, fresh_cache, providers):
        assert _client("admin").get("/api/ai-core/models").status_code == 403
        assert providers == []  # no vendor was contacted for a refused caller


class TestDepartmentDirectory:
    def test_the_directory_reports_declared_and_implemented_actions(self):
        body = _client().get("/api/ai-core/departments").json()
        assert body["actions_implemented"] <= body["actions_declared"]
        assert isinstance(body["departments"], list)
        assert body["permissions_version"]

    def test_only_the_departments_that_run_are_drawable(self):
        """Owner answer (a), at the surface: nine tiles, not eighteen names.

        The set is re-derived from the handlers here rather than compared with
        `running_departments()`, so the route is measured against the definition
        instead of against the function it calls.
        """
        from ai.departments import DEPARTMENTS

        body = _client().get("/api/ai-core/departments").json()
        expected = sorted(
            key for key, dept in DEPARTMENTS.items() if dept.actions and all(a.handler for a in dept.actions)
        )
        assert set(body["drawable"]) == set(expected)
        # Order follows the directory, so a page can render the two lists side by side.
        assert body["drawable"] == [row["key"] for row in body["departments"] if row["state"] == "running"]
        assert "assistant" in body["drawable"]
        # A department written as "draft-only" and one with no handlers at all
        # are both absent, and for different reasons.
        assert "design" not in body["drawable"]
        assert "social_comms" not in body["drawable"]
        listed = {row["key"] for row in body["departments"]}
        assert listed > set(body["drawable"]), "the list must still say what is not drawable"

    def test_a_failing_directory_degrades_rather_than_failing_the_page(self, monkeypatch):
        from ai import departments

        def broken():
            raise RuntimeError("registry unavailable")

        monkeypatch.setattr(departments, "directory", broken)
        response = _client().get("/api/ai-core/departments")
        assert response.status_code == 200
        body = response.json()
        assert body["departments"] == []
        assert body["drawable"] == []
        assert body["permissions_version"] == ""


class TestResponseCachePanel:
    def test_no_installed_cache_says_so_and_claims_no_hits(self, monkeypatch):
        monkeypatch.setattr(ai_core, "shared_cache", lambda: None)
        body = _client().get("/api/ai-core/cache").json()
        assert body["enabled"] is False
        assert body["hits"] == 0 and body["hit_rate"] == 0.0
        assert "every call reaches a provider" in body["detail"]

    def test_an_installed_cache_reports_its_own_stats(self, monkeypatch):
        cache = SimpleNamespace(stats=lambda: {"entries": 3, "hits": 7, "misses": 2, "hit_rate": 0.78})
        monkeypatch.setattr(ai_core, "shared_cache", lambda: cache)
        body = _client().get("/api/ai-core/cache").json()
        assert body == {"enabled": True, "entries": 3, "hits": 7, "misses": 2, "hit_rate": 0.78}
