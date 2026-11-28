"""Modify, partial-close, close and close-all report success only on broker confirmation.

Audit 2026-11-11 (HFX-OMS-011/015, POS-012/013, CLOSE-001), the same defect class
as the cancel fix in ``test_order_cancel_requires_confirmation.py``:

* ``PATCH /orders/{id}``, ``PATCH /positions/{id}`` and
  ``POST /positions/{id}/partial-close`` returned ``result or {"status": "ok"}``,
  so a broker ``False`` (refused) or ``None`` (no answer) became a fabricated
  ``"ok"`` and a truthy refusal dict (``{"success": False}``, which
  ``MT5Broker.modify_position`` returns when disconnected) came back as HTTP 200.
* ``DELETE /positions/{id}`` tested ``if not success``; OANDA's
  ``close_position`` returns ``{"status": "rejected", ...}`` — truthy — so a
  rejected close was reported ``"success"``.
* ``DELETE /positions`` counted that same rejected dict as closed and returned
  ``"success"`` even when positions failed to close or raised; the UI then shows
  "All positions closed." while exposure is still open.
* GraphQL ``modifyOrder`` was a synchronous resolver that called the broker
  without awaiting it, ignored its answer, acted on the process-wide broker and
  skipped the kill switch, then returned ``modified=True``.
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
from tests.unit._risk_harness import measurable_venue


def _client() -> TestClient:
    from api.trading import router as trading_router

    app = FastAPI()
    user = TokenPayload(sub="modify-trader", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.include_router(trading_router)
    return TestClient(app, raise_server_exceptions=False)


def _send(
    broker,
    method: str,
    url: str,
    *,
    isolated: bool = True,
    owned=None,
    gated: bool = False,
    ref: str = "ord-1",
    **kwargs,
):
    import api.trading as trading_mod

    if gated:
        # `gated=True` marks the routes that run the modify risk check; the others are unchanged, and
        # leaving their broker untouched is deliberate — `close_all` reads `get_positions` itself.
        state = SimpleNamespace(broker=broker, risk_manager=measurable_venue(broker, ref))
    else:
        state = SimpleNamespace(broker=broker)

    patches = [
        patch.object(trading_mod, "app_state", state),
        patch.object(
            trading_mod,
            "_resolve_account",
            AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=isolated)),
        ),
        patch.object(trading_mod, "_check_kill_switch", return_value=None),
    ]
    if owned is not None:
        patches.append(patch.object(trading_mod, "_owned_position_ids", return_value=set(owned)))
    for p in patches:
        p.start()
    try:
        return getattr(_client(), method)(url, **kwargs)
    finally:
        for p in reversed(patches):
            p.stop()


def _broker(method: str, raw, *, is_async: bool = True, **extra):
    broker = MagicMock()
    setattr(broker, method, AsyncMock(return_value=raw) if is_async else MagicMock(return_value=raw))
    for name, value in extra.items():
        setattr(broker, name, value)
    return broker


# ---------------------------------------------------------------------------
# The shared reading rule
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInterpretBrokerAck:
    @pytest.mark.parametrize("raw", [True, {"success": True}, {"status": "ok"}, {"status": "Modified"}])
    def test_explicit_confirmation(self, raw):
        from brokers.cancel_outcome import MODIFY_CONFIRMED, MODIFY_REFUSED, CancelOutcome, interpret_broker_ack

        assert interpret_broker_ack(raw, MODIFY_CONFIRMED, MODIFY_REFUSED) is CancelOutcome.CONFIRMED

    @pytest.mark.parametrize("raw", [False, {"success": False, "comment": "Not connected"}, {"status": "rejected"}])
    def test_explicit_refusal(self, raw):
        from brokers.cancel_outcome import MODIFY_CONFIRMED, MODIFY_REFUSED, CancelOutcome, interpret_broker_ack

        assert interpret_broker_ack(raw, MODIFY_CONFIRMED, MODIFY_REFUSED) is CancelOutcome.REFUSED

    @pytest.mark.parametrize("raw", [None, {}, {"status": "pending"}, "ok", 1, [], object()])
    def test_anything_else_is_unknown(self, raw):
        from brokers.cancel_outcome import MODIFY_CONFIRMED, MODIFY_REFUSED, CancelOutcome, interpret_broker_ack

        assert interpret_broker_ack(raw, MODIFY_CONFIRMED, MODIFY_REFUSED) is CancelOutcome.UNKNOWN

    def test_refused_is_the_same_member_as_not_cancelled(self):
        """One vocabulary: ``REFUSED`` is an alias, not a parallel enum."""
        from brokers.cancel_outcome import CancelOutcome

        assert CancelOutcome.REFUSED is CancelOutcome.NOT_CANCELLED

    def test_close_vocabulary_reads_oanda_shapes(self):
        from brokers.cancel_outcome import CLOSE_CONFIRMED, CLOSE_REFUSED, CancelOutcome, interpret_broker_ack

        assert interpret_broker_ack({"status": "closed"}, CLOSE_CONFIRMED, CLOSE_REFUSED) is CancelOutcome.CONFIRMED
        assert interpret_broker_ack({"status": "rejected"}, CLOSE_CONFIRMED, CLOSE_REFUSED) is CancelOutcome.REFUSED


# ---------------------------------------------------------------------------
# PATCH /orders/{id}
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestModifyOrderNeverFabricatesSuccess:
    def _patch(self, broker):
        return _send(broker, "patch", "/api/trading/orders/ord-1", json={"stop_loss": 1900.0}, gated=True)

    @pytest.mark.parametrize("is_async", [True, False])
    def test_false_is_not_modified(self, is_async):
        resp = self._patch(_broker("modify_order", False, is_async=is_async))

        assert resp.status_code == 409, resp.text
        assert "not confirmed" in resp.json()["detail"].lower()

    @pytest.mark.parametrize("is_async", [True, False])
    def test_none_is_unknown(self, is_async):
        resp = self._patch(_broker("modify_order", None, is_async=is_async))

        assert resp.status_code == 502, resp.text
        assert "unknown" in resp.json()["detail"].lower()

    def test_a_truthy_refusal_dict_is_not_a_200(self):
        resp = self._patch(_broker("modify_order", {"success": False, "comment": "Not connected"}))

        assert resp.status_code == 409, resp.text

    def test_true_is_modified(self):
        broker = _broker("modify_order", True)
        resp = self._patch(broker)

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "ok"
        assert resp.json()["order_id"] == "ord-1"
        assert broker.modify_order.await_count == 1

    def test_timeout_says_unknown(self):
        import api.trading as trading_mod

        async def _timeout(coro, timeout):
            coro.close()
            raise TimeoutError

        with patch.object(trading_mod.asyncio, "wait_for", _timeout):
            resp = self._patch(_broker("modify_order", True))

        assert resp.status_code == 504, resp.text
        assert "unknown" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# PATCH /positions/{id}  and  POST /positions/{id}/partial-close
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestModifyPositionNeverFabricatesSuccess:
    def _patch(self, broker):
        # `gated=True` because PATCH /positions/{id} now runs the same risk check as the order route:
        # a stop widened on an open position is the identical exposure question, and leaving this
        # route ungated would have made the order-route fix a relocation rather than a closure.
        return _send(
            broker, "patch", "/api/trading/positions/XAUUSD", json={"stop_loss": 1900.0}, gated=True, ref="XAUUSD"
        )

    @pytest.mark.parametrize(
        ("raw", "code"),
        [(False, 409), ({"success": False, "comment": "Not connected"}, 409), (None, 502), ({}, 502)],
    )
    def test_unconfirmed_results_are_not_200(self, raw, code):
        resp = self._patch(_broker("modify_position", raw))

        assert resp.status_code == code, resp.text

    def test_paper_style_ok_is_confirmed(self):
        resp = self._patch(_broker("modify_position", {"status": "ok", "position_id": "XAUUSD"}))

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "ok"


@pytest.mark.unit
class TestPartialCloseNeverFabricatesSuccess:
    def _post(self, broker):
        return _send(broker, "post", "/api/trading/positions/XAUUSD/partial-close", json={"quantity": 0.5})

    @pytest.mark.parametrize(
        ("raw", "code"),
        [(False, 409), ({"status": "rejected"}, 409), (None, 502), ({"status": "pending"}, 502)],
    )
    def test_unconfirmed_results_are_not_200(self, raw, code):
        resp = self._post(_broker("partial_close_position", raw))

        assert resp.status_code == code, resp.text
        assert "closed_quantity" not in resp.json()

    def test_paper_style_ok_is_confirmed(self):
        raw = {"status": "ok", "position_id": "XAUUSD", "closed_quantity": 0.5}
        resp = self._post(_broker("partial_close_position", raw))

        assert resp.status_code == 200, resp.text
        assert resp.json()["closed_quantity"] == 0.5


# ---------------------------------------------------------------------------
# DELETE /positions/{id}
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestClosePositionReadsTheResult:
    def _delete(self, broker):
        return _send(broker, "delete", "/api/trading/positions/XAUUSD")

    def test_an_oanda_rejected_dict_is_not_success(self):
        resp = self._delete(_broker("close_position", {"status": "rejected", "reason": "not_connected"}))

        assert resp.status_code == 409, resp.text
        assert resp.json().get("status") != "success"

    def test_none_is_unknown_not_success(self):
        resp = self._delete(_broker("close_position", None))

        assert resp.status_code == 502, resp.text

    def test_false_keeps_its_not_found_meaning(self):
        assert self._delete(_broker("close_position", False)).status_code == 404

    @pytest.mark.parametrize("raw", [True, {"status": "closed", "symbol": "XAUUSD"}])
    def test_confirmed_close_is_success(self, raw):
        resp = self._delete(_broker("close_position", raw))

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "success"


# ---------------------------------------------------------------------------
# DELETE /positions
# ---------------------------------------------------------------------------


def _pos(pid: str):
    return SimpleNamespace(id=pid, symbol=pid)


@pytest.mark.unit
class TestCloseAllReportsWhatRemains:
    def test_shared_venue_rejection_is_not_counted_closed(self):
        broker = MagicMock()
        broker.close_position = AsyncMock(
            side_effect=lambda pid: {"status": "closed"} if pid == "a" else {"status": "rejected", "reason": "x"}
        )

        resp = _send(broker, "delete", "/api/trading/positions", isolated=False, owned=["a", "b"])

        assert resp.status_code == 409, resp.text
        detail = resp.json()["detail"].lower()
        assert "1 of 2" in detail and "b" in detail

    def test_shared_venue_exception_is_unknown_not_success(self):
        broker = MagicMock()

        async def _close(pid):
            if pid == "b":
                raise RuntimeError("venue reset")
            return True

        broker.close_position = AsyncMock(side_effect=_close)

        resp = _send(broker, "delete", "/api/trading/positions", isolated=False, owned=["a", "b"])

        assert resp.status_code == 502, resp.text
        assert "unknown" in resp.json()["detail"].lower()

    def test_shared_venue_all_confirmed_is_success(self):
        broker = _broker("close_position", True)

        resp = _send(broker, "delete", "/api/trading/positions", isolated=False, owned=["a", "b"])

        assert resp.status_code == 200, resp.text
        # The close is confirmed; the BOOKS are not: a bare True carries no P&L
        # or exit price, so neither close could be posted. CloseAllResponse used
        # to strip these keys, so this assertion pinned a response that hid it.
        assert resp.json() == {
            "status": "success",
            "closed_positions": 2,
            "accounting_state": "unconfirmed",
            "accounting_error": None,
            "accounting_unrecorded_positions": ["a", "b"],
            "position_state": None,
            "position_error": None,
        }

    def test_isolated_account_with_positions_left_open_is_not_success(self):
        broker = MagicMock()
        broker.close_all_positions = AsyncMock(return_value=["XAUUSD"])
        broker.get_positions = AsyncMock(return_value=[_pos("EURUSD")])

        resp = _send(broker, "delete", "/api/trading/positions")

        assert resp.status_code == 502, resp.text
        assert "eurusd" in resp.json()["detail"].lower()

    def test_isolated_account_flat_afterwards_is_success(self):
        broker = MagicMock()
        broker.close_all_positions = AsyncMock(return_value=["XAUUSD", "EURUSD"])
        broker.get_positions = AsyncMock(return_value=[])

        resp = _send(broker, "delete", "/api/trading/positions")

        assert resp.status_code == 200, resp.text
        # The fake's pre-close read is also empty, so there is nothing to post:
        # "posted" with no unrecorded positions. These keys used to be stripped.
        assert resp.json() == {
            "status": "success",
            "closed_positions": 2,
            "accounting_state": "posted",
            "accounting_error": None,
            "accounting_unrecorded_positions": [],
            "position_state": None,
            "position_error": None,
        }


# ---------------------------------------------------------------------------
# GraphQL modifyOrder
# ---------------------------------------------------------------------------

_MODIFY = 'mutation { modifyOrder(orderId: "abc", stopLoss: 1900.0) { modified orderId message } }'


@pytest.fixture
def _gql(monkeypatch):
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    monkeypatch.setenv("SECURITY_JWT_SECRET", "graphql-modify-test-secret-min-32-chars")
    monkeypatch.setenv("APP_ENV", "test")
    with revocation_store_installed(_blacklist):
        from auth.jwt import ALGORITHM, JWT_AUDIENCE, JWT_ISSUER, _get_secret

        from api.graphql_schema import graphql_router

        app = FastAPI()
        app.include_router(graphql_router, prefix="/graphql")
        client = TestClient(app, raise_server_exceptions=False)
        now = int(time.time())
        token = pyjwt.encode(
            {
                "sub": "gql-modify-user",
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

        def post(broker, shared=None, kill_switch=None):
            import api.graphql_schema as gql_mod
            import api.trading as trading_mod

            # The mutation resolves the caller's isolated account, so the account's broker is the one
            # that has to be measurable; `shared` stays untouched, which is what keeps the
            # "the process-wide broker was not asked" assertion below a real assertion.
            state = SimpleNamespace(broker=shared or broker, risk_manager=measurable_venue(broker, "abc"))
            with (
                patch.object(trading_mod, "app_state", state),
                patch.object(gql_mod, "_broker_or_none", return_value=shared or broker),
                patch.object(
                    trading_mod,
                    "_resolve_account",
                    AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True)),
                ),
                patch.object(trading_mod, "_check_kill_switch", kill_switch or MagicMock(return_value=None)),
            ):
                return client.post("/graphql", json={"query": _MODIFY}, headers=headers).json()

        yield post


@pytest.mark.unit
class TestGraphqlModifyAwaitsAndChecksTheBroker:
    def test_an_async_broker_is_awaited_once(self, _gql):
        broker = _broker("modify_order", True)

        body = _gql(broker)

        assert broker.modify_order.await_count == 1, "the coroutine was never awaited: nothing reached the venue"
        assert body["data"]["modifyOrder"]["modified"] is True

    @pytest.mark.parametrize("raw", [False, None])
    def test_false_or_none_is_never_modified(self, _gql, raw):
        body = _gql(_broker("modify_order", raw))

        assert body["data"] is None, f"modifyOrder claimed success for {raw!r}: {body}"
        message = body["errors"][0]["message"].lower()
        assert "not confirmed" in message or "unknown" in message

    def test_the_callers_isolated_account_is_the_one_asked(self, _gql):
        shared = _broker("modify_order", True)
        mine = _broker("modify_order", True)

        body = _gql(mine, shared=shared)

        assert body["data"]["modifyOrder"]["modified"] is True
        assert mine.modify_order.await_count == 1
        assert shared.modify_order.await_count == 0

    def test_the_kill_switch_is_consulted(self, _gql):
        from fastapi import HTTPException

        broker = _broker("modify_order", True)
        halted = MagicMock(side_effect=HTTPException(status_code=503, detail="Trading halted — kill switch active: t"))

        body = _gql(broker, kill_switch=halted)

        assert body["data"] is None
        assert "kill switch" in body["errors"][0]["message"].lower()
        assert broker.modify_order.await_count == 0
