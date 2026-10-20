from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core import router
from api.auth import TokenPayload, get_current_user


def _client(role: str = "superadmin") -> TestClient:  # AI Core is Super Admin only (owner decision 2026-10-20)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-super", role=role)
    return TestClient(app)


def test_defensive_intelligence_contract_is_live_and_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai import telemetry
    from ai.hub import capabilities

    monkeypatch.setattr(
        telemetry,
        "snapshot",
        lambda **_: {
            "host": {"cpu": {"value": 12.0}},
            "agents": {},
            "security": {},
            "neural_engine": {"reachable": True},
            "unmeasured": {"gpu": "probe unavailable"},
        },
    )
    monkeypatch.setattr(
        capabilities,
        "coverage",
        lambda: {
            "total": 2,
            "live": 1,
            "staged": 1,
            "planned": 0,
            "verified": 1,
            "checked": 2,
            "discrepancies": [],
            "readiness_measured": 1,
            "readiness_unknown_reachability": 1,
        },
    )
    monkeypatch.setattr(
        capabilities,
        "readiness_report",
        lambda: {
            "detector.sequence": {
                "declared_state": "staged",
                "implementation": "pass",
                "production_reachability": "unknown",
            },
        },
    )

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["status"] in {"measured", "degraded", "unmeasured"}
    assert body["evidence"]["source"] == "ai-core-live-read-surface"
    assert body["unmeasured"]
    assert all(item["reason"] for item in body["unmeasured"])
    assert body["detectors"][0]["status"] == "unmeasured"
    assert body["capabilities"]["verified"] == 1
    assert body["agent"]["external_execution"] == "refused"
    assert "prompt" not in str(body).lower()


def test_defensive_intelligence_is_refused_below_admin() -> None:
    response = _client("trader").get("/api/ai-core/defensive-intelligence")
    assert response.status_code == 403


def test_new_route_has_a_declared_policy_row() -> None:
    assert policy.capability_for("ai_core_defensive_intelligence") is not None
    assert policy.capability_for("ai_core_defensive_intelligence").tier == policy.VIEW
