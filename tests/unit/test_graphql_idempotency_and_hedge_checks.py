# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lane 1 item 10, follow-up (owner approved both, 2026-11-24).

A. GraphQL ``placeOrder`` had no idempotency key: ``place_order_for_user`` was
   called with ``idempotency_key=None``, so a client that retried a timed-out
   mutation placed a second order. It now takes ``idempotencyKey`` and hands it
   to the SAME ``core.idempotency`` claim / release / mark-unknown path REST's
   ``Idempotency-Key`` header uses.

B. ``POST /positions/{id}/hedge`` checked only ``require_role("trader")``.
   ``POST /orders`` also requires KYC (``require_kyc``) and the order rate limit
   (``_order_rate_limit_dep``). A hedge is a new order, so it now carries the same
   two dependencies, and refuses with the same status codes.
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

KEY = "gql-idem-key-1"
USER = "gql-idem-user"


# ---------------------------------------------------------------------------
# A. GraphQL placeOrder idempotency
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _revocation_store():
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture(autouse=True)
def _clean_idempotency_store():
    from core import idempotency

    idempotency.reset_for_testing()
    yield
    idempotency.reset_for_testing()


@pytest.fixture(autouse=True)
def _clean_rate_limit():
    from api import trading

    trading._reset_order_rl_cache()
    yield
    trading._reset_order_rl_cache()


def _token(role: str = "trader") -> dict[str, str]:
    from auth.jwt import ALGORITHM, JWT_AUDIENCE, JWT_ISSUER, _get_secret

    now = int(time.time())
    token = pyjwt.encode(
        {
            "sub": USER,
            "type": "access",
            "role": role,
            "iat": now,
            "jti": uuid.uuid4().hex,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "exp": now + 600,
        },
        _get_secret(),
        algorithm=ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def gql(monkeypatch):
    """The real resolver and the real lifecycle; only the gates and the broker are scripted."""
    monkeypatch.setenv("SECURITY_JWT_SECRET", "graphql-idem-test-secret-min-32-chars-long")
    monkeypatch.setenv("APP_ENV", "test")
    from api import trading
    from api.graphql_schema import graphql_router

    monkeypatch.setattr(trading, "app_state", None)
    calls = SimpleNamespace(broker=0, begin=[])
    script = SimpleNamespace(broker_error=None, on_broker=None, fill_status="filled")

    async def _no_gate_async(gates, gate, fn):
        return None

    async def _no_risk(*_a, **_k):
        return None

    async def _broker(user_id, method, **kwargs):
        if method != "place_market_order":
            return None
        calls.broker += 1
        if script.on_broker is not None:
            script.on_broker()
        if script.broker_error is not None:
            raise script.broker_error
        return SimpleNamespace(order_id=f"ord-{calls.broker}", status="filled", filled_quantity=0.01, filled_price=1.0)

    async def _record_fill(order, result, user_id, *, pre_order_position=None):
        return {
            "order_id": result.order_id,
            "status": script.fill_status,
            "filled_quantity": 0.01,
            "filled_price": 2300.0,
        }

    async def _no_position(*_a, **_k):
        return None

    from core import idempotency as idem

    real_begin = idem.begin

    def _spy_begin(user_id, key, body, claim_id=None):
        calls.begin.append((user_id, key, body))
        return real_begin(user_id, key, body, claim_id)

    monkeypatch.setattr(idem, "begin", _spy_begin)
    monkeypatch.setattr(trading, "_check_order_rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate_async)
    monkeypatch.setattr(trading, "_apply_risk_checks", _no_risk)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_find_open_position_by_symbol", _no_position)
    monkeypatch.setattr(trading, "_user_broker_call", _broker)
    monkeypatch.setattr(trading, "_record_fill", _record_fill)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))

    app = FastAPI()
    app.include_router(graphql_router, prefix="/graphql")
    client = TestClient(app, raise_server_exceptions=False)

    def place(key: str | None = KEY, lots: float = 0.01):
        arg = "" if key is None else f', idempotencyKey: "{key}"'
        query = (
            f'mutation {{ placeOrder(symbol: "XAU/USD", side: "BUY", lots: {lots}{arg}) {{ placed orderId message }} }}'
        )
        return client.post("/graphql", json={"query": query}, headers=_token()).json()

    return SimpleNamespace(place=place, calls=calls, script=script)


def _errors(body) -> str:
    return " ".join(str(e.get("message", "")) for e in (body.get("errors") or [])).lower()


def test_positive_control_one_mutation_one_broker_call(gql):
    body = gql.place()
    assert body.get("data", {}).get("placeOrder", {}).get("placed") is True, body
    assert gql.calls.broker == 1


def test_the_key_reaches_the_shared_idempotency_store(gql):
    gql.place()
    assert [(u, k) for u, k, _b in gql.calls.begin] == [(USER, KEY)], gql.calls.begin


def test_a_retried_mutation_after_success_is_replayed_not_placed_again(gql):
    first = gql.place()
    second = gql.place()

    assert gql.calls.broker == 1, "the retry reached the broker: a second order now exists"
    assert second["data"]["placeOrder"]["orderId"] == first["data"]["placeOrder"]["orderId"]


def test_a_retry_while_the_first_is_in_flight_is_refused(gql):
    """The claim precedes the venue call: a concurrent retry with the key is a conflict."""
    from core import idempotency as idem

    seen = {}

    def _retry_inside_the_broker_call():
        user_id, key, body = gql.calls.begin[0]
        try:
            idem.begin(user_id, key, body)
        except idem.IdempotencyConflict as exc:
            seen["conflict"] = str(exc)

    gql.script.on_broker = _retry_inside_the_broker_call
    gql.place()

    assert "conflict" in seen, "the key was not claimed before the broker was asked"


def test_an_ambiguous_broker_outcome_marks_the_key_unknown_and_refuses_the_retry(gql):
    gql.script.broker_error = ConnectionResetError("reset after the venue accepted the order")

    first = gql.place()
    assert first.get("data") is None or first["data"].get("placeOrder") is None, first
    assert "unknown" in _errors(first)
    assert gql.calls.broker == 1

    gql.script.broker_error = None
    retry = gql.place()

    assert gql.calls.broker == 1, "a second order may now exist at the venue"
    assert retry.get("data") is None or retry["data"].get("placeOrder") is None, retry
    message = _errors(retry)
    assert "unknown" in message and "do not" in message, message


def test_the_store_holds_the_key_as_unknown_exactly_as_rest_does(gql):
    from core import idempotency as idem

    gql.script.broker_error = TimeoutError("response lost")
    gql.place()

    _user, _key, body = gql.calls.begin[0]
    with pytest.raises(idem.IdempotencyConflict) as excinfo:
        idem.begin(USER, KEY, body)
    assert "unknown" in str(excinfo.value).lower()


def test_a_proven_pre_submit_refusal_frees_the_key(gql):
    from fastapi import HTTPException

    gql.script.broker_error = HTTPException(status_code=503, detail="Broker not initialised.")
    gql.place()
    gql.script.broker_error = None
    second = gql.place()

    assert gql.calls.broker == 2
    assert second["data"]["placeOrder"]["placed"] is True


def test_an_uncertain_fill_is_never_resent_on_retry(gql):
    """An 'uncertain' answer keeps the key reserved as UNKNOWN (since 2026-11-25; it was
    stored as completed and replayed before), so the retry is refused without a resend,
    and the resolver reports it as unknown both times rather than as placed."""
    gql.script.fill_status = "uncertain"
    first = gql.place()
    second = gql.place()

    assert gql.calls.broker == 1
    assert "unknown" in _errors(first) and "unknown" in _errors(second)


def test_without_a_key_nothing_is_claimed(gql):
    gql.place(key=None)
    gql.place(key=None)
    assert gql.calls.begin == []
    assert gql.calls.broker == 2


def test_a_key_longer_than_the_rest_header_allows_is_refused(gql):
    body = gql.place(key="k" * 201)
    assert gql.calls.broker == 0
    assert "idempotency" in _errors(body)


# ---------------------------------------------------------------------------
# B. The hedge route checks KYC and the order rate limit, as /orders does
# ---------------------------------------------------------------------------


def _position():
    from brokers.base import Position

    return Position(
        symbol="XAUUSD",
        side="long",
        quantity=1.0,
        entry_price=2000.0,
        current_price=2001.0,
        unrealized_pnl=0.0,
        id="pos-1",
    )


@pytest.fixture
def rest(monkeypatch):
    """Real Depends (require_kyc, _order_rate_limit_dep); identity overridden only."""
    from api import trading
    from api.auth import TokenPayload, get_current_user

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(trading, "_get_redis_client", lambda: None)
    broker = MagicMock()
    broker.get_positions = AsyncMock(return_value=[_position()])
    broker.place_market_order = AsyncMock()
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=broker))
    monkeypatch.setattr(
        trading, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True))
    )
    monkeypatch.setattr(trading, "_check_kill_switch", lambda *a, **k: None)
    cm = SimpleNamespace(approved=True)
    cm.is_kyc_approved = lambda _uid: cm.approved

    app = FastAPI()
    app.state.app_state = SimpleNamespace(compliance_manager=cm)
    user = TokenPayload(sub="hedge-kyc-user", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.include_router(trading.router)
    client = TestClient(app, raise_server_exceptions=False)

    def hedge():
        return client.post("/api/trading/positions/pos-1/hedge")

    def order():
        return client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.01})

    return SimpleNamespace(hedge=hedge, order=order, cm=cm, broker=broker, trading=trading)


def test_a_caller_without_kyc_is_refused_on_hedge_as_on_orders(rest):
    rest.cm.approved = False

    hedge = rest.hedge()
    order = rest.order()

    assert order.status_code == 403
    assert hedge.status_code == order.status_code, hedge.text
    assert hedge.json()["detail"] == order.json()["detail"]
    rest.broker.get_positions.assert_not_awaited()
    rest.broker.place_market_order.assert_not_awaited()


def test_a_kyc_approved_caller_gets_past_the_kyc_check_on_hedge(rest, monkeypatch):
    """Control: with KYC approved the hedge reaches the route body (404 from the
    position lookup here, because the stubbed broker returns no matching id)."""
    rest.broker.get_positions = AsyncMock(return_value=[])
    resp = rest.hedge()
    assert resp.status_code == 404, resp.text
    rest.broker.get_positions.assert_awaited()


def test_a_caller_over_the_rate_limit_is_refused_on_hedge_as_on_orders(rest, monkeypatch):
    monkeypatch.setattr(rest.trading, "_ORDER_RATE_LIMIT", 0)

    rest.trading._reset_order_rl_cache()
    order = rest.order()
    rest.trading._reset_order_rl_cache()
    hedge = rest.hedge()

    assert order.status_code == 429
    assert hedge.status_code == order.status_code, hedge.text
    assert hedge.json()["detail"] == order.json()["detail"]
    assert hedge.headers.get("Retry-After") == order.headers.get("Retry-After")
    rest.broker.get_positions.assert_not_awaited()
    rest.broker.place_market_order.assert_not_awaited()


def test_hedges_count_against_the_same_order_budget(rest, monkeypatch):
    """One limit, one bucket: an order then a hedge exhausts a budget of one."""
    monkeypatch.setattr(rest.trading, "_ORDER_RATE_LIMIT", 1)
    rest.broker.get_positions = AsyncMock(return_value=[])

    rest.order()
    hedge = rest.hedge()

    assert hedge.status_code == 429, hedge.text
    rest.broker.get_positions.assert_not_awaited()
