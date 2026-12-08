"""D1: `POST /mobile/api/v2/orders` skipped the kill switch and every risk gate.

It called `check_risk` only if the broker had one (paper has none), traded the
shared `app_state.broker`, verified tokens without `aud`/`iss` (so the 5-minute
impersonation token from api/platform.py was accepted) and logged revocation
failures instead of refusing.

Now: the token goes through `auth.jwt.decode_access_token` (iss, aud, jti, type
required) with revocation failure refused, and the order goes through the order
handler the platform registers -- `api.trading.place_order_for_user`, the REST
/orders path. With no handler registered the route refuses (503).
"""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

SECRET = "mobile-order-route-test-secret-at-least-32-chars"  # pragma: allowlist secret


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", SECRET)
    monkeypatch.setenv("JWT_SECRET_KEY", SECRET)
    import mobile.api_v2 as m

    class Broker:
        def __init__(self):
            self.sent = []

        async def place_order(self, **kw):
            self.sent.append(kw)
            return {"order_id": "o-1", "status": "filled"}

    broker = Broker()
    srv = m.MobileAPIServer(jwt_secret=SECRET, broker=broker)
    monkeypatch.setattr(m, "ORDER_HANDLER", None, raising=False)
    import core.order_handlers as oh

    monkeypatch.setattr(oh, "mobile_order_handler", None)
    return m, srv, broker


def _token(**over):
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

    now = int(time.time())
    payload = {
        "sub": "user-1",
        "type": "access",
        "role": "trader",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 300,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    payload.update(over)
    for k in [k for k, v in payload.items() if v is None]:
        payload.pop(k)
    return jwt.encode(payload, SECRET, algorithm="HS256")


ORDER = {"symbol": "XAUUSD", "side": "BUY", "order_type": "MARKET", "quantity": 1.0}


def _post(srv, token, **headers):
    return TestClient(srv.app).post(
        "/api/v2/orders", json=ORDER, headers={"Authorization": f"Bearer {token}", **headers}
    )


def test_with_no_registered_handler_the_shared_broker_is_never_called(server):
    _, srv, broker = server
    r = _post(srv, _token())
    assert r.status_code == 503
    assert broker.sent == []


def test_the_order_goes_through_the_registered_handler(server, monkeypatch):
    m, srv, broker = server
    calls = []

    async def handler(order, claims, idempotency_key):
        calls.append((order, claims["sub"], idempotency_key))
        return {"order_id": "rest-1", "status": "filled", "quantity": order["quantity"]}

    import auth.service as svc

    monkeypatch.setattr(svc, "is_access_token_revoked", lambda jti: False)
    monkeypatch.setattr(m, "ORDER_HANDLER", handler)
    r = _post(srv, _token(), **{"Idempotency-Key": "k-1"})
    assert r.status_code == 200, r.text
    assert calls and calls[0][1] == "user-1" and calls[0][2] == "k-1"
    assert calls[0][0]["side"] == "buy" and calls[0][0]["order_type"] == "market"
    assert broker.sent == []


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": None},  # the impersonation token carries no aud ...
        {"iss": None},  # ... and no iss
        {"jti": None},
        {"aud": "someone-else"},
        {"type": "refresh"},
    ],
)
def test_a_token_without_the_canonical_claims_is_refused(server, monkeypatch, claims):
    m, srv, broker = server

    async def handler(*a):
        raise AssertionError("must not be reached")

    monkeypatch.setattr(m, "ORDER_HANDLER", handler)
    r = _post(srv, _token(**claims))
    assert r.status_code == 401
    assert broker.sent == []


def test_an_unavailable_revocation_store_refuses(server, monkeypatch):
    m, srv, _ = server
    import auth.service as svc

    def boom(jti):
        raise svc.TokenRevocationUnavailable("redis down")

    monkeypatch.setattr(svc, "is_access_token_revoked", boom)

    async def handler(*a):
        raise AssertionError("must not be reached")

    monkeypatch.setattr(m, "ORDER_HANDLER", handler)
    r = _post(srv, _token())
    # Revocation status unknown is "cannot verify", not "not authenticated": 503.
    assert r.status_code == 503, r.text
    assert "revocation" in r.json()["detail"].lower()


def test_importing_the_rest_order_module_registers_the_handler(monkeypatch):
    import api.trading as t
    import core.order_handlers as oh

    monkeypatch.setattr(oh, "mobile_order_handler", None)
    t._register_mobile_order_handler()
    assert oh.mobile_order_handler is t.place_mobile_order


def test_the_api_handler_is_the_rest_order_function(monkeypatch):
    import asyncio

    from fastapi import HTTPException

    import api.trading as t

    seen = []

    async def fake(order, user, *, idempotency_key, source, response=None):
        seen.append((order.side, order.quantity, user.sub, idempotency_key, source))
        return {"status": "filled"}

    monkeypatch.setattr(t, "place_order_for_user", fake)
    monkeypatch.setattr(t, "_check_order_rate_limit", lambda sub: None)
    claims = {"sub": "user-1", "role": "trader", "type": "access"}
    order = {"symbol": "XAUUSD", "side": "buy", "order_type": "market", "quantity": 1.0, "price": None}
    assert asyncio.run(t.place_mobile_order(order, claims, "k")) == {"status": "filled"}
    assert seen == [("buy", 1.0, "user-1", "k", "mobile.api_v2.place_order")]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(t.place_mobile_order(order, {**claims, "role": "starter"}, "k"))
    assert exc.value.status_code == 403


def test_importing_the_rest_order_module_does_not_build_the_mobile_app():
    """f7240a5dd imported mobile.api_v2 from api/trading.py at import time.

    `api/__init__.py` imports api.trading, so mobile.api_v2 was built before the
    process had its JWT secret and fell back to its placeholder app -- no
    /mobile/api/v2/auth/* routes (test_auth_coverage_ext caught it). The handler
    now goes through core.order_handlers, which neither side builds an app for.
    """
    import subprocess
    import sys

    code = (
        "import os, sys; os.environ.pop('SECURITY_JWT_SECRET', None); os.environ.pop('JWT_SECRET_KEY', None);"
        "import api.trading; print('mobile.api_v2' in sys.modules)"
    )
    out = subprocess.run(  # nosec B603 - fixed argv, this interpreter
        [sys.executable, "-c", code], check=False, capture_output=True, text=True, timeout=300
    )
    assert out.stdout.strip().splitlines()[-1] == "False", out.stderr[-2000:]
