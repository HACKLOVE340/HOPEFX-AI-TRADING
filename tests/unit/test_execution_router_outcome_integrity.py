"""A submission with possible exposure must never be rerouted to another venue."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from execution.smart_router import SmartRouter


def router_with(reply):
    router = SmartRouter(algo_manager=SimpleNamespace(set_broker_submit_fn=Mock()))
    primary = AsyncMock(return_value=reply)
    secondary = AsyncMock(
        return_value={
            "status": "filled",
            "fill_price": 2010.0,
            "quantity": 2.0,
            "order_id": "second",
        }
    )
    router.add_broker("primary", SimpleNamespace(place_order=primary))
    router.add_broker("secondary", SimpleNamespace(place_order=secondary))
    return router, primary, secondary


async def submit(router):
    from risk import approval_tokens

    approval_tokens.reset_for_testing()
    assert approval_tokens.issue("rat-outcome", "XAUUSD", "long", 2.0)
    return await router._execute_with_fallback(
        {
            "risk_approval_token": "rat-outcome",
            "decision_id": "outcome-test",
            "symbol": "XAUUSD",
            "direction": "long",
            "quantity": 2.0,
            "mid_price": 2000.0,
            "ask": 2001.0,
        },
        [("primary", 1.0), ("secondary", 0.5)],
        None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        {"status": "partial", "quantity": 1.0},
        {"status": "pending"},
        {"status": "unknown"},
        {},
        None,
    ],
)
async def test_uncertain_or_partial_reply_never_reroutes(reply):
    router, primary, secondary = router_with(reply)
    await submit(router)
    primary.assert_awaited_once()
    secondary.assert_not_awaited()
    assert router._total_filled == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        ConnectionError("lost response"),
        RuntimeError("after submit"),
        ValueError("malformed response"),
    ],
)
async def test_submission_exception_is_unknown_not_rejection(exc):
    router, primary, secondary = router_with({})
    primary.side_effect = exc
    result = await submit(router)
    assert result["status"] == "unknown"
    secondary.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_rejection_can_fall_back():
    router, _, secondary = router_with({"status": "rejected"})
    result = await submit(router)
    assert result["order_id"] == "second"
    secondary.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        {"status": "filled", "quantity": 2.0, "order_id": "first"},
        {"status": "filled", "fill_price": float("nan"), "quantity": 2.0, "order_id": "first"},
        {"status": "filled", "fill_price": 2010.0, "quantity": True, "order_id": "first"},
        {"status": "filled", "fill_price": 2010.0, "quantity": 2.0},
    ],
)
async def test_missing_execution_evidence_cannot_increment_fill_counter(reply):
    router, _, secondary = router_with(reply)
    result = await submit(router)
    assert result["status"] == "unknown"
    assert router._total_filled == 0
    secondary.assert_not_awaited()
