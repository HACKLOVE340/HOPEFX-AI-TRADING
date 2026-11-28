# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A GraphQL ``placeOrder`` that reduces an opposite paper position posts a close.

Lane 2 item 9 fixed this for ``POST /orders``: ``_run_order_lifecycle`` reads
the broker's open position for the symbol BEFORE routing the order and hands it
to ``_record_fill`` as ``pre_order_position``, which classifies an opposite-side
fill as a close/reduce. GraphQL ``placeOrder`` called ``_record_fill`` itself
without that snapshot, so every reducing fill placed through GraphQL was still
posted as a fresh ``trade_open``.

Commit ``cc2d2e1a1`` ("REST, hedge and GraphQL placeOrder place orders through
one shared function") moved the resolver onto ``place_order_for_user``, so the
snapshot is now taken on this path too. Nothing here pinned that: these tests
drive the REAL resolver over HTTP into the REAL lifecycle and the REAL
``_record_fill``, with a real paper broker, and spy only on the one shared
ledger writer, mirroring ``test_rest_order_closes_opposite_paper_position.py``.
They fail if the lifecycle stops passing the snapshot (proved by making it pass
``pre_order_position=None``).
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

USER = "u-lane2-gql-close"


@pytest.fixture(autouse=True)
def _revocation_store():
    from auth.service import _blacklist
    from tests.support.revocation_store import revocation_store_installed

    with revocation_store_installed(_blacklist):
        yield


@pytest.fixture(autouse=True)
def _clean_state():
    from api import trading
    from core import idempotency
    from execution.position_manager import position_manager as _pm

    idempotency.reset_for_testing()
    trading._reset_order_rl_cache()
    _pm._positions.pop("XAUUSD", None)
    yield
    _pm._positions.pop("XAUUSD", None)
    trading._reset_order_rl_cache()
    idempotency.reset_for_testing()


def _token() -> dict[str, str]:
    from auth.jwt import ALGORITHM, JWT_AUDIENCE, JWT_ISSUER, _get_secret

    now = int(time.time())
    token = pyjwt.encode(
        {
            "sub": USER,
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
    return {"Authorization": f"Bearer {token}"}


async def _async_noop(*_a, **_k):
    return None


@pytest.fixture
def gql(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "graphql-close-test-secret-min-32-chars-long")
    monkeypatch.setenv("APP_ENV", "test")
    from api import trading
    from api.graphql_schema import graphql_router
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _fn):
        return None

    posted: list[dict] = []

    import finance.fill_posting as fp

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(trading, "app_state", None)
    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_check_order_rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _async_noop)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)

    app = FastAPI()
    app.include_router(graphql_router, prefix="/graphql")
    client = TestClient(app, raise_server_exceptions=False)

    def place(side: str, lots: float):
        query = (
            f'mutation {{ placeOrder(symbol: "XAUUSD", side: "{side}", lots: {lots}) {{ placed orderId message }} }}'
        )
        body = client.post("/graphql", json={"query": query}, headers=_token()).json()
        assert not body.get("errors"), body
        assert body["data"]["placeOrder"]["placed"] is True, body
        return body

    return SimpleNamespace(place=place, broker=broker, posted=posted)


def _opens(posted):
    return [p for p in posted if p.get("entry_type") == "trade_open"]


def _closes(posted):
    return [p for p in posted if p.get("entry_type") == "trade_close"]


def test_a_reducing_graphql_order_posts_a_close_not_an_open(gql):
    opening_position_id = gql.broker.positions["XAUUSD"].id
    gql.broker.update_market_price("XAUUSD", 2010.0)

    gql.place("SELL", 0.5)

    assert not _opens(gql.posted), "a reducing opposite fill must NOT be posted as a fresh trade_open"
    (close,) = _closes(gql.posted)
    # The same figures REST's equivalent test asserts: open 2 @ 2000 (fee 14.0),
    # closing 0.5 @ 2010 -> gross 5.0, exit fee 3.5.
    assert close["side"] == "SELL"
    assert close["realized_pnl"] == pytest.approx(5.0)
    assert close["commission"] == pytest.approx(3.5), "the EXIT fee only"
    assert close["entry_commission"] == pytest.approx(14.0), "the WHOLE position's fee"
    assert close["pnl_basis"] == "gross"
    assert close["order_ref"] == opening_position_id


def test_a_full_graphql_close_posts_a_close(gql):
    gql.broker.update_market_price("XAUUSD", 2010.0)

    gql.place("SHORT", 2.0)

    assert not _opens(gql.posted)
    (close,) = _closes(gql.posted)
    assert close["quantity"] == pytest.approx(2.0)
    assert close["realized_pnl"] == pytest.approx(20.0)
    assert not gql.broker.positions


def test_a_same_side_graphql_add_is_still_an_open(gql):
    gql.broker.update_market_price("XAUUSD", 2010.0)

    gql.place("BUY", 0.5)

    (opened,) = _opens(gql.posted)
    assert opened["side"] == "BUY"
    assert not _closes(gql.posted)


def test_a_reversing_graphql_order_posts_a_close_and_an_open_of_the_remainder(gql):
    """Long 2.0, GraphQL SELL 3.0: the long's close plus SELL 1.0, never trade_open 3.0.

    Same split as REST (``test_a_reversing_fill_posts_a_close_and_an_open.py``):
    both go through place_order_for_user -> _run_order_lifecycle -> _record_fill.
    """
    from decimal import Decimal

    opening_position_id = gql.broker.positions["XAUUSD"].id
    gql.broker.update_market_price("XAUUSD", 2010.0)

    gql.place("SELL", 3.0)

    (close,) = _closes(gql.posted)
    assert close["order_ref"] == opening_position_id
    assert close["quantity"] == pytest.approx(2.0)
    assert close["realized_pnl"] == pytest.approx(20.0)
    assert close["commission"] == pytest.approx(14.0), "exit fee of the closed 2.0 (7.0 per lot)"
    (opened,) = _opens(gql.posted)
    assert opened["side"] == "SELL"
    assert opened["quantity"] == pytest.approx(1.0)
    assert opened["commission"] == pytest.approx(7.0)
    assert Decimal(str(close["commission"])) + Decimal(str(opened["commission"])) == Decimal("21.0")
    held = gql.broker.positions["XAUUSD"]
    assert held.quantity == pytest.approx(1.0)
    assert str(held.id) == opened["order_ref"]
