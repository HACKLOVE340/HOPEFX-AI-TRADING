"""``POST /positions/{id}/hedge`` places the opposite side and reports only what the broker confirmed.

Found 2026-11-11 while extending the modify/close confirmation repair to the hedge
paths (see CLAUDE.md, "Hedge, engine and router outcomes").

* The side was read with ``str(side).lower() in ("long", "buy")``. Every adapter's
  ``brokers.base.Position`` normalises ``side`` to ``OrderSide.BUY``, whose ``str()``
  is ``"OrderSide.BUY"`` — so a LONG position was "hedged" with another BUY,
  doubling the exposure the user asked to neutralise. A position with no side was
  silently assumed long.
* The broker's answer was never read: a REJECTED order, an unverified fill and a
  bare acknowledgement all came back ``{"status": "ok"}``.

The side is now ``core.side.normalise_side`` (the owner's one vocabulary, §A9) and
the answer is read by the same ``_record_fill`` the order route uses.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user, require_role

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_order_rate_limit(monkeypatch):
    """The hedge route carries the order rate limit (same as POST /orders), and
    every test here hedges as the same user; start each one with an empty window.

    The window lives in Redis when ``REDIS_URL`` names a server (CI's redis service does), and
    ``_reset_order_rl_cache`` clears only the in-memory fallback — so with a server the eleventh
    hedge in a minute, as the same user, was refused ``429 max 10 orders per 60s`` and seven of
    these tests failed on hosted run 47319785208. These tests are about the hedge, not the
    limiter, so they use the in-memory window (the limiter has its own tests); the production
    limit and the production Redis path are untouched."""
    import api.trading as trading_mod

    monkeypatch.setattr(trading_mod, "_get_redis_client", lambda: None)
    trading_mod._reset_order_rl_cache()
    yield
    trading_mod._reset_order_rl_cache()


def _client() -> TestClient:
    from api.trading import router as trading_router

    app = FastAPI()
    user = TokenPayload(sub="hedge-trader", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.include_router(trading_router)
    return TestClient(app, raise_server_exceptions=False)


def _position(side, quantity=2.0):
    from brokers.base import Position

    return Position(
        symbol="XAUUSD",
        side=side,
        quantity=quantity,
        entry_price=2000.0,
        current_price=2001.0,
        unrealized_pnl=0.0,
        id="pos-1",
    )


def _fill(status="filled", quantity=2.0, price=2001.0, order_id="H-1"):
    """What ``BrokerConnector.place_market_order`` returns for every adapter."""
    from brokers.base import MarketOrderResult

    return MarketOrderResult(
        order_id=order_id,
        status=status,
        filled_quantity=quantity,
        average_fill_price=price,
    )


def _hedge(position, placed):
    import api.trading as trading_mod

    broker = MagicMock()
    broker.get_positions = AsyncMock(return_value=[position])
    broker.place_market_order = (
        AsyncMock(side_effect=placed) if isinstance(placed, BaseException) else AsyncMock(return_value=placed)
    )
    patches = [
        patch.object(trading_mod, "app_state", SimpleNamespace(broker=broker)),
        patch.object(
            trading_mod,
            "_resolve_account",
            AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True)),
        ),
        patch.object(trading_mod, "_check_kill_switch", return_value=None),
        # A MagicMock is not a PaperTradingBroker, so the live deployment gate
        # runs at submission; it is exercised by its own tests.
        patch.object(trading_mod, "_check_live_deployment_gates", return_value=None),
        # The hedge route now runs the SAME pre-trade gate stack as POST /orders.
        # These tests are about the hedge's direction and its answer handling, not
        # about subscription or authority policy, so those gates are permitted
        # here; each has its own tests. The safety kernel is deliberately NOT
        # stubbed — see test_a_hedge_without_an_idempotency_key_is_refused_live.
        patch.object(trading_mod, "_check_subscription_gate", return_value=None),
        patch.object(trading_mod, "_check_trading_paused", return_value=None),
        patch.object(trading_mod, "_check_synthetic_data_source", return_value=None),
        patch.object(trading_mod, "_check_authority_ladder", return_value=None),
        patch.object(trading_mod, "_admit_order_safety", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_validate_order", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_apply_risk_checks", AsyncMock(return_value=None)),
        patch.object(trading_mod, "_record_decision", return_value="dec-1"),
        patch.object(trading_mod, "_log_compliance", return_value=None),
        patch.object(trading_mod, "_notify_paper_gate_and_online_learner", return_value=None),
    ]
    for p in patches:
        p.start()
    try:
        resp = _client().post("/api/trading/positions/pos-1/hedge")
    finally:
        for p in reversed(patches):
            p.stop()
    return resp, broker


class TestTheHedgeIsTheOppositeSide:
    @pytest.mark.parametrize("side", ["long", "LONG", "buy", "BUY"])
    def test_a_long_position_is_hedged_with_a_sell(self, side):
        resp, broker = _hedge(_position(side), _fill())

        assert resp.status_code == 200, resp.text
        sent = broker.place_market_order.await_args.kwargs["side"]
        assert sent == "sell", f"a long position was hedged with {sent!r} — that doubles the exposure"

    @pytest.mark.parametrize("side", ["short", "SHORT", "sell", "SELL"])
    def test_a_short_position_is_hedged_with_a_buy(self, side):
        resp, broker = _hedge(_position(side), _fill())

        assert resp.status_code == 200, resp.text
        assert broker.place_market_order.await_args.kwargs["side"] == "buy"

    def test_a_position_with_no_recognisable_side_is_not_hedged(self):
        position = SimpleNamespace(id="pos-1", symbol="XAUUSD", side=None, quantity=2.0)

        resp, broker = _hedge(position, _fill())

        assert resp.status_code == 409, resp.text
        broker.place_market_order.assert_not_awaited()


class TestTheHedgeReportsOnlyAConfirmedFill:
    def test_a_confirmed_fill_is_ok(self):
        resp, _ = _hedge(_position("long"), _fill())

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "ok"
        assert body["hedge_order"]["filled_quantity"] == 2.0
        assert body["hedged_position_id"] == "pos-1"

    def test_a_rejected_hedge_is_not_ok(self):
        resp, _ = _hedge(_position("long"), _fill(status="rejected"))

        assert resp.status_code == 400, resp.text
        assert "rejected" in resp.json()["detail"].lower()

    def test_an_unverified_fill_is_an_unknown_outcome(self):
        resp, _ = _hedge(_position("long"), _fill(price=None))

        assert resp.status_code == 502, resp.text
        assert "unknown" in str(resp.json()["detail"]).lower()

    def test_a_partial_hedge_is_reported_as_partial(self):
        resp, _ = _hedge(_position("long", quantity=2.0), _fill(status="partial", quantity=0.5))

        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "partial"
        assert resp.json()["hedge_order"]["filled_quantity"] == 0.5

    def test_an_accepted_but_unfilled_hedge_is_not_ok(self):
        resp, _ = _hedge(_position("long"), _fill(status="pending", quantity=0.0, price=None))

        assert resp.status_code == 202, resp.text
        assert resp.json()["status"] == "pending"

    def test_a_broker_exception_is_an_unknown_outcome(self):
        resp, _ = _hedge(_position("long"), RuntimeError("connection reset"))

        assert resp.status_code == 502, resp.text


class TestTheHedgeIsSubjectToTheSameControlsAsAnOrder:
    """A hedge is a NEW exposure, so it must clear the same gates as an order.

    This route used to call `_route_to_broker()` directly. Everything between the
    pre-trade gates and the returned fill — the idempotency claim, the safety
    kernel, order validation, the risk manager, the CVaR gate, the compliance log,
    the durable order-intent journal and the decision ledger — was simply skipped
    for hedges. Doubling a book on the opposite side is a trade; "it's only a
    hedge" was never a reason for it to be trusted.
    """

    def test_a_hedge_runs_the_safety_kernel(self):
        import api.trading as trading_mod

        broker = MagicMock()
        broker.get_positions = AsyncMock(return_value=[_position("long")])
        broker.place_market_order = AsyncMock(return_value=_fill())
        safety = AsyncMock(return_value=None)
        patches = [
            patch.object(trading_mod, "app_state", SimpleNamespace(broker=broker)),
            patch.object(
                trading_mod, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True))
            ),
            patch.object(trading_mod, "_check_kill_switch", return_value=None),
            patch.object(trading_mod, "_check_subscription_gate", return_value=None),
            patch.object(trading_mod, "_check_trading_paused", return_value=None),
            patch.object(trading_mod, "_check_synthetic_data_source", return_value=None),
            patch.object(trading_mod, "_check_live_deployment_gates", return_value=None),
            patch.object(trading_mod, "_check_authority_ladder", return_value=None),
            patch.object(trading_mod, "_admit_order_safety", safety),
            patch.object(trading_mod, "_validate_order", AsyncMock(return_value=None)),
            patch.object(trading_mod, "_apply_risk_checks", AsyncMock(return_value=None)),
            patch.object(trading_mod, "_record_decision", return_value="dec-1"),
            patch.object(trading_mod, "_log_compliance", return_value=None),
            patch.object(trading_mod, "_notify_paper_gate_and_online_learner", return_value=None),
        ]
        for p in patches:
            p.start()
        try:
            _client().post("/api/trading/positions/pos-1/hedge")
        finally:
            for p in reversed(patches):
                p.stop()

        assert safety.await_count == 1, "the hedge reached the broker without the safety kernel admitting it"

    def test_a_live_hedge_without_an_idempotency_key_is_refused(self):
        """The kernel requires a key for live orders. Before this fix a hedge had
        no way to supply one AND never consulted the kernel, so it went through."""
        import api.trading as trading_mod

        broker = MagicMock()
        broker.get_positions = AsyncMock(return_value=[_position("long")])
        broker.place_market_order = AsyncMock(return_value=_fill())
        patches = [
            patch.object(trading_mod, "app_state", SimpleNamespace(broker=broker)),
            patch.object(
                trading_mod, "_resolve_account", AsyncMock(return_value=SimpleNamespace(broker=broker, isolated=True))
            ),
            patch.object(trading_mod, "_check_kill_switch", return_value=None),
            patch.object(trading_mod, "_check_subscription_gate", return_value=None),
            patch.object(trading_mod, "_check_trading_paused", return_value=None),
            patch.object(trading_mod, "_check_synthetic_data_source", return_value=None),
            patch.object(trading_mod, "_check_live_deployment_gates", return_value=None),
            patch.object(trading_mod, "_check_authority_ladder", return_value=None),
        ]
        for p in patches:
            p.start()
        try:
            resp = _client().post("/api/trading/positions/pos-1/hedge")
        finally:
            for p in reversed(patches):
                p.stop()

        assert resp.status_code == 503, resp.text
        assert "idempotency" in resp.text.lower()
        broker.place_market_order.assert_not_awaited()


def test_the_hedge_route_has_no_private_path_to_the_broker():
    """Source guard: the module must not submit a hedge around the lifecycle.

    A future edit could reintroduce the bypass without tripping any behavioural
    test if the tests happen to stub the lifecycle. Pinning the absence of the
    direct call is what makes the class-level guarantee hold.
    """
    import ast
    import inspect

    import api.trading as trading_mod

    tree = ast.parse(inspect.getsource(trading_mod).lstrip())
    hedge = next(
        node for node in ast.walk(tree) if isinstance(node, ast.AsyncFunctionDef) and node.name == "hedge_position"
    )
    direct = [
        node
        for node in ast.walk(hedge)
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_route_to_broker"
    ]
    assert not direct, "hedge_position submits to the broker directly, bypassing the order lifecycle"
