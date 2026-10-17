from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core import router
from api.auth import TokenPayload, get_current_user


def _client(role: str = "admin") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role=role)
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


def test_a_registry_that_did_not_answer_is_not_a_registry_of_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """The panel printed `0 / 0 registry checks resolved` when the registry was unreadable.

    `coverage.get(field, 0)` turned a failed read into a measured zero — the same defect F-225
    closed on `/superadmin/overview`. A count nobody measured must be `null` and carry a reason.
    """
    from ai import telemetry
    from ai.hub import capabilities

    monkeypatch.setattr(telemetry, "snapshot", lambda **_: {"unmeasured": {}})

    def _down():
        raise RuntimeError("registry unavailable")

    monkeypatch.setattr(capabilities, "coverage", _down)
    monkeypatch.setattr(capabilities, "readiness_report", lambda: {})

    body = _client().get("/api/ai-core/defensive-intelligence").json()

    for field in ("total", "verified", "checked", "readiness_measured", "readiness_unknown_reachability"):
        assert body["capabilities"][field] is None, (
            f"capabilities.{field} is {body['capabilities'][field]!r} after a failed registry read"
        )
        assert any(item["metric"] == f"capabilities.{field}" for item in body["unmeasured"]), (
            f"capabilities.{field} is absent without a reason"
        )
    assert body["status"] == "unmeasured"


def test_the_execution_boundary_is_a_policy_value_not_a_literal() -> None:
    """The component used to print a hardcoded `Refused`.

    This pins the producer side: the payload must state the policy in a field the UI can read, and
    the value must match the tool policy rather than being chosen to look reassuring.
    """
    from ai import telemetry
    from ai.hub import capabilities

    from unittest import mock

    with (
        mock.patch.object(telemetry, "snapshot", lambda **_: {"unmeasured": {}}),
        mock.patch.object(
            capabilities,
            "coverage",
            lambda: {
                "total": 1,
                "live": 1,
                "staged": 0,
                "planned": 0,
                "verified": 1,
                "checked": 1,
                "discrepancies": [],
                "readiness_measured": 1,
                "readiness_unknown_reachability": 0,
            },
        ),
        mock.patch.object(capabilities, "readiness_report", lambda: {}),
    ):
        body = _client().get("/api/ai-core/defensive-intelligence").json()

    assert body["agent"]["external_execution"] == "refused"
    assert body["agent"]["tools"], "the refusal must be accompanied by the tools it refuses to execute"


def test_the_capability_matrix_is_openable_and_is_the_registrys_own() -> None:
    """`agent_capability_matrix()` existed and was reachable from tests only.

    A policy nobody can open cannot be inspected. The route must return the registry's rows
    unchanged — a second hand-maintained copy would drift from the one the tool bus enforces —
    and it must refuse a caller below admin like every other AI Core read surface.
    """
    from ai.departments import agent_capability_matrix

    body = _client().get("/api/ai-core/capabilities/matrix").json()

    assert body["measured"] is True
    assert body["total"] == len(body["rows"])
    assert body["rows"] == agent_capability_matrix(), "the route must not reshape the registry's rows"
    assert {"agent", "department", "capability", "implemented", "denial_reason"} <= set(body["rows"][0])

    refused = _client("trader").get("/api/ai-core/capabilities/matrix")
    assert refused.status_code == 403
