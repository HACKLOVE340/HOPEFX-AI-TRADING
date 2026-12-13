"""Mobile ``POST /api/v2/trades/{trade_id}/close`` (independent review of #434).

It called ``close_trade``/``close_position`` on the shared broker for ANY trade
id, for any authenticated token, and answered ``"closed"`` whatever the broker
returned (``False`` and ``None`` included). It now delegates to the REST close
(``api.trading.close_mobile_trade`` -> ``close_position``): role >= trader,
ownership on a shared venue, the per-user account, and the broker's answer read
by ``interpret_broker_ack``. The mobile route never calls a broker itself.
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit

_SECRET = "mobile-close-test-secret-at-least-32-chars-long"  # pragma: allowlist secret


def _post(monkeypatch, broker, role="trader"):
    import jwt
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    monkeypatch.setenv("JWT_SECRET_KEY", _SECRET)
    import auth.service as svc
    import mobile.api_v2 as m
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

    monkeypatch.setattr(svc, "is_access_token_revoked", lambda jti: False)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "mobile-user",
            "type": "access",
            "role": role,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + 300,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        _SECRET,
        algorithm="HS256",
    )
    srv = m.MobileAPIServer(jwt_secret=_SECRET, broker=broker)
    return TestClient(srv.app).post(
        "/api/v2/trades/someone-elses-trade/close", headers={"Authorization": f"Bearer {token}"}
    )


@pytest.mark.parametrize("raw", [False, None, {"status": "rejected"}])
def test_the_route_never_calls_the_shared_broker_itself(monkeypatch, raw):
    import core.order_handlers as oh

    broker = MagicMock()
    broker.close_trade = AsyncMock(return_value=raw)
    broker.close_position = AsyncMock(return_value=raw)

    async def refuse(trade_id, claims):
        raise HTTPException(status_code=403, detail="Position ownership could not be verified for this user")

    monkeypatch.setattr(oh, "mobile_close_handler", refuse, raising=False)
    r = _post(monkeypatch, broker)
    assert r.status_code == 403, r.text
    assert "closed" not in r.text
    broker.close_trade.assert_not_called()
    broker.close_position.assert_not_called()


def test_without_the_platform_close_path_nothing_is_sent(monkeypatch):
    import core.order_handlers as oh

    broker = MagicMock()
    broker.close_trade = AsyncMock(return_value=True)
    monkeypatch.setattr(oh, "mobile_close_handler", None, raising=False)
    r = _post(monkeypatch, broker)
    assert r.status_code == 503, r.text
    broker.close_trade.assert_not_called()


def test_a_confirmed_close_through_the_handler_is_closed(monkeypatch):
    import core.order_handlers as oh

    seen = []

    async def close(trade_id, claims):
        seen.append((trade_id, claims["sub"]))
        return {"status": "success", "position_id": trade_id, "accounting_state": "posted"}

    monkeypatch.setattr(oh, "mobile_close_handler", close, raising=False)
    r = _post(monkeypatch, MagicMock())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"
    assert seen == [("someone-elses-trade", "mobile-user")]


def test_a_viewer_token_cannot_close(monkeypatch):
    import core.order_handlers as oh

    called = []

    async def close(trade_id, claims):
        called.append(trade_id)
        return {"status": "success"}

    monkeypatch.setattr(oh, "mobile_close_handler", close, raising=False)
    r = _post(monkeypatch, MagicMock(), role="viewer")
    # The token verifies (a trader's identical token closes above); the role gate refuses it.
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "Role 'trader' required"
    assert called == []


# -- the handler is the REST close ---------------------------------------------


def _handler_call(broker, raw_owned, isolated=False):
    import api.trading as t

    claims = {"sub": "mobile-user", "role": "trader"}
    with (
        patch.object(t, "app_state", SimpleNamespace(broker=broker)),
        patch.object(t, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=isolated))),
        patch.object(t, "_owned_position_ids", return_value=set(raw_owned)),
    ):
        import asyncio

        return asyncio.run(t.close_mobile_trade("someone-elses-trade", claims))


def test_the_handler_is_registered_by_the_api():
    import api.trading as t
    import core.order_handlers as oh

    assert oh.mobile_close_handler is t.close_mobile_trade


def test_the_handler_refuses_a_trade_the_caller_does_not_own():
    broker = MagicMock()
    broker.close_position = AsyncMock(return_value=True)
    with pytest.raises(HTTPException) as exc:
        _handler_call(broker, raw_owned=[])
    assert exc.value.status_code == 403
    broker.close_position.assert_not_called()


@pytest.mark.parametrize(("raw", "code"), [({"status": "rejected"}, 409), (None, 502), (False, 404)])
def test_the_handler_reads_the_broker_answer(raw, code):
    broker = MagicMock()
    broker.close_position = AsyncMock(return_value=raw)
    with pytest.raises(HTTPException) as exc:
        _handler_call(broker, raw_owned=["someone-elses-trade"])
    assert exc.value.status_code == code
