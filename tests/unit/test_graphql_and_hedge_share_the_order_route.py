# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lane 1 item 10: REST, hedge and GraphQL placeOrder share one order function.

GraphQL ``placeOrder`` re-listed the REST steps by hand and had drifted: it ran
no synthetic-data-source or authority-ladder gate, claimed no Idempotency-Key,
skipped the safety kernel, the decision ledger and the durable order-intent
journal, checked no trader role, KYC or order rate limit, and returned
``placed=True`` for a fill ``_record_fill`` could not verify (``status
"uncertain"``). The hedge route re-listed the six pre-trade gates by hand too.

Now ``api.trading.place_order_for_user`` runs the pre-trade gates and the order
lifecycle; all three routes call it.
"""

from __future__ import annotations

import ast
import time
import uuid
from pathlib import Path

import jwt as pyjwt
import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[2]
_PLACE = 'mutation { placeOrder(symbol: "XAU/USD", side: "BUY", lots: 0.01) { placed orderId message } }'


@pytest.fixture(autouse=True)
def _revocation_store():
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "graphql-orders-test-secret-min-32-chars")
    monkeypatch.setenv("APP_ENV", "test")
    from api import trading

    monkeypatch.setattr(trading, "app_state", None)


@pytest.fixture
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.graphql_schema import graphql_router

    app = FastAPI()
    app.include_router(graphql_router, prefix="/graphql")
    return TestClient(app, raise_server_exceptions=False)


def _headers(role="trader"):
    from auth.jwt import ALGORITHM, JWT_AUDIENCE, JWT_ISSUER, _get_secret

    now = int(time.time())
    token = pyjwt.encode(
        {
            "sub": "gql-share-user",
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


def _post(client, headers):
    return client.post("/graphql", json={"query": _PLACE}, headers=headers).json()


def _pass_pre_gates(monkeypatch):
    from api import trading

    for name in (
        "_check_subscription_gate",
        "_check_kill_switch",
        "_check_trading_paused",
        "_check_synthetic_data_source",
        "_check_live_deployment_gates",
        "_check_authority_ladder",
        "_check_order_rate_limit",
    ):
        monkeypatch.setattr(trading, name, lambda *a, **k: None)


@pytest.mark.parametrize("gate", ["_check_synthetic_data_source", "_check_authority_ladder"])
def test_graphql_runs_the_gates_rest_runs(client, monkeypatch, gate):
    from api import trading

    _pass_pre_gates(monkeypatch)

    def _refuse(*_a, **_k):
        raise HTTPException(status_code=403, detail=f"refused by {gate}")

    monkeypatch.setattr(trading, gate, _refuse)
    lifecycle_calls = []

    async def _lifecycle(*a, **k):
        lifecycle_calls.append(k)
        return {"status": "success", "order_id": "o1", "filled_price": 1.0, "filled_quantity": 0.01}

    monkeypatch.setattr(trading, "_run_order_lifecycle", _lifecycle)
    body = _post(client, _headers())
    assert lifecycle_calls == [], f"{gate} did not stop a GraphQL order"
    assert f"refused by {gate}" in str(body.get("errors"))


def test_graphql_goes_through_the_lifecycle_with_its_own_source(client, monkeypatch):
    from api import trading

    _pass_pre_gates(monkeypatch)
    seen = []

    async def _lifecycle(order, user, **k):
        seen.append((order.symbol, user.sub, k["source"]))
        return {"status": "success", "order_id": "o1", "filled_price": 2300.0, "filled_quantity": 0.01}

    monkeypatch.setattr(trading, "_run_order_lifecycle", _lifecycle)
    body = _post(client, _headers())
    assert seen and seen[0][1] == "gql-share-user" and seen[0][2] == "api.graphql_schema.place_order", seen
    assert body["data"]["placeOrder"]["placed"] is True


def test_an_unverified_fill_is_not_reported_placed(client, monkeypatch):
    from api import trading

    _pass_pre_gates(monkeypatch)

    async def _lifecycle(*a, **k):
        return {"status": "uncertain", "order_id": "o1", "filled_price": None, "filled_quantity": None}

    monkeypatch.setattr(trading, "_run_order_lifecycle", _lifecycle)
    body = _post(client, _headers())
    assert body.get("data") is None or body["data"]["placeOrder"] is None
    assert "unknown" in str(body.get("errors")).lower()


def test_graphql_requires_the_trader_role(client, monkeypatch):
    from api import trading

    _pass_pre_gates(monkeypatch)
    calls = []

    async def _lifecycle(*a, **k):
        calls.append(1)
        return {"status": "success", "order_id": "o1", "filled_price": 1.0, "filled_quantity": 0.01}

    monkeypatch.setattr(trading, "_run_order_lifecycle", _lifecycle)
    body = _post(client, _headers(role="starter"))
    assert calls == [], "a starter-role token placed an order over GraphQL"
    assert body.get("errors")


def test_graphql_applies_the_order_rate_limit(client, monkeypatch):
    from api import trading

    _pass_pre_gates(monkeypatch)

    def _limited(_user_id):
        raise HTTPException(status_code=429, detail="order rate limit")

    monkeypatch.setattr(trading, "_check_order_rate_limit", _limited)
    calls = []

    async def _lifecycle(*a, **k):
        calls.append(1)
        return {"status": "success", "order_id": "o1", "filled_price": 1.0, "filled_quantity": 0.01}

    monkeypatch.setattr(trading, "_run_order_lifecycle", _lifecycle)
    body = _post(client, _headers())
    assert calls == []
    assert "rate limit" in str(body.get("errors"))


def _called(path: str, function: str) -> set[str]:
    tree = ast.parse((_REPO / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function:
            return {
                (n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", ""))
                for n in ast.walk(node)
                if isinstance(n, ast.Call)
            }
    raise AssertionError(f"{function} not found in {path}")


@pytest.mark.parametrize(
    ("path", "function"),
    [("api/trading.py", "place_order"), ("api/trading.py", "hedge_position"), ("api/graphql_schema.py", "place_order")],
)
def test_every_order_route_uses_the_shared_function_and_no_hand_list(path, function):
    called = _called(path, function)
    assert "place_order_for_user" in called, f"{path}::{function} does not call place_order_for_user"
    assert "_run_gate" not in called and "_run_order_lifecycle" not in called, (
        f"{path}::{function} re-lists the gates or the lifecycle instead of sharing them"
    )
