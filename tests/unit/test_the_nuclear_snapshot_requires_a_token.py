# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_the_nuclear_snapshot_requires_a_token.py
========================================================
The page that reads this route found the hole.

`/nuclear` was measured reporting ``NUCLEAR WS: LIVE`` while every message it
received was thrown away, so the HTTP fallback beside it — ``GET
/api/nuclear/snapshot``, the endpoint the frontend is meant to poll when the
socket is unusable — was checked by hand. Without any ``Authorization`` header
it answered **200** with::

    {"type": "nuclear_chart_update", "ts": …, "price": {"bid": 2649.85, "ask": 2650.15,
     "mid": 2650.0, "source": "cached"}, "bars": {"1m": [], "5m": [], "1h": []},
     "nuclear": {"severity": 0, "action": "normal", "explanation": …,
                 "decision_trace": [...]}}

This deployment's own quote, its nuclear level, and the trading-impact reading —
served to anyone who asks.

The route was not an oversight in the router; it was pinned as *deliberate* in
`tests/unit/test_api_endpoint_doc_is_generated.py`, in the list of routes allowed
to be open, with the justification "aggregate sentiment score, no user data".
That is the failure mode S-31 named in the other direction: the doc did not
over-state auth, it **under-stated what the route returns**, and an
under-statement is what makes removing a gate look reasonable.

The fallback's only consumer is a signed-in dashboard, so it now asks for the
same role as its sibling `/status`:

    _user: TokenPayload = Depends(require_role("trader"))
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# The canonical test secret used across the suite.
_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret
os.environ.setdefault("SECURITY_JWT_SECRET", _SECRET)

_REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [pytest.mark.unit]


def _token(role: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": f"test-{role}",
            "role": role,
            "exp": now + 3600,
            "iat": now,
            "type": "access",
        },
        # Sign with the secret the route will verify against, read now. The
        # setdefault above only fills an empty environment; when another test
        # in the same process has already set a different secret, signing with
        # the module constant made both valid-token tests read "Invalid token"
        # depending on which files shared the shard.
        _live_secret(),
        algorithm="HS256",
    )


def _live_secret() -> str:
    from auth.jwt import _get_secret

    return _get_secret()


def _client() -> TestClient:
    from api.nuclear import router

    app = FastAPI()
    app.include_router(router, prefix="/api/nuclear")
    return TestClient(app, raise_server_exceptions=False)


def test_the_snapshot_is_refused_without_a_token():
    """The measurement, as a regression: no header, no state."""
    response = _client().get("/api/nuclear/snapshot")

    # No credentials at all is get_current_user's 401; a role refusal would be 403.
    assert response.status_code == 401, (
        f"/api/nuclear/snapshot answered {response.status_code} without a token — "
        "it serves this deployment's quote, nuclear level and decision trace"
    )
    body = response.text
    # Belt and braces: whatever the status code, none of the state may be in the body.
    assert "decision_trace" not in body
    assert "bid" not in body


def test_a_trader_gets_the_snapshot():
    """The gate is a role gate, not a wall: the fallback still works for its consumer."""
    response = _client().get(
        "/api/nuclear/snapshot",
        headers={"Authorization": f"Bearer {_token('trader')}"},
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    # Either a real snapshot, or the engine's own honest "unavailable" answer.
    assert payload.get("type") == "nuclear_chart_update" or payload.get("status") == "unavailable"


def test_an_under_privileged_role_is_refused():
    response = _client().get(
        "/api/nuclear/snapshot",
        headers={"Authorization": f"Bearer {_token('viewer')}"},
    )

    # A valid token whose role ranks below trader: authenticated, then refused by the role gate.
    assert response.status_code == 403, response.text
    assert "Role 'trader' required" in response.json()["detail"]


def test_the_gate_is_declared_on_the_route_itself():
    """A source assertion, so deleting the dependency fails here and not in production.

    The doc generator reads dependencies; a route that loses its gate would be
    re-documented as open, and the pin in the other test would have to be edited
    to let it through — which is the moment someone notices.
    """
    source = (_REPO_ROOT / "api" / "nuclear.py").read_text(encoding="utf-8")
    # Decorator + signature only: the docstring above the body names the gate too, and a
    # sentence about a gate is not a gate.
    signature = source.split('"/snapshot"', 1)[1].split('"""', 1)[0]
    assert 'require_role("trader")' in signature, (
        "GET /api/nuclear/snapshot no longer declares a role gate — it served live "
        "price and nuclear state without one (see this module's docstring)"
    )
