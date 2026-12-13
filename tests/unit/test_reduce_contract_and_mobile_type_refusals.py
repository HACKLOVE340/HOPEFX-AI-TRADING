"""Codex re-review of PR #434 at 950cb99da: four fail-open paths.

1. A partial reduce lowered the position manager's quantity by the fill without
   checking that the manager tracked what the broker held before the order
   (tracked 10, broker 8, reduce 3: manager 7, broker 5) and answered "reduced".
2. With commission 0 the paper broker never read the contract spec, so a symbol
   with no spec row (XPTUSD) filled; margin only found the gap afterwards.
3. Mobile LIMIT/STOP orders passed the schema and were always refused later by
   the market-only REST order path (422) -- an advertised type that never works.
4. ``AsyncRedisStateStore.save_position`` / ``remove_position`` logged and
   swallowed a write failure, so the position manager reported a reduce (or an
   open, or a close) as recorded while Redis kept the old exposure.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


# -- 1. reduce only what is proven tracked ------------------------------------


def _pm():
    from execution.position_manager import PositionManager

    return PositionManager()


def _record(t, **over):
    kw = {
        "closing_side": "SELL",
        "closed_side": "BUY",
        "filled_quantity": 3.0,
        "pre_order_quantity": 8.0,
        "fill_price": 2010.0,
        "closed_position_id": "p1",
    }
    kw.update(over)
    return asyncio.run(t._record_close_in_position_manager("XAUUSD", **kw))


def test_a_reduce_of_a_mistracked_position_is_unresolved_and_changes_nothing(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod

    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=10.0, entry_price=2000.0, position_id="p1"))
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    state, err = _record(t)  # broker held 8 before the order; the manager tracks 10
    assert state == "unresolved"
    assert "10" in err and "8" in err
    assert pm.get_position("XAUUSD").quantity == 10.0


def test_a_reduce_of_a_matching_position_is_still_recorded(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod

    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=8.0, entry_price=2000.0, position_id="p1"))
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    assert _record(t) == ("reduced", None)
    assert pm.get_position("XAUUSD").quantity == pytest.approx(5.0)


def test_a_reduce_with_no_pre_order_quantity_is_unresolved(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod

    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=8.0, entry_price=2000.0, position_id="p1"))
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    state, _ = _record(t, pre_order_quantity=None)
    assert state == "unresolved"
    assert pm.get_position("XAUUSD").quantity == 8.0


# -- 2. no contract spec, no paper fill ----------------------------------------


def test_a_symbol_without_a_contract_spec_is_refused_before_any_fill():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker, StalePriceError

    broker = PaperTradingBroker(initial_balance=10_000.0, slippage_model="zero", commission_per_lot=0.0)
    broker.connected = True
    broker.update_market_price("XPTUSD", 950.0)
    balance = broker.balance
    with pytest.raises(StalePriceError, match="no contract spec"):
        broker.place_order("XPTUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    assert broker.positions == {} and broker.orders == {} and broker.balance == balance


def test_the_order_route_answers_a_missing_contract_spec_with_422():
    from unittest import mock

    from fastapi import HTTPException

    from api import trading

    async def refuse(*_a, **_k):
        from brokers.paper_trading import ContractSpecMissing

        raise ContractSpecMissing("no contract spec for 'XAGUSD'; refusing to fill")

    with mock.patch.object(trading, "_user_broker_call", refuse):
        order = trading.OrderRequest(symbol="XAGUSD", side="buy", quantity=1)
        with pytest.raises(HTTPException) as excinfo:
            asyncio.new_event_loop().run_until_complete(trading._route_to_broker(order, "probe-user"))
    assert excinfo.value.status_code == 422
    assert excinfo.value.detail["error"] == "no_contract_spec"


# -- 3. mobile LIMIT/STOP refused up front ------------------------------------


@pytest.mark.parametrize("order_type", ["LIMIT", "STOP"])
def test_mobile_limit_and_stop_are_refused_before_the_order_path(monkeypatch, order_type):
    import time
    import uuid

    import jwt
    from fastapi.testclient import TestClient

    secret = "mobile-order-type-test-secret-at-least-32-chars"  # pragma: allowlist secret
    monkeypatch.setenv("SECURITY_JWT_SECRET", secret)
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    import mobile.api_v2 as m
    from auth.jwt import JWT_AUDIENCE, JWT_ISSUER

    calls = []

    async def handler(*a):
        calls.append(a)
        return {"status": "filled"}

    monkeypatch.setattr(m, "ORDER_HANDLER", handler)
    import auth.service as svc

    monkeypatch.setattr(svc, "is_access_token_revoked", lambda jti: False)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "user-1",
            "type": "access",
            "role": "trader",
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + 300,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        secret,
        algorithm="HS256",
    )
    srv = m.MobileAPIServer(jwt_secret=secret, broker=None)
    body = {"symbol": "XAUUSD", "side": "BUY", "order_type": order_type, "quantity": 1.0, "price": 2000.0}
    r = TestClient(srv.app).post("/api/v2/orders", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 422, r.text
    assert "market" in r.text.lower() and "not sent" in r.text.lower()
    assert calls == []


# -- 4. a failed position write is not a recorded one --------------------------


class _DownRedis:
    async def set(self, *a, **k):
        raise OSError("connection refused")

    async def sadd(self, *a, **k):
        raise OSError("connection refused")

    async def delete(self, *a, **k):
        raise OSError("connection refused")

    async def srem(self, *a, **k):
        raise OSError("connection refused")


def test_the_async_store_raises_a_failed_position_write():
    from execution.redis_state import AsyncRedisStateStore

    store = AsyncRedisStateStore(_DownRedis())
    with pytest.raises(RuntimeError, match="save_position"):
        asyncio.run(store.save_position({"symbol": "XAUUSD", "quantity": 1.0}))
    with pytest.raises(RuntimeError, match="remove_position"):
        asyncio.run(store.remove_position("XAUUSD"))


def test_a_reduce_whose_save_fails_is_not_reported_recorded(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod
    from execution.redis_state import AsyncRedisStateStore

    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=8.0, entry_price=2000.0, position_id="p1"))
    pm._redis_store = AsyncRedisStateStore(_DownRedis())
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    state, err = _record(t)
    assert state == "unresolved"
    assert "save_position" in err
    # The broker reduced it: the manager keeps 5, not a phantom 8, and the stale
    # persisted state is recorded (test_a_closed_position_is_not_resurrected_by_a_failed_write).
    assert pm.get_position("XAUUSD").quantity == pytest.approx(5.0)
    assert "XAUUSD" in pm.unresolved_persistence()


# -- 1b. no spec row: a close still fills, margin is not invented -------------
# Independent review of ab440644e: the spec check above refused EVERY order, so
# a restored XPTUSD position could not be closed, its stop could not fire, and
# the account reported margin_used == equity for a figure nobody measured.


def _restored_no_spec_broker(commission_per_lot=0.0):
    from datetime import UTC, datetime

    from brokers.base import OrderSide, Position
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=10_000.0, slippage_model="zero", commission_per_lot=commission_per_lot)
    # These tests put positions straight into memory to model a book the spec
    # cannot price. With a reachable Redis (CI has one) every account operation
    # first restores the shared snapshot, which never held them, so they vanish
    # and the test measures an empty book. Margin is under test, not persistence.
    broker._redis_state = None
    broker.connected = True
    broker.update_market_price("XPTUSD", 950.0)
    broker.positions["XPTUSD"] = Position(
        id="r1",
        symbol="XPTUSD",
        side=OrderSide.BUY,
        quantity=1.0,
        entry_price=900.0,
        current_price=950.0,
        unrealized_pnl=50.0,
        timestamp=datetime.now(UTC),
    )
    return broker


def test_a_restored_position_without_a_spec_row_can_be_closed():
    broker = _restored_no_spec_broker()
    assert broker.close_position("XPTUSD") is True
    assert "XPTUSD" not in broker.positions
    assert broker.balance == pytest.approx(10_050.0)


def test_a_partial_reduce_without_a_spec_row_fills_and_marks_the_fee_unmeasured():
    from brokers.base import OrderSide, OrderType

    broker = _restored_no_spec_broker(commission_per_lot=7.0)
    order = broker.place_order("XPTUSD", OrderSide.SELL, OrderType.MARKET, 0.4)
    assert broker.positions["XPTUSD"].quantity == pytest.approx(0.6)
    assert order.commission == 0.0 and order.metadata.get("fee_unmeasured") is True


@pytest.mark.parametrize(("side", "qty"), [("BUY", 1.0), ("SELL", 1.5)])
def test_adding_to_or_reversing_a_no_spec_position_is_still_refused(side, qty):
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import ContractSpecMissing

    broker = _restored_no_spec_broker()
    with pytest.raises(ContractSpecMissing):
        broker.place_order("XPTUSD", OrderSide[side], OrderType.MARKET, qty)
    assert broker.positions["XPTUSD"].quantity == 1.0 and broker.orders == {}


def test_margin_of_a_no_spec_position_is_unmeasured_not_invented():
    broker = _restored_no_spec_broker()
    info = broker._get_account_info_sync()
    assert info.margin_unmeasured_symbols == ("XPTUSD",)
    assert info.margin_used == 0.0  # nothing measured; not the whole equity
    assert info.margin_available == 0.0  # fail closed for new risk


def test_the_stop_of_a_no_spec_position_still_fires():
    broker = _restored_no_spec_broker()
    broker.positions["XPTUSD"].stop_loss = 920.0
    broker.update_market_price("XPTUSD", 910.0)
    assert "XPTUSD" not in broker.positions
    assert broker.balance == pytest.approx(10_010.0)
