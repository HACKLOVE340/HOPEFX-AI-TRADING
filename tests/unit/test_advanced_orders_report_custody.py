# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_advanced_orders_report_custody.py
==================================================
F-93: an advanced order was reported as submitted while nothing held it and
nothing monitored it.

Found while mapping `/api/orders/advanced/*` for the screen the operator does not
have (F-90's reachability instrument lists all four of its write routes as
unreferenced). Two separate mechanisms composed into one lie:

1. **Split brain.** ``core/startup_factories.init_advanced_order_manager`` builds
   an ``AdvancedOrderManager``, starts it with the deployment's broker, and puts
   it on ``app_state``; ``core/roadmap_event_wiring`` subscribes *that* instance
   to ticks. Every route in ``api/advanced_orders.py`` calls
   ``get_advanced_order_manager()`` — a second, module-level singleton that
   nobody ever starts. So an order submitted through the API is stored in a
   manager with no broker adapter, no tick subscription, ``_running`` False and
   no monitor loop; and the manager that *is* wired for ticks never sees it.

2. **A bare success.** ``submit_oco`` catches a failed native submission,
   logs a warning, and marks the order ACTIVE in memory anyway. The route then
   answers ``{"status": "success", "message": "OCO order submitted
   successfully."}`` — with nothing saying the broker does not hold it.

On a trading platform that is the worst shape a defect can take: the operator
believes a stop is in place. This file asserts the three claims that make the
reply honest — who holds the order, whether anything will monitor it, and a
refusal when the answer to both is "nobody".
"""

from __future__ import annotations

from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_API = _REPO_ROOT / "api" / "advanced_orders.py"

_OCO = {
    "position_id": "pos-1",
    "symbol": "XAU_USD",
    "side": "sell",
    "quantity": 1.0,
    "stop_loss_price": 2400.0,
    "take_profit_price": 2600.0,
}


@pytest.fixture
def manager():
    from execution.advanced_orders import AdvancedOrderManager

    return AdvancedOrderManager()


@pytest.mark.unit
class TestAnUnstartedManagerCannotHoldAnOrder:
    """An order nobody monitors is not protection — it must be refused by name."""

    @pytest.mark.asyncio
    async def test_the_manager_reports_no_custodian_when_it_never_started(self, manager):
        custody = manager.custody()
        assert custody["held_by"] == "none"
        assert custody["monitoring"] is False

    @pytest.mark.asyncio
    async def test_submitting_to_a_manager_nothing_monitors_is_refused(self, manager):
        from execution.advanced_orders import AdvancedOrderRefused

        with pytest.raises(AdvancedOrderRefused) as refused:
            await manager.submit_oco(user_id="alice", **_OCO)

        assert refused.value.reason == "no_custodian"
        assert refused.value.statement, "a named refusal with no explanation is not a refusal"
        # And nothing was filed: a refused order must not appear in the book.
        assert manager.get_active_orders(user_id="alice") == []

    @pytest.mark.asyncio
    async def test_the_refusal_names_both_halves_of_the_condition(self, manager):
        from execution.advanced_orders import AdvancedOrderRefused

        with pytest.raises(AdvancedOrderRefused) as refused:
            await manager.submit_trailing_stop(
                user_id="alice",
                position_id="pos-1",
                symbol="XAU_USD",
                side="sell",
                quantity=1.0,
                trail_distance_pips=20,
            )

        statement = refused.value.statement.lower()
        assert "broker" in statement and "monitor" in statement, statement


@pytest.mark.unit
class TestAStartedManagerReportsWhatItIs:
    @pytest.mark.asyncio
    async def test_a_deployment_with_no_broker_still_reports_platform_custody(self, manager):
        """With the monitor running, the platform holds the order — and says so."""
        await manager.start(broker=None)
        try:
            assert manager.custody()["held_by"] == "platform"
            assert manager.custody()["monitoring"] is True

            order_id = await manager.submit_oco(user_id="alice", **_OCO)
            order = manager.get_order(order_id, user_id="alice")
            assert order["native_broker_support"] is False
            assert order["custody"]["held_by"] == "platform"
            assert order["custody"]["monitoring"] is True
        finally:
            await manager.stop()


@pytest.mark.unit
class TestAFailedNativeAttemptIsNamedNotSwallowed:
    @pytest.mark.asyncio
    async def test_the_reason_the_broker_rejected_it_is_carried_on_the_order(self, manager):
        class PretendNativeBroker:
            """Advertises native OCO, then refuses when asked to place one.

            The adapter's capability probe is `hasattr(broker, "place_oco_order")`
            and it awaits that method, so the fake implements exactly that name.
            """

            async def place_oco_order(self, **_kwargs):
                raise RuntimeError("broker said no: instrument closed")

        await manager.start(broker=PretendNativeBroker())
        try:
            order_id = await manager.submit_oco(user_id="alice", **_OCO)
            order = manager.get_order(order_id, user_id="alice")

            assert order["native_broker_support"] is False
            assert "broker said no" in (order["native_error"] or ""), (
                "the broker's refusal was swallowed: the order now reads as platform-held "
                "with no record of why the broker does not hold it"
            )
            assert order["custody"]["held_by"] == "platform"
        finally:
            await manager.stop()


@pytest.mark.unit
class TestTheApiAnswersWithCustody:
    """The route is what the operator reads, so the manager's honesty must reach it.

    Driven through the router with the auth dependency overridden, not by reading
    the source: a source-text check passes the moment someone writes the word
    somewhere, which is the trap this repository records as "a file name is not
    evidence".
    """

    @staticmethod
    def _app():
        from fastapi import FastAPI

        from api.advanced_orders import router as orders_router
        from api.auth import TokenPayload, get_current_user

        app = FastAPI()
        app.include_router(orders_router)
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="trader")
        return app

    @staticmethod
    def _call(app, method: str, path: str, **kwargs):
        """One request through the ASGI stack, on a loop of its own."""
        import asyncio

        import httpx

        async def _send():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(_send())

    @staticmethod
    def _install(manager):
        """Point the application state and the singleton at `manager`, and satisfy the pre-trade gates.

        The install used to touch only the advanced-order manager, which made every test in this
        class depend on *some other test in the session* having happened to put a `RiskManager` on
        `app_state`: the route calls `enforce_pre_trade_gates()` before it ever consults custody, and
        that guard refuses with 503 "risk manager not initialised" when the attribute is missing. Run
        alone, `test_a_submission_nothing_holds_is_refused_by_name` therefore answered 503 where it
        asserts 409 -- a failure that vanished the instant the full suite ran first. The dependency was
        real and undeclared; here it is declared, saved, and restored, so this class proves the
        custody answer *and* leaves nothing behind for the next file to lean on.
        """
        from core.app_state import app_state
        from execution import advanced_orders as module
        from risk.manager import RiskManager

        previous = (
            getattr(app_state, "advanced_order_manager", None),
            hasattr(app_state, "advanced_order_manager"),
            module._manager,
            getattr(app_state, "risk_manager", None),
            hasattr(app_state, "risk_manager"),
        )
        app_state.advanced_order_manager = manager
        module._manager = manager
        if getattr(app_state, "risk_manager", None) is None:
            app_state.risk_manager = RiskManager()
        return previous

    @staticmethod
    def _restore(previous):
        from core.app_state import app_state
        from execution import advanced_orders as module

        state, had_state, singleton, risk_state, had_risk = previous
        module._manager = singleton
        if had_state:
            app_state.advanced_order_manager = state
        else:
            try:
                del app_state.advanced_order_manager
            except AttributeError:
                pass
        # Restored, not merely re-added: leaving the stand-in `RiskManager` in place is how the next
        # file in the process learns to rely on this one.
        if had_risk:
            app_state.risk_manager = risk_state
        else:
            try:
                del app_state.risk_manager
            except AttributeError:
                pass

    def test_the_pre_trade_gate_answers_before_custody_when_risk_state_is_missing(self):
        """Order of refusals, asserted rather than assumed.

        Custody is the caller's question and the gate is the platform's, and when both have an
        answer the gate's must arrive first: an order nobody can measure risk on should not be told
        "no custodian, but otherwise fine". This is also the case the sibling test used to land in by
        accident, so it is pinned here with the risk manager explicitly absent instead of inherited
        from whatever ran earlier in the process.
        """
        from core.app_state import app_state
        from execution.advanced_orders import AdvancedOrderManager

        previous = self._install(AdvancedOrderManager())
        try:
            del app_state.risk_manager  # the precondition the accidental case had
            response = self._call(self._app(), "POST", "/api/orders/advanced/oco", json=_OCO)
            assert response.status_code == 503, response.text
            detail = str(response.json()["detail"])
            assert "risk manager not initialised" in detail, detail
            # Not a custody answer, and not a claim that somebody pulled a lever: the guard fired
            # because the risk state is unavailable, which is a different fact from a halt.
            assert "no_custodian" not in detail, detail
        finally:
            self._restore(previous)

    def test_a_submission_nothing_holds_is_refused_by_name(self):
        """No manager on app_state and nothing started: the route must refuse."""
        from execution.advanced_orders import AdvancedOrderManager

        previous = self._install(AdvancedOrderManager())  # constructed, never started
        try:
            response = self._call(self._app(), "POST", "/api/orders/advanced/oco", json=_OCO)

            assert response.status_code == 409, response.text
            body = response.json()["detail"]
            assert body["error"] == "no_custodian"
            assert "monitor" in body["statement"].lower()
        finally:
            self._restore(previous)

    def test_the_active_list_does_not_imply_protection(self):
        """With nothing monitoring, the list must say `none` rather than look safe."""
        from execution.advanced_orders import AdvancedOrderManager

        previous = self._install(AdvancedOrderManager())
        try:
            body = self._call(self._app(), "GET", "/api/orders/advanced/active").json()
            assert "custody" in body, "the list of active orders does not say who holds them"
            assert body["custody"]["held_by"] == "none"
            assert body["custody"]["monitoring"] is False
        finally:
            self._restore(previous)

    @pytest.mark.asyncio
    async def test_a_started_manager_answers_with_the_custody_of_the_order(self):
        """A live monitor holds the order itself, and both replies say so."""
        import asyncio

        import httpx
        from fastapi import FastAPI

        from api.advanced_orders import router as orders_router
        from api.auth import TokenPayload, get_current_user
        from execution.advanced_orders import AdvancedOrderManager

        started = AdvancedOrderManager()
        previous = self._install(started)
        await started.start(broker=None)
        try:
            app = FastAPI()
            app.include_router(orders_router)
            app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="trader")
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post("/api/orders/advanced/oco", json=_OCO)
                listed = await client.get("/api/orders/advanced/active")

            assert response.status_code == 200, response.text
            body = response.json()
            assert body["order_id"].startswith("oco_")
            assert body["custody"]["held_by"] == "platform"
            assert body["custody"]["statement"], "a custody verdict with no statement is not a verdict"

            listed_body = listed.json()
            assert "custody" in listed_body, "the list of active orders does not say who holds them"
            assert listed_body["custody"]["monitoring"] is True
            assert listed_body["count"] == 1
        finally:
            await started.stop()
            await asyncio.sleep(0)
            self._restore(previous)


@pytest.mark.unit
class TestTheManagerIsOneObject:
    def test_get_advanced_order_manager_prefers_the_started_instance(self):
        from core.app_state import app_state
        from execution.advanced_orders import AdvancedOrderManager, get_advanced_order_manager

        started = AdvancedOrderManager()
        previous = getattr(app_state, "advanced_order_manager", None)
        app_state.advanced_order_manager = started
        try:
            assert get_advanced_order_manager() is started, (
                "the API's manager is not the one the application started and subscribed to ticks"
            )
        finally:
            if previous is None:
                try:
                    del app_state.advanced_order_manager
                except AttributeError:
                    pass
            else:
                app_state.advanced_order_manager = previous
