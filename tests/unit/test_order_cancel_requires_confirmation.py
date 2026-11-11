"""An order is reported cancelled only when the broker confirmed it (HFX-OMS-016, HFX-OMS-017).

Audit 2026-11-11 (``HOPEFX_CONTINUED_ORDER_CANCEL_POSITION_AUDIT``):

* ``DELETE /api/trading/orders/{id}`` returned ``result or {"status": "cancelled"}``.
  ``BrokerBase.cancel_order`` returns ``bool`` where ``False`` means NOT cancelled
  (OANDA returns ``False`` when disconnected or when the venue refuses), so a
  refusal was turned into a fabricated ``{"status": "cancelled"}``. The operator
  believed the order was gone while it could still fill.
* GraphQL ``cancelOrder`` was a synchronous resolver that called the async broker
  method without awaiting it (nothing was sent to the venue), ignored the result,
  and returned ``cancelled=True``. It also acted on the process-wide broker rather
  than the caller's isolated account.

Truthiness is not proof of cancellation. Only an explicit confirmation counts;
``False`` is "not cancelled" and ``None`` / anything unrecognised is "unknown".
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user, require_role

# ---------------------------------------------------------------------------
# The interpretation rule, on its own
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInterpretCancelResult:
    @pytest.mark.parametrize(
        "raw",
        [True, {"success": True}, {"success": True, "retcode": 10009}, {"status": "cancelled"}, {"status": "CANCELED"}],
    )
    def test_explicit_confirmation_is_confirmed(self, raw):
        from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

        assert interpret_cancel_result(raw) is CancelOutcome.CONFIRMED

    @pytest.mark.parametrize(
        "raw",
        [False, {"success": False, "comment": "Not connected"}, {"status": "rejected"}, {"status": "filled"}],
    )
    def test_explicit_refusal_is_not_cancelled(self, raw):
        from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

        assert interpret_cancel_result(raw) is CancelOutcome.NOT_CANCELLED

    @pytest.mark.parametrize("raw", [None, {}, {"status": "pending"}, "ok", 1, 0, [], object()])
    def test_anything_else_is_unknown_and_never_cancelled(self, raw):
        """Truthiness is not evidence: ``1`` and ``"ok"`` must not read as success."""
        from brokers.cancel_outcome import CancelOutcome, interpret_cancel_result

        assert interpret_cancel_result(raw) is CancelOutcome.UNKNOWN


# ---------------------------------------------------------------------------
# REST route
# ---------------------------------------------------------------------------


def _rest_client() -> TestClient:
    from api.trading import router as trading_router

    app = FastAPI()
    user = TokenPayload(sub="cancel-trader", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.include_router(trading_router)
    return TestClient(app, raise_server_exceptions=False)


def _delete(broker, order_id: str = "ord-1"):
    import api.trading as trading_mod

    with (
        patch.object(trading_mod, "app_state", SimpleNamespace(broker=broker)),
        patch.object(
            trading_mod,
            "_resolve_account",
            AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True)),
        ),
        patch.object(trading_mod, "_check_kill_switch", return_value=None),
    ):
        return _rest_client().delete(f"/api/trading/orders/{order_id}")


def _broker(raw, *, is_async: bool):
    broker = MagicMock()
    broker.cancel_order = AsyncMock(return_value=raw) if is_async else MagicMock(return_value=raw)
    return broker


@pytest.mark.unit
class TestRestCancelNeverFabricatesSuccess:
    @pytest.mark.parametrize("is_async", [True, False])
    def test_false_from_the_broker_is_not_reported_cancelled(self, is_async):
        resp = _delete(_broker(False, is_async=is_async))

        assert resp.status_code == 409, resp.text
        assert "cancelled" not in str(resp.json().get("status", "")).lower().replace("not_cancelled", "")
        assert "may still" in resp.json()["detail"].lower()

    @pytest.mark.parametrize("is_async", [True, False])
    def test_none_from_the_broker_is_unknown_not_cancelled(self, is_async):
        resp = _delete(_broker(None, is_async=is_async))

        assert resp.status_code == 502, resp.text
        assert resp.json().get("status") != "cancelled"
        assert "unknown" in resp.json()["detail"].lower()

    @pytest.mark.parametrize("is_async", [True, False])
    def test_true_from_the_broker_is_cancelled(self, is_async):
        resp = _delete(_broker(True, is_async=is_async))

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cancelled"
        assert resp.json()["order_id"] == "ord-1"

    def test_mt5_style_result_dicts_are_read_by_their_success_flag(self):
        assert _delete(_broker({"success": False, "comment": "Not connected"}, is_async=True)).status_code == 409
        assert _delete(_broker({"success": True, "retcode": 10009}, is_async=True)).status_code == 200

    def test_the_async_broker_method_is_awaited_exactly_once(self):
        broker = _broker(True, is_async=True)

        assert _delete(broker).status_code == 200
        assert broker.cancel_order.await_count == 1

    def test_a_timeout_says_the_outcome_is_unknown(self):
        import api.trading as trading_mod

        async def _timeout(coro, timeout):
            coro.close()
            raise TimeoutError

        with patch.object(trading_mod.asyncio, "wait_for", _timeout):
            resp = _delete(_broker(True, is_async=True))

        assert resp.status_code == 504, resp.text
        assert "unknown" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# GraphQL mutation
# ---------------------------------------------------------------------------

_CANCEL = 'mutation { cancelOrder(orderId: "abc") { cancelled orderId message } }'


@pytest.fixture
def _graphql_env(monkeypatch):
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    monkeypatch.setenv("SECURITY_JWT_SECRET", "graphql-cancel-test-secret-min-32-chars")
    monkeypatch.setenv("APP_ENV", "test")
    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture
def _gql(_graphql_env):
    from auth.jwt import ALGORITHM, JWT_AUDIENCE, JWT_ISSUER, _get_secret

    from api.graphql_schema import graphql_router

    app = FastAPI()
    app.include_router(graphql_router, prefix="/graphql")
    client = TestClient(app, raise_server_exceptions=False)
    now = int(time.time())
    token = pyjwt.encode(
        {
            "sub": "gql-cancel-user",
            "type": "access",
            "role": "trader",
            "iat": now,
            "jti": uuid.uuid4().hex,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "exp": now + 600,
        },
        _get_secret(),
        algorithm=ALGORITHM,
    )
    headers = {"Authorization": f"Bearer {token}"}

    def post(broker, shared=None):
        import api.trading as trading_mod

        with (
            patch.object(trading_mod, "app_state", SimpleNamespace(broker=shared or broker)),
            patch.object(
                trading_mod,
                "_resolve_account",
                AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True)),
            ),
            patch.object(trading_mod, "_check_kill_switch", return_value=None),
        ):
            return client.post("/graphql", json={"query": _CANCEL}, headers=headers).json()

    return post


@pytest.mark.unit
class TestGraphqlCancelAwaitsAndChecksTheBroker:
    def test_an_async_broker_is_awaited_exactly_once_and_a_true_result_is_cancelled(self, _gql):
        broker = _broker(True, is_async=True)

        body = _gql(broker)

        assert broker.cancel_order.await_count == 1, "the coroutine was never awaited: nothing reached the venue"
        assert body["data"]["cancelOrder"]["cancelled"] is True

    def test_a_sync_adapter_still_works(self, _gql):
        broker = _broker(True, is_async=False)

        body = _gql(broker)

        assert broker.cancel_order.call_count == 1
        assert body["data"]["cancelOrder"]["cancelled"] is True

    @pytest.mark.parametrize("raw", [False, None])
    def test_a_false_or_none_result_is_never_reported_cancelled(self, _gql, raw):
        broker = _broker(raw, is_async=True)

        body = _gql(broker)

        assert body["data"] is None, f"cancelOrder claimed success for a {raw!r} broker result: {body}"
        message = body["errors"][0]["message"].lower()
        assert "not" in message and ("confirmed" in message or "unknown" in message)

    def test_a_raising_broker_is_an_error_not_a_cancel(self, _gql):
        broker = MagicMock()
        broker.cancel_order = AsyncMock(side_effect=RuntimeError("venue down"))

        body = _gql(broker)

        assert body["data"] is None
        assert "errors" in body

    def test_the_callers_isolated_account_is_the_one_asked(self, _gql):
        """Resolution goes through ``_resolve_account`` (per-user), not the shared global broker."""
        shared = _broker(True, is_async=True)
        mine = _broker(True, is_async=True)

        body = _gql(mine, shared=shared)

        assert body["data"]["cancelOrder"]["cancelled"] is True
        assert mine.cancel_order.await_count == 1
        assert shared.cancel_order.await_count == 0
