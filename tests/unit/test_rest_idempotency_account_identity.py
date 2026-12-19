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
@pytest.mark.parametrize("result", ["error", "missing", "wrapper", "subclass", "replaced_method", "replaced_market"])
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
        if result == "replaced_market":
            broker = PaperTradingBroker(user_id="alice")
            broker.place_market_order = AsyncMock()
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
    monkeypatch.setattr(trading._idem, "_redis", lambda: None)
    monkeypatch.setattr(trading._idem, "_local", {})
    monkeypatch.setattr(account_registry, "get_account_registry", lambda: SimpleNamespace(resolve=resolve))
    order, user = _inputs()
    full = trading._idem._full_key(user.sub, "request-key")

    async def stop_after_claim(*args):
        assert full in trading._idem._local
        raise RuntimeError("local claim observed")

    monkeypatch.setattr(trading, "_run_gate_async", stop_after_claim)
    with pytest.raises(RuntimeError, match="local claim observed"):
        await trading._run_order_lifecycle(order, user, idempotency_key="request-key", source="test")
    assert full not in trading._idem._local  # pre-submit failure releases only this claim
    resolve.assert_awaited_once_with("alice")


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["live", "other_paper", "replace_market", "replace_order"])
async def test_local_claim_cannot_follow_changed_submission_target(monkeypatch, change):
    from execution import broker_call

    original = PaperTradingBroker(user_id="alice")
    other = PaperTradingBroker(user_id="alice") if change == "other_paper" else Mock()
    current = SimpleNamespace(broker=original)
    registry_resolve = AsyncMock(return_value=SimpleNamespace(broker=original))
    monkeypatch.setattr(account_registry, "get_account_registry", lambda: SimpleNamespace(resolve=registry_resolve))
    monkeypatch.setattr(trading._idem, "redis_available", lambda: False)
    monkeypatch.setattr(trading._idem, "_redis", lambda: None)
    monkeypatch.setattr(trading._idem, "_local", {})
    monkeypatch.setattr(trading, "_resolve_account", AsyncMock(side_effect=lambda _: current))
    monkeypatch.setattr(trading, "_run_gate_async", AsyncMock())
    monkeypatch.setattr(trading, "_apply_risk_checks", AsyncMock())
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **kw: "decision")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **kw: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **kw: None)
    calls = AsyncMock()
    monkeypatch.setattr(broker_call, "call_broker", calls)

    async def change_before_submit(*_args):
        if change in {"live", "other_paper"}:
            current.broker = other
        elif change == "replace_market":
            original.place_market_order = AsyncMock()
        else:
            original.place_order = Mock()

    monkeypatch.setattr(trading, "_find_open_position_by_symbol", change_before_submit)
    order, user = _inputs()
    with pytest.raises(HTTPException) as caught:
        await trading._run_order_lifecycle(order, user, idempotency_key="key", source="test")
    assert caught.value.status_code == 503
    calls.assert_not_awaited()
    assert trading._LOCAL_PAPER_SUBMISSION.get() is None


@pytest.mark.asyncio
async def test_local_claim_uses_the_checked_paper_entry_and_resets_context(monkeypatch):
    from execution import broker_call

    broker = PaperTradingBroker(user_id="alice")
    monkeypatch.setattr(
        account_registry,
        "get_account_registry",
        lambda: SimpleNamespace(resolve=AsyncMock(return_value=SimpleNamespace(broker=broker))),
    )
    monkeypatch.setattr(trading._idem, "redis_available", lambda: False)
    monkeypatch.setattr(trading._idem, "_redis", lambda: None)
    monkeypatch.setattr(trading._idem, "_local", {})
    monkeypatch.setattr(trading, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker)))
    monkeypatch.setattr(trading, "_run_gate_async", AsyncMock())
    monkeypatch.setattr(trading, "_apply_risk_checks", AsyncMock())
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **kw: "decision")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **kw: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **kw: None)
    monkeypatch.setattr(trading, "_find_open_position_by_symbol", AsyncMock(return_value=None))
    monkeypatch.setattr(trading, "_record_fill", AsyncMock(return_value={"status": "filled", "order_id": "order"}))
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a: True))
    call = AsyncMock(return_value=SimpleNamespace())
    monkeypatch.setattr(broker_call, "call_broker", call)
    order, user = _inputs()
    result = await trading._run_order_lifecycle(order, user, idempotency_key="key", source="test")
    assert result["order_id"] == "order"
    assert call.await_args.args[0] == broker.place_market_order
    assert trading._LOCAL_PAPER_SUBMISSION.get() is None
