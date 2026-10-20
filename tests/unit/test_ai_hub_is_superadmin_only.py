# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The AI Hub is Super Admin only — enforced on the server, not by hiding a menu.

Owner decision, 2026-10-18 (recorded in docs/ai/AI_HUB_DECISIONS.md as D5):
the AI Hub is reachable by the Super Admin alone. Traders and ordinary users
must not see, discover, enter, or use it. The audit (§4.3–4.4) requires the
refusal to be enforced on the API and event surfaces, not only in navigation.

The Hub's presence reads two endpoints of the AI Core router:

* ``GET /api/ai-core/capabilities/app`` — the platform's route table, as the
  AI sees it. The presence overlay's whole surface.
* ``GET /api/ai-core/telemetry`` — host and neural-engine readings the presence
  animates from.

Both were admin-gated. An admin could read the Hub's inputs while the UI hid
the Hub from them — the defect shape `hopefx-dead-controls` describes: a
control that exists and is never the thing that decides. These tests pin the
server refusal, and that the other AI Core pages stay where they were.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.ai_core import router
from api.auth import TokenPayload, get_current_user

HUB_PATHS = [
    "/api/ai-core/capabilities/app",
    "/api/ai-core/telemetry",
]

# Everything below Super Admin, including admin. `require_role` is rank-based,
# so an "admin" gate would admit a superadmin; the reverse must not hold.
REFUSED_ROLES = ["starter", "user", "trader", "admin"]


def _client(role: str, sub: str = "op-user") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clean_gateway_state():
    from ai.gateway import audit, budget

    audit.reset_for_testing()
    budget.reset_for_testing()
    yield
    audit.reset_for_testing()
    budget.reset_for_testing()


@pytest.mark.parametrize("path", HUB_PATHS)
@pytest.mark.parametrize("role", REFUSED_ROLES)
def test_hub_surface_refuses_everyone_but_superadmin(path: str, role: str) -> None:
    response = _client(role).get(path)
    assert response.status_code == 403, (path, role, response.text[:200])


@pytest.mark.parametrize("path", HUB_PATHS)
def test_hub_surface_admits_superadmin(path: str) -> None:
    response = _client("superadmin", sub="owner").get(path)
    assert response.status_code == 200, (path, response.text[:200])


@pytest.mark.parametrize("path", HUB_PATHS)
def test_hub_surface_refuses_anonymous_callers(path: str) -> None:
    app = FastAPI()
    app.include_router(router)
    # No dependency override: the real authentication dependency runs and must
    # refuse a request that carries no credentials.
    response = TestClient(app).get(path)
    assert response.status_code in (401, 403), (path, response.status_code)


def test_admin_is_refused_the_whole_ai_core() -> None:
    """AI Core is Super Admin only (owner, 2026-10-20), not just the Hub surface.

    The Hub's destinations now live inside AI Core, so no AI Core read may remain
    open to an Admin.
    """
    client = _client("admin")
    for path in ("/api/ai-core/summary", "/api/ai-core/capabilities", "/api/ai-core/chain"):
        assert client.get(path).status_code == 403, path


def test_trader_still_refused_on_other_admin_pages() -> None:
    """Refusing the Hub must not have loosened anything else."""
    client = _client("trader", sub="op-trader")
    for path in ("/api/ai-core/summary", "/api/ai-core/chain"):
        assert client.get(path).status_code == 403, path


def test_a_role_ranked_above_superadmin_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The exact-role check is not redundant with the rank check.

    Today Super Admin is the top rank, so ``require_role`` alone would refuse
    everyone else. If a role is ever ranked above it, rank would admit that role
    to the Hub; the exact-role check must still refuse it.
    """
    from api import auth

    monkeypatch.setitem(auth._ROLE_RANK, "owner", auth._ROLE_RANK["superadmin"] + 1)
    client = _client("owner", sub="op-owner")
    for path in HUB_PATHS:
        assert client.get(path).status_code == 403, path
