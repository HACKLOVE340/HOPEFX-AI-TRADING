# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_risk_enforcement_routes.py
=============================================
Acceptance sequence item 4: Connect fail-closed risk enforcement to
every order route.

Tests cover:
- risk/enforcement.py: enforce_kill_switch, enforce_trading_paused,
  enforce_risk_manager, enforce_pre_trade_gates, enforce_pre_trade_gates_safe
- Gateway order route respects kill switch (fail-closed)
- Gateway order route respects trading pause (fail-closed)
- Advanced order routes (OCO, trailing stop, stop-limit) enforce gates
- Risk manager None → all routes refuse
- Kill switch unavailable → all routes refuse (fail-closed)
- Pause store unreadable → all routes refuse (fail-closed)
"""

from __future__ import annotations

import contextlib
import inspect
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException


class TestRiskEnforcementModule(unittest.TestCase):
    """Test the shared risk.enforcement module directly."""

    def test_kill_switch_active_blocks(self) -> None:
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True
        mock_ks.reason = "manual override"

        with patch("risk.enforcement.kill_switch" if False else "kill_switch.kill_switch", new=mock_ks):
            with self.assertRaises(HTTPException) as ctx:
                enforce_kill_switch()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("kill switch active", ctx.exception.detail)

    def test_kill_switch_inactive_passes(self) -> None:
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False
        mock_ks.reason = "contrast"

        with patch("kill_switch.kill_switch", new=mock_ks):
            assert enforce_kill_switch() is None  # should not raise
            mock_ks.is_active.assert_called_once_with()
            # The pass came from reading the switch: the same call with the
            # switch active refuses, so the inactive case is not unconditional.
            mock_ks.is_active.return_value = True
            with self.assertRaises(HTTPException) as ctx:
                enforce_kill_switch()
            assert ctx.exception.status_code == 503
            assert "kill switch active: contrast" in ctx.exception.detail

    def test_kill_switch_unavailable_blocks(self) -> None:
        """Fail-closed: if kill switch raises, order is blocked."""
        from risk.enforcement import enforce_kill_switch

        mock_ks = MagicMock()
        mock_ks.is_active.side_effect = RuntimeError("connection lost")

        with patch("kill_switch.kill_switch", new=mock_ks):
            with self.assertRaises(HTTPException) as ctx:
                enforce_kill_switch()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("check unavailable", ctx.exception.detail)

    def test_trading_paused_active_blocks(self) -> None:
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("1", True)

        with patch("core.config_store.config_store", new=mock_store):
            with self.assertRaises(HTTPException) as ctx:
                enforce_trading_paused()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("paused", ctx.exception.detail)

    def test_trading_paused_inactive_passes(self) -> None:
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()

        with patch("core.config_store.config_store", new=mock_store):
            for unpaused in ("0", "false", "off"):
                mock_store.get_with_status.return_value = (unpaused, True)
                assert enforce_trading_paused() is None, unpaused  # should not raise
            mock_store.get_with_status.assert_called_with("engine_paused")
            # Contrast: the same readable store saying "paused" refuses.
            mock_store.get_with_status.return_value = ("true", True)
            with self.assertRaises(HTTPException) as ctx:
                enforce_trading_paused()
            assert ctx.exception.status_code == 503
            assert "paused by administrator" in ctx.exception.detail

    def test_trading_paused_unreadable_blocks(self) -> None:
        """Fail-closed: if pause state can't be read, order is blocked."""
        from risk.enforcement import enforce_trading_paused

        mock_store = MagicMock()
        mock_store.get_with_status.return_value = (None, False)

        with patch("core.config_store.config_store", new=mock_store):
            with self.assertRaises(HTTPException) as ctx:
                enforce_trading_paused()
            self.assertEqual(ctx.exception.status_code, 503)
            self.assertIn("pause state unavailable", ctx.exception.detail)

    def test_risk_manager_not_initialized_blocks(self) -> None:
        from risk.enforcement import enforce_risk_manager

        mock_state = MagicMock()
        mock_state.risk_manager = None

        with self.assertRaises(HTTPException) as ctx:
            enforce_risk_manager(mock_state)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIn("not initialised", ctx.exception.detail)

    def test_risk_manager_present_returns_instance(self) -> None:
        from risk.enforcement import enforce_risk_manager

        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        result = enforce_risk_manager(mock_state)
        self.assertIs(result, mock_rm)

    def test_enforce_pre_trade_gates_all_pass(self) -> None:
        """When all gates pass, returns the risk manager."""
        from risk.enforcement import enforce_pre_trade_gates

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False
        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("0", True)
        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                result = enforce_pre_trade_gates(mock_state)
                self.assertIs(result, mock_rm)

    def test_enforce_pre_trade_gates_kill_switch_first(self) -> None:
        """Kill switch is checked before trading pause."""
        from risk.enforcement import enforce_pre_trade_gates

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True
        mock_store = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = MagicMock()

        mock_ks.reason = "first gate"

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                with self.assertRaises(HTTPException) as ctx:
                    enforce_pre_trade_gates(mock_state)
                # The refusal is the kill switch's, not a later gate's ...
                assert ctx.exception.status_code == 503
                assert "kill switch active: first gate" in ctx.exception.detail
                # ... and trading pause should not have been called
                mock_store.get_with_status.assert_not_called()

    def test_enforce_pre_trade_gates_safe_returns_tuple(self) -> None:
        """The non-raising variant returns (allowed, rm, reason)."""
        from risk.enforcement import enforce_pre_trade_gates_safe

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = False
        mock_store = MagicMock()
        mock_store.get_with_status.return_value = ("0", True)
        mock_rm = MagicMock()
        mock_state = MagicMock()
        mock_state.risk_manager = mock_rm

        with patch("kill_switch.kill_switch", new=mock_ks):
            with patch("core.config_store.config_store", new=mock_store):
                allowed, rm, reason = enforce_pre_trade_gates_safe(mock_state)
                self.assertTrue(allowed)
                self.assertIs(rm, mock_rm)
                self.assertEqual(reason, "")

    def test_enforce_pre_trade_gates_safe_blocked(self) -> None:
        from risk.enforcement import enforce_pre_trade_gates_safe

        mock_ks = MagicMock()
        mock_ks.is_active.return_value = True

        with patch("kill_switch.kill_switch", new=mock_ks):
            allowed, rm, reason = enforce_pre_trade_gates_safe()
            self.assertFalse(allowed)
            self.assertIsNone(rm)
            self.assertIn("kill switch", reason)


class TestGatewayOrderRiskEnforcement(unittest.TestCase):
    """Verify the gateway /api/v1/orders route enforces fail-closed gates."""

    def setUp(self) -> None:
        """Token revocation fails closed without Redis (owner decision), so with no
        store every request here was answered 503 "token-revocation store cannot be
        reached" before the order route ran, and these tests measured Redis
        availability instead of the kill switch and the gate. The same in-process
        stand-in the other auth-dependent tests use (`tests/support/revocation_store`)
        answers the two Redis calls; the fail-closed outage path stays covered by
        `tests/unit/test_token_revocation_survives_redis.py`.
        """
        from auth.service import _blacklist
        from tests.support.revocation_store import revocation_store_installed

        self.enterContext(revocation_store_installed(_blacklist))

    def _make_gateway_app(self):
        """Build a minimal gateway with the order route registered."""
        from fastapi.testclient import TestClient

        from api.gateway import APIGateway

        gateway = APIGateway(mcc=None, orchestra=None, pms=None, auth_secret="test-secret")
        gateway._setup_order_routes()
        return gateway, TestClient(gateway.app)

    @staticmethod
    @contextlib.contextmanager
    def _reachable_revocation_store():
        """Give the auth dependency a store it can ask, so the *route* is what answers.

        `auth.service._TokenBlacklist.is_revoked` fails closed when Redis cannot answer — every
        authenticated request becomes a 503 while a token's revocation status is unknown, which is
        deliberate (F-33: two workers must not disagree about which tokens still work) and is the
        correct behaviour for this platform. It is also what these two tests were tripping over:
        they assert about the risk gate, and the gate never ran because the request died in
        authentication one step earlier.

        Only the network client is replaced. The `exists()` call, its exception handling, and the
        fail-closed branch stay the production ones, so a regression in the fail-closed logic still
        changes this test's outcome rather than being hidden by a stubbed `is_revoked`.
        """
        import auth.service as auth_service

        class _Store:
            def __init__(self) -> None:
                self.revoked: set[str] = set()

            def exists(self, key: str) -> int:
                return 1 if key.removeprefix("revoked:") in self.revoked else 0

            def setex(self, key: str, ttl: int, value: str) -> None:
                self.revoked.add(key.removeprefix("revoked:"))

        store = _Store()
        blacklist = auth_service._blacklist
        with (
            patch.object(blacklist, "_redis", store),
            patch.object(blacklist, "_try_connect", lambda *args, **kwargs: None),
        ):
            yield store

    @staticmethod
    def _trader_headers() -> dict[str, str]:
        """A real signed access token with the role the order route requires.

        Stubbing `_verify_token` does not work: the route declares
        `Depends(self.security)`, so FastAPI's HTTPBearer dependency runs before
        the handler and answers 401 without ever reaching it. Signing a token
        keeps the security layer live, so the assertion below is about the gate
        and not about authentication. A signed token is not enough on its own:
        the same dependency asks the revocation store, and `_reachable_revocation_store`
        below is what keeps that question answerable.
        """
        import time as _time

        import jwt

        from auth.jwt import JWT_AUDIENCE, JWT_ISSUER, _get_secret

        now = int(_time.time())
        token = jwt.encode(
            {
                "sub": "test-trader",
                "role": "trader",
                "iat": now,
                "exp": now + 900,
                "jti": "risk-enforcement-jti",
                "type": "access",
                "iss": JWT_ISSUER,
                "aud": JWT_AUDIENCE,
            },
            _get_secret(),
            algorithm="HS256",
        )
        return {"Authorization": f"Bearer {token}"}

    def test_gateway_enforcement_wired_in_source(self) -> None:
        """Static check: gateway.py calls enforce_pre_trade_gates."""
        import api.gateway as gw

        source = inspect.getsource(gw)
        self.assertIn("enforce_pre_trade_gates", source)
        self.assertIn("risk.enforcement", source)

    def test_order_route_is_refused_when_the_kill_switch_is_engaged(self) -> None:
        """The order route must not route past the pre-trade gates.

        The helper above existed but was never called, and it named a class
        (`Gateway`) that does not exist. So the only assertion about this route
        was a grep for two strings in its source: the file said the gate was
        called, and nothing checked that an engaged kill switch actually stops
        an order. Deleting the helper would have removed the evidence that the
        test was intended; calling it and forcing the gate to raise proves the
        refusal is real.
        """
        from fastapi import HTTPException

        _gateway, client = self._make_gateway_app()
        headers = self._trader_headers()

        from risk import enforcement

        original = enforcement.enforce_pre_trade_gates

        def _engaged() -> None:
            raise HTTPException(status_code=503, detail="Kill switch engaged")

        enforcement.enforce_pre_trade_gates = _engaged
        try:
            with self._reachable_revocation_store():
                resp = client.post(
                    "/api/v1/orders",
                    json={"symbol": "XAUUSD", "action": "buy", "quantity": 1},
                    headers=headers,
                )
        finally:
            enforcement.enforce_pre_trade_gates = original

        assert resp.status_code == 503, resp.text
        assert "Kill switch engaged" in resp.text

    def test_order_route_refuses_when_the_gate_itself_errors(self) -> None:
        """An unreachable gate must fail closed, not fall through to the broker."""
        _gateway, client = self._make_gateway_app()
        headers = self._trader_headers()

        from risk import enforcement

        original = enforcement.enforce_pre_trade_gates

        def _boom() -> None:
            raise RuntimeError("gate unavailable")

        enforcement.enforce_pre_trade_gates = _boom
        try:
            with self._reachable_revocation_store():
                resp = client.post(
                    "/api/v1/orders",
                    json={"symbol": "XAUUSD", "action": "buy", "quantity": 1},
                    headers=headers,
                )
        finally:
            enforcement.enforce_pre_trade_gates = original

        assert resp.status_code == 503, resp.text
        assert "halted" in resp.text.lower()


class TestAdvancedOrdersRiskEnforcement(unittest.TestCase):
    """Verify advanced_orders routes enforce fail-closed gates."""

    def test_oco_enforcement_wired(self) -> None:
        import api.advanced_orders as ao

        source = inspect.getsource(ao)
        self.assertIn("enforce_pre_trade_gates", source)

    def test_all_three_advanced_orders_have_enforcement(self) -> None:
        """Each of OCO, trailing-stop, stop-limit calls the gates."""
        import api.advanced_orders as ao

        source = inspect.getsource(ao)

        # Count enforcement calls — should be at least 3 (one per route)
        enforce_count = source.count("enforce_pre_trade_gates()")
        self.assertGreaterEqual(enforce_count, 3)


class TestRiskEnforcementCrossRouteConsistency(unittest.TestCase):
    """Verify all order-placing routes use the same enforcement module."""

    def test_all_route_modules_import_enforcement(self) -> None:
        """Every module that places orders imports risk.enforcement."""

        route_modules = [
            "api.gateway",
            "api.advanced_orders",
        ]

        for module_name in route_modules:
            mod = __import__(module_name, fromlist=["*"])
            source = inspect.getsource(mod)
            self.assertIn(
                "enforce_pre_trade_gates",
                source,
                f"{module_name} does not call enforce_pre_trade_gates",
            )

    def test_trading_py_has_equivalent_gates(self) -> None:
        """api/trading.py has its own gates (not using the shared module,
        but must have equivalent fail-closed checks)."""
        from api import trading

        source = inspect.getsource(trading)
        self.assertIn("_check_kill_switch", source)
        self.assertIn("_check_trading_paused", source)

    def test_graphql_has_equivalent_gates(self) -> None:
        """api/graphql_schema.py has its own gates (read source, no import)."""
        # Read the source file directly to avoid importing strawberry
        source = Path("api/graphql_schema.py").read_text()
        self.assertIn("_check_kill_switch", source)
        self.assertIn("_apply_risk_checks", source)


if __name__ == "__main__":
    unittest.main()
