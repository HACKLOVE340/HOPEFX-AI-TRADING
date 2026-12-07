"""Mobile-issued tokens cannot place orders -- deliberately (Codex P1, PR #434).

``MobileAPIServer._generate_token`` signs only ``sub``/``exp``/``iat``. The order
route verifies through ``auth.jwt.decode_access_token`` (``jti``, ``type``,
``iss``, ``aud``, revocation) and then requires role >= trader, so such a token
is refused there. That is kept, not loosened:

* it is not a regression of the D1 change: every other authenticated mobile
  route (``_verify_token``) already required ``type == "access"``, which these
  tokens never carried -- on origin/main too -- so a mobile-issued token has
  never authenticated any mobile route;
* the mounted app is built with no ``db``, so ``/auth/register`` and
  ``/auth/login`` answer 503 and issue nothing in the deployed configuration;
* the mobile user store has no role. Minting ``role: trader`` for a
  self-registered mobile account would be a privilege decision for the owner,
  not a compatibility fix.

Orders from mobile use a token from the canonical issuer (``/api/auth/login``),
which carries the canonical claims and the user's real role.
"""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

SECRET = "mobile-issued-token-test-secret-at-least-32-chars"  # pragma: allowlist secret
ORDER = {"symbol": "XAUUSD", "side": "BUY", "order_type": "MARKET", "quantity": 1.0}


@pytest.fixture
def mobile(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", SECRET)
    monkeypatch.setenv("JWT_SECRET_KEY", SECRET)
    import auth.service as svc
    import mobile.api_v2 as m

    reached = []

    async def handler(order, claims, idempotency_key):
        reached.append(claims["sub"])
        return {"order_id": "rest-1", "status": "filled", "quantity": order["quantity"]}

    monkeypatch.setattr(m, "ORDER_HANDLER", handler)
    monkeypatch.setattr(svc, "is_access_token_revoked", lambda jti: False)
    return m, reached


def _post(app, token):
    return TestClient(app).post("/api/v2/orders", json=ORDER, headers={"Authorization": f"Bearer {token}"})


def test_a_mobile_issued_token_is_refused_by_the_order_route(mobile):
    m, reached = mobile
    srv = m.MobileAPIServer(jwt_secret=SECRET)
    r = _post(srv.app, srv._generate_token("user-1"))
    assert r.status_code == 401, r.text
    assert reached == []


def test_a_mobile_issued_token_is_also_refused_by_the_other_mobile_routes(mobile):
    """Not a new refusal: ``_verify_token`` has always required ``type == "access"``."""
    m, _ = mobile
    srv = m.MobileAPIServer(jwt_secret=SECRET)
    r = TestClient(srv.app).get("/api/v2/account", headers={"Authorization": f"Bearer {srv._generate_token('u')}"})
    assert r.status_code == 401, r.text


def test_the_mounted_app_issues_no_mobile_tokens(mobile):
    m, _ = mobile
    app = m._build_module_app()
    client = TestClient(app)
    reg = client.post(
        "/api/v2/auth/register",
        json={
            "email": "a@example.com",
            "username": "abc",
            "password": "correct-horse-battery-1",  # pragma: allowlist secret
            "device_id": "d",
            "platform": "ios",
        },
    )
    login = client.post("/api/v2/auth/login", params={"email": "a@example.com", "password": "x"})
    assert reg.status_code == 503, reg.text
    assert login.status_code == 503, login.text


def test_a_canonical_trader_token_reaches_the_order_path(mobile):
    from auth.jwt import create_access_token

    m, reached = mobile
    srv = m.MobileAPIServer(jwt_secret=SECRET)
    r = _post(srv.app, create_access_token({"sub": "user-1", "role": "trader"}))
    assert r.status_code == 200, r.text
    assert reached == ["user-1"]


def test_a_canonical_token_below_trader_is_forbidden(mobile):
    m, reached = mobile
    srv = m.MobileAPIServer(jwt_secret=SECRET)
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "user-1",
            "type": "access",
            "role": "starter",
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + 300,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        SECRET,
        algorithm="HS256",
    )
    assert _post(srv.app, token).status_code == 403
    assert reached == []
