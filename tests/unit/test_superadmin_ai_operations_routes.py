"""Route tests for ``api/superadmin/ai_operations.py``.

The router is the Super Admin review surface for AI tool permissions and
recovery decisions. The module previously had no test importing it:
``tests/unit/test_ai_operations.py`` covers ``core.ai_operations``, a different
module with a similar name, so this file's coverage stayed at 0%.

These tests pin three properties:

* only the superadmin role reaches any route;
* a live-trading tool is never allowed through this review surface, even when
  the caller asks for approval;
* the recovery endpoints report unavailability honestly and never claim a
  repair was applied.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.superadmin import ai_operations
from api.superadmin._shared import require_superadmin_2fa

pytestmark = pytest.mark.unit


def _client(role: str | None) -> TestClient:
    app = FastAPI()
    app.include_router(ai_operations.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="owner", role=role)
    if role == "superadmin":
        # The routes depend on the 2FA gate, not on the bare role check. A
        # superadmin fixture must also carry the two-factor claim; overriding
        # only the role would reach a gate the routes no longer use.
        app.dependency_overrides[require_superadmin_2fa] = lambda: TokenPayload(
            sub="owner", role="superadmin", two_factor_verified=True
        )
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _no_audit_side_effects(monkeypatch):
    """Audit writes go to the shared store; the route tests only assert on responses."""
    monkeypatch.setattr(ai_operations, "_log_superadmin_action", lambda *a, **k: None)


# ── Role gate ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/superadmin/ai-operations/permissions", None),
        ("post", "/superadmin/ai-operations/permissions/review", {"tool_name": "market.read"}),
        ("post", "/superadmin/ai-operations/recovery/assess", None),
        ("get", "/superadmin/ai-operations/recovery/latest", None),
    ],
)
@pytest.mark.parametrize("role", ["trader", "admin", "viewer"])
def test_every_route_refuses_a_non_superadmin(method, path, body, role) -> None:
    client = _client(role)
    response = client.post(path, json=body) if body is not None else getattr(client, method)(path)
    assert response.status_code == 403


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/superadmin/ai-operations/permissions"),
        ("get", "/superadmin/ai-operations/recovery/latest"),
    ],
)
def test_an_anonymous_caller_is_refused(method, path) -> None:
    response = getattr(_client(None), method)(path)
    assert response.status_code in (401, 403)


# ── Permission listing and review ─────────────────────────────────────────────


def test_permissions_list_the_registered_tools_and_version() -> None:
    body = _client("superadmin").get("/superadmin/ai-operations/permissions").json()
    assert body["version"] == "permissions-2026-09-05"
    assert body["tools"] == sorted(["market.read", "paper.order", "live.order"])


def test_a_read_only_tool_is_allowed_on_review() -> None:
    body = (
        _client("superadmin")
        .post(
            "/superadmin/ai-operations/permissions/review",
            json={"tool_name": "market.read", "approved": True},
        )
        .json()
    )
    assert body["allowed"] is True
    assert body["permission_version"] == "permissions-2026-09-05"


def test_a_live_order_is_never_allowed_through_this_surface() -> None:
    """The safety boundary: live trading stays off, whatever the caller asks."""
    client = _client("superadmin")
    for payload in (
        {"tool_name": "live.order"},
        {"tool_name": "live.order", "approved": True},
        {"tool_name": "live.order", "approved": True, "live_mode": True},
    ):
        body = client.post("/superadmin/ai-operations/permissions/review", json=payload).json()
        assert body["allowed"] is False, payload
        assert body["reason_codes"], payload


def test_a_bare_approval_flag_does_not_authorise_a_live_order() -> None:
    """`approved=True` alone is not authority; only a registry-issued ref is."""
    body = (
        _client("superadmin")
        .post(
            "/superadmin/ai-operations/permissions/review",
            json={"tool_name": "live.order", "approved": True, "live_mode": True},
        )
        .json()
    )
    assert body["allowed"] is False
    assert "human_approval_required" in body["reason_codes"]


def test_paper_trading_is_allowed_without_live_approval() -> None:
    """Paper orders are not live trading; the live gate does not apply to them."""
    body = (
        _client("superadmin")
        .post(
            "/superadmin/ai-operations/permissions/review",
            json={"tool_name": "paper.order"},
        )
        .json()
    )
    assert body["allowed"] is True


def test_an_unregistered_tool_is_denied_with_a_reason() -> None:
    body = (
        _client("superadmin")
        .post(
            "/superadmin/ai-operations/permissions/review",
            json={"tool_name": "shell.exec"},
        )
        .json()
    )
    assert body == {
        "allowed": False,
        "reason_codes": ["tool_not_registered"],
        "permission_version": "permissions-2026-09-05",
    }


def test_an_empty_tool_name_is_rejected_by_validation() -> None:
    response = _client("superadmin").post(
        "/superadmin/ai-operations/permissions/review",
        json={"tool_name": ""},
    )
    assert response.status_code == 422


# ── Recovery endpoints ────────────────────────────────────────────────────────


def test_assess_reports_unavailable_when_the_healer_cannot_assess(monkeypatch) -> None:
    import security.self_healer as healer_module

    monkeypatch.setattr(healer_module, "get_healer", lambda: SimpleNamespace())
    response = _client("superadmin").post("/superadmin/ai-operations/recovery/assess")
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


def test_assess_returns_the_healer_decision_without_applying_a_repair(monkeypatch) -> None:
    import security.self_healer as healer_module

    class _Healer:
        async def run_ai_recovery_assessment(self, operator):
            assert operator == "operator-assessment"
            return {"decision": {"action": "observe"}, "repair_applied": False}

    monkeypatch.setattr(healer_module, "get_healer", lambda: _Healer())
    body = _client("superadmin").post("/superadmin/ai-operations/recovery/assess").json()
    assert body["decision"]["action"] == "observe"
    assert body["repair_applied"] is False


def test_latest_report_is_assessment_only(monkeypatch) -> None:
    import security.self_healer as healer_module

    class _Healer:
        def get_last_diagnostic_report(self):
            return {"overall": "degraded"}

    monkeypatch.setattr(healer_module, "get_healer", lambda: _Healer())
    body = _client("superadmin").get("/superadmin/ai-operations/recovery/latest").json()
    assert body == {
        "report": {"overall": "degraded"},
        "repair_applied": False,
        "execution_mode": "assessment_only",
    }
