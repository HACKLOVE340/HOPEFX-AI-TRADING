"""A missing idempotency store cannot turn an unknown account into paper."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from api import trading
from api.auth import TokenPayload
from brokers.paper_trading import PaperTradingBroker
from core import account_registry

pytestmark = pytest.mark.unit


def _inputs():
    return trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1), TokenPayload(sub="alice", role="trader")


@pytest.mark.asyncio
@pytest.mark.parametrize("result", ["error", "missing", "wrapper", "subclass", "replaced_method"])
async def test_unknown_paper_identity_refuses_redis_fallback(monkeypatch, result):
    class Wrapped:
        pass

    class PaperSubclass(PaperTradingBroker):
        pass

    if result == "error":
        resolve = AsyncMock(side_effect=RuntimeError("account store unavailable"))
    else:
        broker = {"missing": None, "wrapper": Wrapped(), "subclass": PaperSubclass(user_id="alice")}.get(result)
        if result == "replaced_method":
            broker = PaperTradingBroker(user_id="alice")
            broker.place_order = Mock()
        resolve = AsyncMock(return_value=SimpleNamespace(broker=broker))
    monkeypatch.setattr(trading._idem, "redis_available", lambda: False)
    begin = Mock(side_effect=AssertionError("must not claim a key for an unverified broker"))
    monkeypatch.setattr(trading._idem, "begin", begin)
    monkeypatch.setattr(account_registry, "get_account_registry", lambda: SimpleNamespace(resolve=resolve))
    order, user = _inputs()
    with pytest.raises(HTTPException) as refused:
        await trading._run_order_lifecycle(order, user, idempotency_key="request-key", source="test")
    assert refused.value.status_code == 503
    begin.assert_not_called()
    resolve.assert_awaited_once_with("alice")


@pytest.mark.asyncio
async def test_verified_direct_paper_account_can_reach_local_idempotency(monkeypatch):
    broker = PaperTradingBroker(user_id="alice")
    resolve = AsyncMock(return_value=SimpleNamespace(broker=broker))
    monkeypatch.setattr(trading._idem, "redis_available", lambda: False)
    begin = Mock(side_effect=RuntimeError("local store reached"))
    monkeypatch.setattr(trading._idem, "begin", begin)
    monkeypatch.setattr(account_registry, "get_account_registry", lambda: SimpleNamespace(resolve=resolve))
    order, user = _inputs()
    with pytest.raises(RuntimeError, match="local store reached"):
        await trading._run_order_lifecycle(order, user, idempotency_key="request-key", source="test")
    begin.assert_called_once()
